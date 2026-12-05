"""De bewerkingen zelf: profielen opzoeken, project maken, slicen, plaatje maken, openen.

Alles loopt via de opdrachtregel van Bambu Studio. De printer wordt nergens aangesproken.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import cli, threemf
from . import profiles as P

VIEWS = {"iso": 0, "top_front": 1, "left": 2, "right": 3, "iso_1": 10, "iso_2": 11, "iso_3": 12}
KIND_LABEL = {"machine": "printer", "process": "process", "filament": "filament"}


class BambuError(Exception):
    """Fout met een melding die zo aan de gebruiker getoond kan worden."""


# ----------------------------------------------------------------------------
# hulpjes
# ----------------------------------------------------------------------------
def _path(p: str) -> Path:
    return Path(os.path.expanduser(str(p))).resolve()


def _inputs(models: str | list[str], allowed: tuple[str, ...]) -> list[Path]:
    if isinstance(models, (str, Path)):
        models = [str(models)]
    if not models:
        raise BambuError("Geef minstens één modelbestand op.")
    out = []
    for m in models:
        p = _path(m)
        if not p.is_file():
            raise BambuError(f"Bestand bestaat niet: {p}")
        if p.suffix.lower() not in allowed:
            raise BambuError(f"{p.name}: alleen {', '.join(allowed)} wordt ondersteund.")
        out.append(p)
    return out


def fmt_time(seconds: float | int | None) -> str | None:
    if seconds is None:
        return None
    s = int(round(seconds))
    h, rest = divmod(s, 3600)
    m, sec = divmod(rest, 60)
    return f"{h}u {m:02d}m" if h else f"{m}m {sec:02d}s"


def _coerce(value, current):
    def one(v):
        if isinstance(v, bool):
            return "1" if v else "0"
        return str(v)

    if isinstance(value, (list, tuple)):
        return [one(v) for v in value]
    if isinstance(current, list):
        return [one(value)] * max(1, len(current))
    return one(value)


def _index() -> P.Index:
    try:
        return P.build_index()
    except P.ProfileError as e:
        raise BambuError(str(e)) from None


def _resolve(idx: P.Index, kind: str, name: str) -> str:
    try:
        return P.resolve_name(idx, kind, name)
    except P.ProfileError as e:
        raise BambuError(str(e)) from None


def _load_profiles(idx: P.Index, names: dict[str, str], settings: dict | None) -> tuple[dict, dict, list[str]]:
    """Sla de genoemde profielen plat en pas losse instellingen toe.

    Geeft (profielen per soort, gewijzigde sleutels per soort, waarschuwingen).
    """
    cfgs: dict[str, dict] = {}
    for kind, name in names.items():
        try:
            cfgs[kind] = P.flat_profile(idx, kind, name)
        except P.ProfileError as e:
            raise BambuError(str(e)) from None
    changed: dict[str, list[str]] = {k: [] for k in cfgs}
    warnings: list[str] = []
    for key, value in (settings or {}).items():
        target = next((k for k in ("process", "filament", "machine") if k in cfgs and key in cfgs[k]), None)
        if target is None:
            known = sorted({k for c in cfgs.values() for k in c})
            tips = difflib.get_close_matches(key, known, n=4, cutoff=0.6)
            hint = f" Bedoel je: {', '.join(tips)}?" if tips else ""
            raise BambuError(f"Instelling '{key}' komt in de gekozen profielen niet voor.{hint}")
        new = _coerce(value, cfgs[target][key])
        if new != cfgs[target][key]:
            cfgs[target][key] = new
            changed[target].append(key)
    printer = names.get("machine")
    if printer:
        for kind in ("process", "filament"):
            if kind in cfgs and not P.compatible_with(cfgs[kind], printer):
                msg = f"{KIND_LABEL[kind].capitalize()} '{names[kind]}' is volgens het profiel niet bedoeld voor '{printer}'."
                if kind == "process":
                    raise BambuError(msg + " Kies een proces uit list_presets(printer=...).")
                warnings.append(msg)
    return cfgs, changed, warnings


def _write_profiles(cfgs: dict[str, dict], work: Path) -> list[str]:
    args: list[str] = []
    files = {}
    for kind, cfg in cfgs.items():
        f = work / f"{kind}.json"
        f.write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding="utf-8")
        files[kind] = str(f)
    load = [files[k] for k in ("machine", "process") if k in files]
    if load:
        args += ["--load-settings", ";".join(load)]
    if "filament" in files:
        args += ["--load-filaments", files["filament"]]
    return args


def _place(src: Path, dst: Path, inputs: list[Path]) -> bool:
    """Zet de uitvoer op zijn plek. Geeft terug of er een bestaand bestand is vervangen."""
    if dst in inputs:
        raise BambuError(f"De uitvoer zou het invoerbestand overschrijven: {dst}. Kies een andere naam.")
    if dst.is_dir():
        raise BambuError(f"{dst} is een map; geef een bestandsnaam op.")
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        replaced = dst.exists()
        shutil.move(str(src), str(dst))
    except OSError as e:
        raise BambuError(f"Kon {dst} niet schrijven: {e}") from None
    return replaced


def _common_stem(files: list[Path]) -> str:
    if len(files) == 1:
        return files[0].stem
    prefix = os.path.commonprefix([f.stem for f in files]).rstrip("-_ .")
    return prefix if len(prefix) >= 3 else f"{files[0].stem}-plaat"


def _run(args: list[str], work: Path, timeout: float | None) -> cli.CliRun:
    try:
        return cli.run(args, work, timeout)
    except cli.CliError as e:
        raise BambuError(str(e)) from None


# ----------------------------------------------------------------------------
# profielen
# ----------------------------------------------------------------------------
def list_presets(printer: str | None = None, kind: str | None = None, search: str | None = None) -> dict:
    idx = _index()
    if kind not in (None, "printer", "process", "filament"):
        raise BambuError("kind is 'printer', 'process' of 'filament'.")
    out: dict = {}
    pn = _resolve(idx, "machine", printer) if printer else None
    if kind in (None, "printer"):
        if pn:
            cfg, _ = P.flatten(idx, "machine", pn)
            model = P.model_info(idx, cfg.get("printer_model"))
            entry = P.summarize(idx, "machine", pn)
            entry["default_bed_type"] = model.get("default_bed_type")
            entry["printable_area"] = cfg.get("printable_area")
            entry["printable_height"] = cfg.get("printable_height")
            out["printers"] = [entry]
        else:
            out["printers"] = [
                {k: v for k, v in e.items() if k in ("name", "source", "nozzle", "default_process")}
                for e in P.list_names(idx, "machine", search=search if kind == "printer" else None)
            ]
    wanted = [k for k in ("process", "filament") if kind in (None, k)]
    if wanted and not pn and not search:
        if kind is not None:
            raise BambuError("Geef een printer of een zoekterm op; de volledige lijst is te lang.")
        out["note"] = "Call again with printer=... (or search=...) to list process and filament presets."
        return out
    for k in wanted:
        rows = P.list_names(idx, k, printer=pn, search=search)
        if k == "process":
            out["processes"] = [
                {"name": r["name"], "layer_height": r.get("layer_height"), "source": r["source"]} for r in rows
            ]
        else:
            out["filaments"] = [
                {"name": r["name"], "type": r.get("type"), "vendor": r.get("vendor"), "source": r["source"]} for r in rows
            ]
    return out


# ----------------------------------------------------------------------------
# model bekijken
# ----------------------------------------------------------------------------
_INFO_KEYS = ("size_x", "size_y", "size_z", "number_of_facets", "manifold", "number_of_parts", "volume")


def _parse_info(text: str) -> list[dict]:
    objs: list[dict] = []
    cur: dict | None = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]") and not re.match(r"\[\d{4}-\d\d-\d\d", line):
            cur = {}
            objs.append(cur)
        elif cur is not None and "=" in line:
            k, v = (s.strip() for s in line.split("=", 1))
            cur[k] = v
    out = []
    for o in objs:
        if "size_x" not in o:
            continue
        try:
            out.append(
                {
                    "size_mm": [round(float(o[f"size_{a}"]), 3) for a in "xyz"],
                    "volume_cm3": round(float(o.get("volume", 0)) / 1000, 3),
                    "triangles": int(o.get("number_of_facets", 0)),
                    "bodies": int(o.get("number_of_parts", 0)),
                    "manifold": o.get("manifold") == "yes",
                }
            )
        except ValueError:
            continue
    return out


def model_info(path: str, timeout_s: float | None = None) -> dict:
    (f,) = _inputs(path, (".stl", ".3mf"))
    with cli.workdir() as w:
        r = _run(["--info", str(f)], w, timeout_s)
    objs = _parse_info(r.stdout)
    if not objs:
        raise BambuError(f"Bambu Studio gaf geen gegevens over {f.name}. " + " ".join(r.log[-3:]))
    out: dict = {"file": str(f), "format": f.suffix.lower().lstrip(".")}
    if f.suffix.lower() == ".3mf":
        names = threemf.object_names(f)
        if len(names) == len(objs):
            for o, n in zip(objs, names):
                o["name"] = n
        proj = threemf.summary(f)
        if proj:
            out["project"] = proj
            try:
                out["plates"] = threemf.plates(f)
            except threemf.ThreeMFError as e:
                out["plates_error"] = str(e)
    else:
        objs[0]["name"] = f.name
    out["objects"] = [{"name": o.pop("name", None), **o} for o in objs]
    out["object_count"] = len(objs)
    out["body_count"] = sum(o["bodies"] for o in objs)
    out["total_volume_cm3"] = round(sum(o["volume_cm3"] for o in objs), 3)
    if any(not o["manifold"] for o in objs):
        out["warning"] = "Not all objects are watertight (manifold); the slicer may repair or mis-slice them."
    return out


# ----------------------------------------------------------------------------
# project maken
# ----------------------------------------------------------------------------
def _prepare(
    files: list[Path],
    dst: Path,
    printer: str,
    filament: str,
    process: str | None,
    arrange: bool,
    orient: bool,
    bed_type: str | None,
    settings: dict | None,
    timeout_s: float | None,
    work: Path,
) -> dict:
    idx = _index()
    pn = _resolve(idx, "machine", printer)
    machine_cfg, _ = P.flatten(idx, "machine", pn)
    if not process:
        process = machine_cfg.get("default_print_profile")
        if not process:
            raise BambuError(f"'{pn}' heeft geen standaardproces; geef process op.")
    names = {"machine": pn, "process": _resolve(idx, "process", process), "filament": _resolve(idx, "filament", filament)}
    cfgs, changed, warnings = _load_profiles(idx, names, settings)
    bed = bed_type or P.model_info(idx, machine_cfg.get("printer_model")).get("default_bed_type")
    args = _write_profiles(cfgs, work)
    if bed:
        args += ["--curr-bed-type", bed]
    args += ["--arrange", "1" if arrange else "0", "--orient", "1" if orient else "0"]
    args += ["--export-3mf", "project.3mf", *map(str, files)]
    r = _run(args, work, timeout_s)
    made = r.outdir / "project.3mf"
    if not made.exists():
        raise BambuError("Bambu Studio meldde succes maar schreef geen project. " + " ".join(r.log[-3:]))
    try:
        report = threemf.repair_project(made, changed)
        plates = threemf.plates(made)
    except threemf.ThreeMFError as e:
        raise BambuError(str(e)) from None
    replaced = _place(made, dst, files)
    out = {
        "project": str(dst),
        "printer": names["machine"],
        "process": names["process"],
        "filament": names["filament"],
        "bed_type": bed,
        "arranged": arrange,
        "auto_oriented": orient,
        "plates": plates,
    }
    flat_changed = sorted(k for keys in changed.values() for k in keys)
    if flat_changed:
        out["changed_settings"] = flat_changed
    if replaced:
        out["replaced_existing_file"] = True
    if len(plates) > 1:
        warnings.append(f"The objects did not fit on one plate: {len(plates)} plates.")
    if report["object_settings_removed"]:
        out["repaired"] = (
            "Removed per-object copies of the process settings that this Bambu Studio version writes with --orient."
        )
    notes = warnings + r.log
    if notes:
        out["warnings"] = notes
    return out


def prepare_project(
    models: str | list[str],
    printer: str,
    filament: str,
    process: str | None = None,
    output: str | None = None,
    arrange: bool = True,
    orient: bool = False,
    bed_type: str | None = None,
    settings: dict | None = None,
    timeout_s: float | None = None,
) -> dict:
    files = _inputs(models, (".stl",))
    dst = _path(output) if output else files[0].with_name(_common_stem(files) + ".3mf")
    if dst.suffix.lower() != ".3mf":
        raise BambuError("De uitvoer moet op .3mf eindigen.")
    with cli.workdir() as w:
        return _prepare(files, dst, printer, filament, process, arrange, orient, bed_type, settings, timeout_s, w)


# ----------------------------------------------------------------------------
# slicen
# ----------------------------------------------------------------------------
def _project_load_args(
    project: Path, printer: str | None, process: str | None, filament: str | None, settings: dict | None, work: Path
) -> tuple[list[str], list[str]]:
    """Profielen die opnieuw geladen moeten worden bij het slicen van een bestaand project."""
    if not (printer or process or filament or settings):
        return [], []
    idx = _index()
    ps = threemf.project_settings(project)
    given = {"machine": printer, "process": process, "filament": filament}
    names = {k: _resolve(idx, k, v) for k, v in given.items() if v}
    implicit: list[str] = []
    if settings:
        # Losse instellingen horen bij een profiel; laad dat profiel dan uit het project opnieuw.
        fils = ps.get("filament_settings_id") or []
        from_project = {
            "machine": ps.get("printer_settings_id"),
            "process": ps.get("print_settings_id"),
            "filament": fils[0] if len(fils) == 1 else None,
        }
        probe = {}
        for kind, name in from_project.items():
            if kind in names or not name or idx.find(kind, name) is None:
                continue
            try:
                probe[kind] = P.flat_profile(idx, kind, name)
            except P.ProfileError:
                continue
        for key in settings:
            if any(key in P.flat_profile(idx, k, n) for k, n in names.items()):
                continue
            kind = next((k for k in ("process", "filament", "machine") if k in probe and key in probe[k]), None)
            if kind is None:
                raise BambuError(
                    f"Instelling '{key}' is niet te plaatsen: het profiel uit het project staat niet op deze Mac "
                    "of de sleutel bestaat niet. Geef printer, process en filament op."
                )
            names[kind] = from_project[kind]
            if kind not in implicit:
                implicit.append(kind)
    cfgs, _changed, warnings = _load_profiles(idx, names, None)
    # Wat in het project al van het profiel afweek, blijft zo.
    diff = ps.get("different_settings_to_system") or []
    slot = {"process": 0, "filament": 1, "machine": len(diff) - 1}
    for kind in implicit:
        i = slot[kind]
        if 0 <= i < len(diff):
            for key in filter(None, diff[i].split(";")):
                if key in ps:
                    cfgs[kind][key] = ps[key]
    for key, value in (settings or {}).items():
        kind = next(k for k in ("process", "filament", "machine") if k in cfgs and key in cfgs[k])
        cfgs[kind][key] = _coerce(value, cfgs[kind][key])
    return _write_profiles(cfgs, work), warnings


def slice_model(
    models: str | list[str],
    printer: str | None = None,
    process: str | None = None,
    filament: str | None = None,
    output: str | None = None,
    arrange: bool = True,
    orient: bool = False,
    bed_type: str | None = None,
    settings: dict | None = None,
    timeout_s: float | None = None,
) -> dict:
    files = _inputs(models, (".stl", ".3mf"))
    kinds = {f.suffix.lower() for f in files}
    warnings: list[str] = []
    with cli.workdir() as w:
        if kinds == {".stl"}:
            if not printer or not filament:
                raise BambuError("Voor het slicen van een STL zijn printer en filament nodig (process is optioneel).")
            project = w / "project.3mf"
            sub = w / "prep"
            (sub / "data").mkdir(parents=True)
            (sub / "out").mkdir()
            prep = _prepare(files, project, printer, filament, process, arrange, orient, bed_type, settings, timeout_s, sub)
            warnings += prep.get("warnings", [])
            load_args: list[str] = []
            base = files[0].with_name(_common_stem(files))
        elif kinds == {".3mf"} and len(files) == 1:
            project = files[0]
            if not threemf.is_bambu(project):
                raise BambuError(
                    f"{project.name} is geen Bambu Studio-project (geen instellingen erin). "
                    "Exporteer als STL en gebruik prepare_project, of bewaar het eerst als project in Bambu Studio."
                )
            load_args, warn = _project_load_args(project, printer, process, filament, settings, w)
            warnings += warn
            if bed_type:
                load_args += ["--curr-bed-type", bed_type]
            name = project.name[: -len(".gcode.3mf")] if project.name.lower().endswith(".gcode.3mf") else project.stem
            base = project.with_name(name)
        else:
            raise BambuError("Geef één of meer STL's op, of precies één project-3MF.")
        dst = _path(output) if output else base.with_name(base.name + ".gcode.3mf")
        if dst.suffix.lower() != ".3mf":
            raise BambuError("De uitvoer moet op .3mf eindigen (gebruikelijk: .gcode.3mf).")
        r = _run(
            [*load_args, "--slice", "0", "--export-3mf", "sliced.gcode.3mf", str(project)],
            w,
            timeout_s or cli.SLICE_TIMEOUT,
        )
        made = r.outdir / "sliced.gcode.3mf"
        if not made.exists():
            raise BambuError("Bambu Studio meldde succes maar schreef geen geslicet bestand. " + " ".join(r.log[-3:]))
        try:
            plates = threemf.slice_info(made)
            summary = threemf.summary(made)
        except threemf.ThreeMFError as e:
            raise BambuError(str(e)) from None
        replaced = _place(made, dst, files)

    by_index = {p.get("id"): p for p in r.result.get("sliced_plates", [])}
    out_plates = []
    for p in plates:
        rp = by_index.get(p["plate"], {})
        msgs = [w_.get("msg") for w_ in p.pop("warnings", []) if w_.get("msg")]
        if rp.get("warning_message"):
            msgs.append(rp["warning_message"])
        secs = p.get("print_time_s") or rp.get("total_predication")
        entry = {
            "plate": p["plate"],
            "print_time": fmt_time(secs),
            "print_time_s": int(round(secs)) if secs is not None else None,
            "filament_g": p.get("filament_g"),
            "filament_m": p.get("filament_m"),
            "layers": p.get("layers"),
            "height_mm": p.get("max_z_mm"),
            "support_used": p.get("support_used"),
            "objects": p.get("objects"),
            "warnings": list(dict.fromkeys(msgs)),
        }
        if len(p.get("filaments", [])) > 1:
            entry["filaments"] = p["filaments"]
        out_plates.append(entry)
    if not out_plates:
        raise BambuError("Het geslicete bestand bevat geen plaatgegevens. " + " ".join(r.log[-3:]))
    total_s = sum(p["print_time_s"] or 0 for p in out_plates)
    out = {
        "sliced_file": str(dst),
        "printer": summary.get("printer"),
        "process": summary.get("process"),
        "filaments": summary.get("filaments"),
        "bed_type": summary.get("bed_type"),
        "layer_height": summary.get("layer_height"),
        "support_enabled": summary.get("enable_support"),
        "plates": out_plates,
        "total": {
            "print_time": fmt_time(total_s),
            "print_time_s": total_s,
            "filament_g": round(sum(p["filament_g"] or 0 for p in out_plates), 2),
            "filament_m": round(sum(p["filament_m"] or 0 for p in out_plates), 2),
        },
        "support_used": any(p["support_used"] for p in out_plates),
    }
    if replaced:
        out["replaced_existing_file"] = True
    all_warnings = list(dict.fromkeys(warnings + [m for p in out_plates for m in p["warnings"]] + r.log))
    out["warnings"] = all_warnings
    out["note"] = "Estimate from the slicer, nothing was sent to the printer. Open the file in Bambu Studio to print."
    return out


# ----------------------------------------------------------------------------
# plaatje
# ----------------------------------------------------------------------------
def render_plate(
    model: str, view: str = "iso", plate: int = 1, output: str | None = None, timeout_s: float | None = None
) -> tuple[bytes, dict]:
    (f,) = _inputs(model, (".stl", ".3mf"))
    if plate < 1:
        raise BambuError("plate begint bij 1.")
    info: dict = {"source": str(f), "view": view, "plate": plate}
    data: bytes | None = None
    if view == "top":
        if f.suffix.lower() != ".3mf":
            raise BambuError("Het bovenaanzicht komt uit een project; maak eerst een project met prepare_project.")
        data = threemf.thumbnail(f, plate, "top")
        if data is None:
            raise BambuError(f"{f.name} bevat geen bovenaanzicht voor plaat {plate}.")
        info["rendered_by"] = "thumbnail stored in the 3MF"
    elif view in VIEWS:
        with cli.workdir() as w:
            try:
                r = cli.run(["--export-png", str(plate), "--camera-view", str(VIEWS[view]), str(f)], w, timeout_s)
                pngs = sorted(r.outdir.glob("*.png"))
                if pngs:
                    data = pngs[0].read_bytes()
                    info["rendered_by"] = "Bambu Studio --export-png"
            except cli.CliError as e:
                info["render_error"] = str(e)
        if data is None and f.suffix.lower() == ".3mf":
            data = threemf.thumbnail(f, plate, "plate")
            if data is not None:
                info["rendered_by"] = "thumbnail stored in the 3MF (the live render failed)"
        if data is None:
            raise BambuError(f"Kon geen plaatje maken van {f.name}. {info.get('render_error', '')}".strip())
    else:
        raise BambuError(f"view is een van: top, {', '.join(VIEWS)}.")
    if output:
        dst = _path(output)
        if dst.suffix.lower() != ".png":
            raise BambuError("De uitvoer moet op .png eindigen.")
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
        except OSError as e:
            raise BambuError(f"Kon {dst} niet schrijven: {e}") from None
        info["saved"] = str(dst)
    return data, info


# ----------------------------------------------------------------------------
# openen in de app
# ----------------------------------------------------------------------------
def app_running() -> bool:
    try:
        return subprocess.run(["pgrep", "-x", "BambuStudio"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def open_in_bambu_studio(path: str) -> dict:
    (f,) = _inputs(path, (".3mf", ".stl"))
    app = P.app_path()
    if not app.exists():
        raise BambuError(f"Bambu Studio niet gevonden op {app}.")
    was_running = app_running()
    try:
        r = subprocess.run(["open", "-a", str(app), str(f)], capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise BambuError("Bambu Studio starten duurde te lang.") from None
    if r.returncode != 0:
        raise BambuError(f"Kon Bambu Studio niet starten: {r.stderr.strip()}")
    out = {"opened": str(f), "was_running": was_running}
    sliced = f.suffix.lower() == ".3mf" and threemf.is_bambu(f) and threemf.is_sliced(f)
    if sliced:
        out["note"] = "Sliced file: Bambu Studio shows the preview. The user checks it and sends it to the printer there."
    else:
        out["note"] = "Project opened in Prepare. The user slices and prints in Bambu Studio."
    if was_running:
        out["note"] += " Bambu Studio was already running: it opens the file in a new window and leaves the current project alone."
    return out
