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
from dataclasses import dataclass
from pathlib import Path

from . import cli, files, mesh, threemf
from . import profiles as P

VIEWS = {"iso": 0, "top_front": 1, "left": 2, "right": 3, "iso_1": 10, "iso_2": 11, "iso_3": 12}
KIND_LABEL = {"machine": "printer", "process": "process", "filament": "filament"}
# Kleur per filamentplek als het profiel er geen noemt en de gebruiker niets opgeeft.
PALETTE = ["#00AE42", "#F2F2F2", "#F95D73", "#3B7BF6", "#F4D53F", "#161616", "#FF8A00", "#8E5CD9"]
MAX_COPIES = 200
# Afstand van de afveegtoren tot de achterrand; dezelfde plek die Bambu Studio zelf kiest bij twee filamenten.
TOWER_MARGIN = 42.0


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


def _is_bambu(p: Path) -> bool:
    try:
        return threemf.is_bambu(p)
    except threemf.ThreeMFError as e:
        raise BambuError(str(e)) from None


def _check_destination(dst: Path) -> None:
    """Stop vóór het rekenwerk als de uitvoer straks niet neergezet kan worden."""
    try:
        files.check_destination(dst)
    except files.AccessError as e:
        raise BambuError(str(e)) from None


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



def _load_profiles(
    idx: P.Index, names: dict, settings: dict | None, leftover: dict | None = None
) -> tuple[dict, dict, list[str]]:
    """Sla de genoemde profielen plat en pas losse instellingen toe.

    `names` = {"machine": naam, "process": naam, "filament": [namen]} (elk onderdeel mag ontbreken).
    Geeft (profielen per soort, gewijzigde sleutels per soort, waarschuwingen); bij "filament" is het
    profiel een lijst, in de volgorde van de filamentplekken.
    """
    cfgs: dict = {}
    try:
        for kind in ("machine", "process"):
            if names.get(kind):
                cfgs[kind] = P.flat_profile(idx, kind, names[kind])
        if names.get("filament"):
            cfgs["filament"] = [P.flat_profile(idx, "filament", n) for n in names["filament"]]
    except P.ProfileError as e:
        raise BambuError(str(e)) from None

    def parts(kind):
        c = cfgs.get(kind)
        return c if isinstance(c, list) else ([c] if c else [])

    changed: dict[str, list[str]] = {k: [] for k in cfgs}
    warnings: list[str] = []
    for key, value in (settings or {}).items():
        target = next((k for k in ("process", "filament", "machine") if any(key in c for c in parts(k))), None)
        if target is None and leftover is not None:
            leftover[key] = value  # hoort misschien bij het project zelf; dat blijkt na het maken
            continue
        if target is None:
            known = sorted({k for kind in cfgs for c in parts(kind) for k in c})
            tips = difflib.get_close_matches(key, known, n=4, cutoff=0.6)
            hint = f" Bedoel je: {', '.join(tips)}?" if tips else ""
            raise BambuError(f"Instelling '{key}' komt in de gekozen profielen niet voor.{hint}")
        for c in parts(target):
            if key not in c:
                continue
            new = _coerce(value, c[key])
            if new != c[key]:
                c[key] = new
                if key not in changed[target]:
                    changed[target].append(key)
    printer = names.get("machine")
    if printer:
        if "process" in cfgs and not P.compatible_with(cfgs["process"], printer):
            raise BambuError(
                f"Process '{names['process']}' is volgens het profiel niet bedoeld voor '{printer}'. "
                "Kies een proces uit list_presets(printer=...)."
            )
        for name, c in zip(names.get("filament") or [], parts("filament")):
            if not P.compatible_with(c, printer):
                warnings.append(f"Filament '{name}' is volgens het profiel niet bedoeld voor '{printer}'.")
    return cfgs, changed, warnings



def _write_profiles(cfgs: dict, work: Path) -> list[str]:
    def dump(name: str, cfg: dict) -> str:
        f = work / name
        f.write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding="utf-8")
        return str(f)

    args: list[str] = []
    load = [dump(f"{k}.json", cfgs[k]) for k in ("machine", "process") if k in cfgs]
    if load:
        args += ["--load-settings", ";".join(load)]
    if cfgs.get("filament"):
        files = [dump(f"filament{i}.json", c) for i, c in enumerate(cfgs["filament"], 1)]
        args += ["--load-filaments", ";".join(files)]
    return args


@dataclass
class ModelSpec:
    """Eén invoerbestand met wat ermee moet gebeuren voor het op de plaat komt."""

    path: Path
    copies: int = 1
    rotate_x: float = 0
    rotate_y: float = 0
    rotate_z: float = 0
    scale: float = 1
    filament: int = 1

    @property
    def transformed(self) -> bool:
        return any(a % 360 for a in (self.rotate_x, self.rotate_y, self.rotate_z)) or self.scale != 1

    @property
    def plain(self) -> bool:
        return not self.transformed and self.copies == 1 and self.filament == 1


def _specs(models, allowed: tuple[str, ...]) -> list[ModelSpec]:
    """Maak van de opgegeven modellen (pad, of een object met pad en opties) een lijst ModelSpec."""
    if isinstance(models, (str, Path, dict)) or hasattr(models, "model_dump"):
        models = [models]
    if not models:
        raise BambuError("Geef minstens één modelbestand op.")
    out = []
    for m in models:
        if hasattr(m, "model_dump"):
            m = m.model_dump(exclude_none=True)
        if isinstance(m, (str, Path)):
            m = {"path": str(m)}
        if not isinstance(m, dict) or not m.get("path"):
            raise BambuError("Elk model is een pad, of een object met minstens 'path'.")
        unknown = set(m) - {"path", "copies", "rotate_x", "rotate_y", "rotate_z", "scale", "filament"}
        if unknown:
            raise BambuError(f"Onbekende optie bij een model: {', '.join(sorted(unknown))}.")
        (f,) = _inputs(m["path"], allowed)
        try:
            spec = ModelSpec(
                f,
                copies=int(m.get("copies", 1)),
                rotate_x=float(m.get("rotate_x", 0)),
                rotate_y=float(m.get("rotate_y", 0)),
                rotate_z=float(m.get("rotate_z", 0)),
                scale=float(m.get("scale", 1)),
                filament=int(m.get("filament", 1)),
            )
        except (TypeError, ValueError):
            raise BambuError(f"{f.name}: copies en filament zijn hele getallen, draaien en schalen zijn getallen.") from None
        if not 1 <= spec.copies <= MAX_COPIES:
            raise BambuError(f"{f.name}: copies ligt tussen 1 en {MAX_COPIES}.")
        if spec.scale <= 0:
            raise BambuError(f"{f.name}: scale moet groter dan 0 zijn (1 = ware grootte).")
        if spec.filament < 1:
            raise BambuError(f"{f.name}: filament is het nummer van de filamentplek, vanaf 1.")
        out.append(spec)
    return out


def _export_stls(source: Path, sub: Path, timeout: float | None) -> list[Path]:
    """Haal de objecten uit een 3MF zonder Bambu-instellingen (bijvoorbeeld uit Fusion) als losse STL's."""
    (sub / "data").mkdir(parents=True)
    (sub / "out").mkdir()
    r = _run(["--export-stl", str(source)], sub, timeout)

    def number(p: Path) -> int:
        m = re.match(r"obj_(\d+)_", p.name)
        return int(m.group(1)) if m else 0

    found = sorted(r.outdir.glob("stl/*.stl"), key=number)
    if not found:
        raise BambuError(f"Bambu Studio haalde geen objecten uit {source.name}. " + " ".join(r.log[-3:]))
    out = []
    for i, f in enumerate(found, 1):
        d = sub / "stl" / str(i)
        d.mkdir(parents=True)
        clean = re.sub(r"^obj_\d+_", "", f.name)
        out.append(Path(shutil.move(str(f), str(d / clean))))
    return out


def _stage(specs: list[ModelSpec], n_filaments: int, work: Path, timeout: float | None) -> tuple[list[Path], list[str], list[dict]]:
    """Zet de invoer klaar voor de opdrachtregel: 3MF omzetten, draaien/schalen, kopieën en filamentplek.

    Geeft (bestanden, extra opties voor de opdrachtregel, wat er per model is aangepast).
    """
    files: list[Path] = []
    clones: list[int] = []
    slots: list[int] = []
    report: list[dict] = []
    for i, s in enumerate(specs):
        if s.filament > n_filaments:
            raise BambuError(f"{s.path.name}: filament {s.filament} bestaat niet; er zijn {n_filaments} filament(en) opgegeven.")
        sources = [s.path]
        converted = s.path.suffix.lower() == ".3mf"
        if converted:
            if _is_bambu(s.path):
                raise BambuError(
                    f"{s.path.name} is al een Bambu Studio-project. Geef het aan slice (eventueel met andere "
                    "profielen of settings), of open het in de app."
                )
            sources = _export_stls(s.path, work / f"conv{i}", timeout)
        for j, src in enumerate(sources):
            entry: dict = {"model": src.name}
            if converted:
                entry["from"] = s.path.name
            if s.transformed:
                d = work / "in" / f"{i}_{j}"
                d.mkdir(parents=True)
                try:
                    entry["size_mm"] = mesh.transformed_copy(src, d / src.name, s.rotate_x, s.rotate_y, s.rotate_z, s.scale)
                except mesh.MeshError as e:
                    raise BambuError(str(e)) from None
                src = d / src.name
                entry["rotated_xyz_deg"] = [s.rotate_x, s.rotate_y, s.rotate_z]
                if s.scale != 1:
                    entry["scale"] = s.scale
            if s.copies != 1:
                entry["copies"] = s.copies
            if n_filaments > 1:
                entry["filament"] = s.filament
            files.append(src)
            clones.append(s.copies)
            slots.append(s.filament)
            if len(entry) > 1:
                report.append(entry)
    args: list[str] = []
    if any(c != 1 for c in clones):
        args += ["--clone-objects", ",".join(map(str, clones))]
    if n_filaments > 1:
        args += ["--load-filament-ids", ",".join(map(str, slots))]
    return files, args, report


def _colors(cfgs: list[dict], colors: list[str] | None) -> list[str]:
    """Eén kleur per filament. Zonder kleur voor elk filament weigert Bambu Studio bij meer filamenten te slicen."""
    out = []
    for i, cfg in enumerate(cfgs):
        c = colors[i] if colors and i < len(colors) and colors[i] else None
        if c is None:
            own = cfg.get("default_filament_colour")
            own = own[0] if isinstance(own, list) and own else own
            c = own if isinstance(own, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", own or "") else PALETTE[i % len(PALETTE)]
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?", c):
            raise BambuError(f"Kleur '{c}' is geen hexkleur zoals #FF8800.")
        out.append(c.upper())
    if colors and len(colors) > len(cfgs):
        raise BambuError(f"Er zijn {len(colors)} kleuren opgegeven voor {len(cfgs)} filament(en).")
    return out


def _project_values(ps: dict, wanted: dict, n_filaments: int, warnings: list[str]) -> dict:
    """Instellingen die bij het project horen en niet bij een profiel, zoals de plek van de afveegtoren."""
    out: dict = {}
    for key, value in wanted.items():
        if key not in ps:
            tips = difflib.get_close_matches(key, list(ps), n=4, cutoff=0.6)
            hint = f" Bedoel je: {', '.join(tips)}?" if tips else ""
            raise BambuError(f"Instelling '{key}' komt in de gekozen profielen en in het project niet voor.{hint}")
        out[key] = _coerce(value, ps[key])
    # Gebruikt geen enkel object een tweede filament (alleen de steun doet dat), dan laat Bambu Studio de
    # afveegtoren op zijn standaardplek tegen de rand staan en keurt het daarna zijn eigen gcode af.
    if n_filaments > 1 and ps.get("enable_prime_tower") in ("1", 1, True) and "wipe_tower_y" not in out:
        try:
            depth = max(float(pt.split("x")[1]) for pt in ps.get("printable_area", []))
            ys = [float(v) for v in ps.get("wipe_tower_y", [])]
        except (ValueError, IndexError):
            return out
        limit = depth - TOWER_MARGIN
        if ys and any(y > limit for y in ys):
            out["wipe_tower_y"] = [f"{min(y, limit):g}" for y in ys]
            warnings.append(f"Moved the prime tower away from the plate edge (y = {limit:g} mm).")
    return out


def _filament_list(filament) -> list[str]:
    if isinstance(filament, str):
        filament = [filament]
    names = [f for f in (filament or []) if f]
    if not names:
        raise BambuError("Geef minstens één filament op.")
    return names


def _place(src: Path, dst: Path, inputs: list[Path]) -> bool:
    """Zet de uitvoer op zijn plek. Geeft terug of er een bestaand bestand is vervangen."""
    if dst in inputs:
        raise BambuError(f"De uitvoer zou het invoerbestand overschrijven: {dst}. Kies een andere naam.")
    if dst.is_dir():
        raise BambuError(f"{dst} is een map; geef een bestandsnaam op.")
    try:
        return files.place(src, dst)
    except files.AccessError as e:
        raise BambuError(str(e)) from None


def _common_stem(files: list[Path]) -> str:
    if len(files) == 1:
        return files[0].stem
    stems = [f.stem for f in files]
    n = 0
    while n < min(map(len, stems)) and len({s[n] for s in stems}) == 1:
        n += 1
    prefix = stems[0][:n].rstrip("-_ .")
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
        try:
            names = threemf.object_names(f)
            proj = threemf.summary(f)
        except threemf.ThreeMFError as e:
            raise BambuError(str(e)) from None
        if len(names) == len(objs):
            for o, n in zip(objs, names):
                o["name"] = n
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
    specs: list[ModelSpec],
    dst: Path,
    printer: str,
    filament,
    process: str | None,
    arrange: bool,
    orient: bool,
    bed_type: str | None,
    settings: dict | None,
    filament_colors: list[str] | None,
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
    names = {
        "machine": pn,
        "process": _resolve(idx, "process", process),
        "filament": [_resolve(idx, "filament", f) for f in _filament_list(filament)],
    }
    project_keys: dict = {}
    cfgs, changed, warnings = _load_profiles(idx, names, settings, project_keys)
    colors = _colors(cfgs["filament"], filament_colors)
    files, stage_args, staged = _stage(specs, len(names["filament"]), work, timeout_s)
    bed = bed_type or P.model_info(idx, machine_cfg.get("printer_model")).get("default_bed_type")
    args = _write_profiles(cfgs, work)
    args += ["--filament-colour", ";".join(colors)]
    if bed:
        args += ["--curr-bed-type", bed]
    args += stage_args
    args += ["--arrange", "1" if arrange else "0", "--orient", "1" if orient else "0"]
    args += ["--export-3mf", "project.3mf", *map(str, files)]
    r = _run(args, work, timeout_s)
    made = r.outdir / "project.3mf"
    if not made.exists():
        raise BambuError("Bambu Studio meldde succes maar schreef geen project. " + " ".join(r.log[-3:]))
    try:
        ps = threemf.project_settings(made)
        project_values = _project_values(ps, project_keys, len(names["filament"]), warnings)
        report = threemf.repair_project(made, changed, project_values)
        plates = threemf.plates(made)
    except threemf.ThreeMFError as e:
        raise BambuError(str(e)) from None
    changed.setdefault("project", []).extend(project_keys)
    replaced = _place(made, dst, [s.path for s in specs])
    out = {
        "project": str(dst),
        "printer": names["machine"],
        "process": names["process"],
        "filaments": names["filament"],
        "filament_colors": colors,
        "bed_type": bed,
        "arranged": arrange,
        "auto_oriented": orient,
        "object_count": sum(len(p["objects"]) for p in plates),
        "plates": plates,
    }
    if staged:
        out["models"] = staged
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
    models,
    printer: str,
    filament,
    process: str | None = None,
    output: str | None = None,
    arrange: bool = True,
    orient: bool = False,
    bed_type: str | None = None,
    settings: dict | None = None,
    filament_colors: list[str] | None = None,
    timeout_s: float | None = None,
) -> dict:
    specs = _specs(models, (".stl", ".3mf"))
    paths = [s.path for s in specs]
    dst = _path(output) if output else paths[0].with_name(_common_stem(paths) + ".3mf")
    if not output and dst in paths:
        dst = dst.with_name(dst.stem + "-project.3mf")  # invoer was zelf een 3MF met die naam
    if dst.suffix.lower() != ".3mf":
        raise BambuError("De uitvoer moet op .3mf eindigen.")
    if dst in paths:
        raise BambuError(f"De uitvoer zou het invoerbestand overschrijven: {dst}. Geef een andere naam met output.")
    _check_destination(dst)
    with cli.workdir() as w:
        return _prepare(specs, dst, printer, filament, process, arrange, orient, bed_type, settings, filament_colors, timeout_s, w)


# ----------------------------------------------------------------------------
# slicen
# ----------------------------------------------------------------------------

def _project_load_args(
    project: Path, printer: str | None, process: str | None, filament, settings: dict | None, work: Path
) -> tuple[list[str], list[str]]:
    """Profielen die opnieuw geladen moeten worden bij het slicen van een bestaand project."""
    if not (printer or process or filament or settings):
        return [], []
    idx = _index()
    try:
        ps = threemf.project_settings(project)
    except threemf.ThreeMFError as e:
        raise BambuError(str(e)) from None
    names: dict = {}
    if printer:
        names["machine"] = _resolve(idx, "machine", printer)
    if process:
        names["process"] = _resolve(idx, "process", process)
    if filament:
        names["filament"] = [_resolve(idx, "filament", f) for f in _filament_list(filament)]
    implicit: list[str] = []
    if settings:
        # Losse instellingen horen bij een profiel; laad dat profiel dan uit het project opnieuw.
        fils = ps.get("filament_settings_id") or []
        from_project = {
            "machine": ps.get("printer_settings_id"),
            "process": ps.get("print_settings_id"),
            "filament": fils[0] if len(fils) == 1 else None,
        }

        def flat(kind, name):
            try:
                return P.flat_profile(idx, kind, name) if name and idx.find(kind, name) else None
            except P.ProfileError:
                return None

        have = {k: [flat(k, n) for n in (v if isinstance(v, list) else [v])] for k, v in names.items()}
        probe = {k: flat(k, n) for k, n in from_project.items() if k not in names}
        for key in settings:
            if any(c and key in c for cs in have.values() for c in cs):
                continue
            kind = next((k for k in ("process", "filament", "machine") if probe.get(k) and key in probe[k]), None)
            if kind is None:
                raise BambuError(
                    f"Instelling '{key}' is niet te plaatsen: het profiel uit het project staat niet op deze Mac, "
                    "het project heeft meer filamenten, of de sleutel bestaat niet. Geef printer, process en filament op."
                )
            names[kind] = [from_project[kind]] if kind == "filament" else from_project[kind]
            if kind not in implicit:
                implicit.append(kind)
    cfgs, _changed, warnings = _load_profiles(idx, names, None)
    # Wat in het project al van het profiel afweek, blijft zo.
    diff = ps.get("different_settings_to_system") or []
    slot = {"process": 0, "filament": 1, "machine": len(diff) - 1}
    for kind in implicit:
        i = slot[kind]
        target = cfgs[kind][0] if kind == "filament" else cfgs[kind]
        if 0 <= i < len(diff):
            for key in filter(None, diff[i].split(";")):
                if key in ps:
                    target[key] = ps[key]
    for key, value in (settings or {}).items():
        for kind in ("process", "filament", "machine"):
            parts = cfgs.get(kind)
            parts = parts if isinstance(parts, list) else ([parts] if parts else [])
            hit = [c for c in parts if key in c]
            if hit:
                for c in hit:
                    c[key] = _coerce(value, c[key])
                break
    return _write_profiles(cfgs, work), warnings



def slice_model(
    models,
    printer: str | None = None,
    process: str | None = None,
    filament=None,
    output: str | None = None,
    arrange: bool = True,
    orient: bool = False,
    bed_type: str | None = None,
    settings: dict | None = None,
    filament_colors: list[str] | None = None,
    timeout_s: float | None = None,
) -> dict:
    specs = _specs(models, (".stl", ".3mf"))
    paths = [s.path for s in specs]
    projects = [p for p in paths if p.suffix.lower() == ".3mf" and _is_bambu(p)]
    warnings: list[str] = []
    with cli.workdir() as w:
        if projects:
            if len(specs) != 1:
                raise BambuError("Geef precies één Bambu Studio-project op, of alleen modellen (STL of 3MF zonder instellingen).")
            if not specs[0].plain:
                raise BambuError("Kopieën, draaien, schalen en filamentplek gelden voor losse modellen; gebruik daarvoor prepare_project.")
            if filament_colors:
                raise BambuError("Filamentkleuren stel je in bij prepare_project; bij een bestaand project staan ze al vast.")
            project = paths[0]
            load_args, warn = _project_load_args(project, printer, process, filament, settings, w)
            warnings += warn
            if bed_type:
                load_args += ["--curr-bed-type", bed_type]
            name = project.name[: -len(".gcode.3mf")] if project.name.lower().endswith(".gcode.3mf") else project.stem
            base = project.with_name(name)
        else:
            if not printer or not filament:
                raise BambuError("Voor het slicen van losse modellen zijn printer en filament nodig (process is optioneel).")
            project = w / "project.3mf"
            sub = w / "prep"
            (sub / "data").mkdir(parents=True)
            (sub / "out").mkdir()
            prep = _prepare(specs, project, printer, filament, process, arrange, orient, bed_type, settings, filament_colors, timeout_s, sub)
            warnings += prep.get("warnings", [])
            load_args = []
            base = paths[0].with_name(_common_stem(paths))
        dst = _path(output) if output else base.with_name(base.name + ".gcode.3mf")
        if dst.suffix.lower() != ".3mf":
            raise BambuError("De uitvoer moet op .3mf eindigen (gebruikelijk: .gcode.3mf).")
        _check_destination(dst)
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
        replaced = _place(made, dst, paths)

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
        if rp.get("filament_change_times"):
            entry["filament_changes"] = rp["filament_change_times"]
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
    if any(p.get("filament_changes") for p in out_plates):
        out["note"] += " Time and weight include the filament changes (purge and prime tower)."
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
        try:
            data = threemf.thumbnail(f, plate, "top")
        except threemf.ThreeMFError as e:
            raise BambuError(str(e)) from None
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
                else:
                    # Zonder grafische omgeving (bijvoorbeeld op een bouwserver) meldt Bambu Studio
                    # succes maar schrijft het geen plaatje.
                    info["render_error"] = (
                        "Bambu Studio schreef geen plaatje; dat gebeurt als er geen grafische omgeving is."
                    )
            except cli.CliError as e:
                info["render_error"] = str(e)
        if data is None and f.suffix.lower() == ".3mf":
            try:
                data = threemf.thumbnail(f, plate, "plate")
            except threemf.ThreeMFError as e:
                info["render_error"] = f"{info.get('render_error', '')} {e}".strip()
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
        if dst.is_dir():
            raise BambuError(f"{dst} is een map; geef een bestandsnaam op.")
        try:
            files.write_bytes(dst, data)
        except files.AccessError as e:
            raise BambuError(str(e)) from None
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
    try:
        sliced = f.suffix.lower() == ".3mf" and threemf.is_bambu(f) and threemf.is_sliced(f)
    except threemf.ThreeMFError:
        # Bambu Studio leest het bestand zelf; dat de connector het niet mag lezen houdt het openen niet tegen.
        sliced = None
    if sliced is None:
        out["note"] = "Opened in Bambu Studio. The connector itself could not read the file, so it cannot tell whether it is sliced."
    elif sliced:
        out["note"] = "Sliced file: Bambu Studio shows the preview. The user checks it and sends it to the printer there."
    else:
        out["note"] = "Project opened in Prepare. The user slices and prints in Bambu Studio."
    if was_running:
        out["note"] += " Bambu Studio was already running: it opens the file in a new window and leaves the current project alone."
    return out
