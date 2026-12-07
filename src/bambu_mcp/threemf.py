"""Lezen en bijwerken van 3MF-bestanden van Bambu Studio (project en geslicet)."""

from __future__ import annotations

import json
import os
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from . import files

PROJECT_SETTINGS = "Metadata/project_settings.config"
MODEL_SETTINGS = "Metadata/model_settings.config"
SLICE_INFO = "Metadata/slice_info.config"

# Op objectniveau horen alleen deze sleutels thuis als er niets per object is ingesteld.
_KEEP_OBJECT_KEYS = {"name", "extruder"}


class ThreeMFError(Exception):
    pass


class ThreeMFAccessError(ThreeMFError):
    """Het bestand mag niet gelezen worden; dat zegt niets over wat erin staat."""


def _open(path: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except PermissionError as e:
        raise ThreeMFAccessError(files.read_error(Path(path), e)) from None
    except (OSError, zipfile.BadZipFile) as e:
        raise ThreeMFError(f"Kon {Path(path).name} niet openen als 3MF: {e}") from None


def is_bambu(path: Path) -> bool:
    """Of dit een Bambu Studio-project is. Een bestand dat niet gelezen mag worden geeft een fout,
    geen "nee": anders wordt een project stilzwijgend als los model behandeld."""
    try:
        with _open(path) as z:
            return PROJECT_SETTINGS in z.namelist()
    except ThreeMFAccessError:
        raise
    except ThreeMFError:
        return False


def project_settings(path: Path) -> dict:
    with _open(path) as z:
        if PROJECT_SETTINGS not in z.namelist():
            return {}
        try:
            return json.loads(z.read(PROJECT_SETTINGS))
        except ValueError:
            return {}


def is_sliced(path: Path) -> bool:
    with _open(path) as z:
        return any(re.fullmatch(r"Metadata/plate_\d+\.gcode", n) for n in z.namelist())


def summary(path: Path) -> dict:
    """Korte samenvatting van de instellingen in een Bambu-3MF."""
    ps = project_settings(path)
    if not ps:
        return {}
    diff = ps.get("different_settings_to_system") or []
    out = {
        "printer": ps.get("printer_settings_id"),
        "process": ps.get("print_settings_id"),
        "filaments": ps.get("filament_settings_id"),
        "filament_types": ps.get("filament_type"),
        "bed_type": ps.get("curr_bed_type"),
        "layer_height": ps.get("layer_height"),
        "sparse_infill_density": ps.get("sparse_infill_density"),
        "wall_loops": ps.get("wall_loops"),
        "enable_support": ps.get("enable_support") in ("1", 1, True, "true"),
        "support_type": ps.get("support_type"),
        "brim_type": ps.get("brim_type"),
        "sliced": is_sliced(path),
    }
    changed = [k for part in diff for k in part.split(";") if k]
    if changed:
        out["changed_from_preset"] = changed
    return out


def plates(path: Path) -> list[dict]:
    """Platen met de objecten die erop staan, uit model_settings.config."""
    with _open(path) as z:
        if MODEL_SETTINGS not in z.namelist():
            return []
        try:
            root = ET.fromstring(z.read(MODEL_SETTINGS))
        except ET.ParseError as e:
            raise ThreeMFError(f"model_settings.config in {Path(path).name} is geen geldige XML: {e}") from None
    names = {}
    for obj in root.findall("object"):
        for md in obj.findall("metadata"):
            if md.get("key") == "name":
                names[obj.get("id")] = md.get("value")
    out = []
    for plate in root.findall("plate"):
        meta = {md.get("key"): md.get("value") for md in plate.findall("metadata")}
        objs = []
        for inst in plate.findall("model_instance"):
            im = {md.get("key"): md.get("value") for md in inst.findall("metadata")}
            objs.append(names.get(im.get("object_id"), f"object {im.get('object_id')}"))
        out.append({"plate": int(meta.get("plater_id", len(out) + 1)), "name": meta.get("plater_name") or "", "objects": objs})
    return out


def object_names(path: Path) -> list[str]:
    try:
        with _open(path) as z:
            if MODEL_SETTINGS not in z.namelist():
                return []
            root = ET.fromstring(z.read(MODEL_SETTINGS))
    except ThreeMFAccessError:
        raise
    except (ET.ParseError, ThreeMFError):
        return []
    out = []
    for obj in root.findall("object"):
        name = next((md.get("value") for md in obj.findall("metadata") if md.get("key") == "name"), None)
        out.append(name or f"object {obj.get('id')}")
    return out


def _gcode_header(z: zipfile.ZipFile, plate: int) -> dict:
    name = f"Metadata/plate_{plate}.gcode"
    if name not in z.namelist():
        return {}
    with z.open(name) as f:
        head = f.read(4096).decode("utf-8", errors="replace")
    out: dict = {}
    m = re.search(r"total layer number:\s*(\d+)", head)
    if m:
        out["layers"] = int(m.group(1))
    m = re.search(r"model printing time:\s*([^;\n]+);\s*total estimated time:\s*([^\n]+)", head)
    if m:
        out["model_time"] = m.group(1).strip()
        out["total_time"] = m.group(2).strip()
    m = re.search(r"max_z_height:\s*([\d.]+)", head)
    if m:
        out["max_z_mm"] = float(m.group(1))
    return out


def _num(v, cast=float):
    try:
        return cast(v)
    except (TypeError, ValueError):
        return None


def slice_info(path: Path) -> list[dict]:
    """Per plaat: tijd, gewicht, lengte, lagen, steun en waarschuwingen uit een geslicet 3MF."""
    with _open(path) as z:
        if SLICE_INFO not in z.namelist():
            return []
        try:
            root = ET.fromstring(z.read(SLICE_INFO))
        except ET.ParseError as e:
            raise ThreeMFError(f"slice_info.config is geen geldige XML: {e}") from None
        out = []
        for plate in root.findall("plate"):
            meta = {md.get("key"): md.get("value") for md in plate.findall("metadata")}
            idx = _num(meta.get("index"), int) or len(out) + 1
            filaments = []
            for f in plate.findall("filament"):
                filaments.append(
                    {
                        "slot": _num(f.get("id"), int),
                        "type": f.get("type"),
                        "color": f.get("color"),
                        "used_m": _num(f.get("used_m")),
                        "used_g": _num(f.get("used_g")),
                        "used_for_support": f.get("used_for_support") == "true",
                    }
                )
            info = {
                "plate": idx,
                "print_time_s": _num(meta.get("prediction"), int),
                "filament_g": _num(meta.get("weight")),
                "filament_m": round(sum(f["used_m"] or 0 for f in filaments), 2),
                "support_used": meta.get("support_used") == "true",
                "objects": [o.get("name") for o in plate.findall("object")],
                "filaments": filaments,
                "warnings": [
                    {k: w.get(k) for k in ("msg", "level", "error_code") if w.get(k) is not None}
                    for w in plate.findall("warning")
                ],
            }
            info.update(_gcode_header(z, idx))
            out.append(info)
        return out


def thumbnail(path: Path, plate: int = 1, kind: str = "plate") -> bytes | None:
    """Ingebouwd plaatje uit het 3MF: 'plate' (schuin) of 'top' (bovenaanzicht)."""
    with _open(path) as z:
        name = f"Metadata/{kind}_{plate}.png"
        return z.read(name) if name in z.namelist() else None


def clean_model_settings(text: str) -> tuple[str, int]:
    """Haal instellingen weg die de opdrachtregel ten onrechte per object wegschrijft.

    Met `--orient` zet Bambu Studio 02.09 het hele procesprofiel op elk object. Daardoor is de
    XML ongeldig (aanhalingstekens in `compatible_printers`) en zouden die waarden in de app
    het procesprofiel overstemmen. Alleen de naam en de extruder blijven staan.
    """
    out = []
    in_obj = in_part = False
    removed = 0
    for line in text.splitlines(keepends=True):
        s = line.strip()
        if s.startswith("<object"):
            in_obj, in_part = True, False
        elif s.startswith("</object"):
            in_obj = False
        elif s.startswith("<part"):
            in_part = True
        elif s.startswith("</part"):
            in_part = False
        elif in_obj and not in_part and s.startswith("<metadata key="):
            m = re.match(r'<metadata key="([^"]*)"', s)
            if m and m.group(1) not in _KEEP_OBJECT_KEYS:
                removed += 1
                continue
        out.append(line)
    return "".join(out), removed


def rewrite(path: Path, changes: dict[str, bytes]) -> None:
    """Vervang bestanden in het 3MF; de rest gaat ongewijzigd mee."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = changes[item.filename] if item.filename in changes else zin.read(item.filename)
                zout.writestr(item, data)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def repair_project(path: Path, changed: dict[str, list[str]] | None = None, project_values: dict | None = None) -> dict:
    """Maak een door de opdrachtregel geschreven project schoon en leg vast wat van het profiel afwijkt.

    `changed` = {"process": [...], "filament": [...], "machine": [...]}: sleutels die bewust anders zijn
    dan het gekozen profiel. Ze komen in `different_settings_to_system`, zodat de app ze als wijziging
    op het profiel toont en ze niet vervangt door de profielwaarde.
    `project_values`: waarden die bij het project horen en in geen profiel staan (zoals de plek van de
    afveegtoren); ze worden rechtstreeks in de projectinstellingen gezet.
    """
    changes: dict[str, bytes] = {}
    report = {"object_settings_removed": 0}
    with _open(path) as z:
        names = z.namelist()
        if MODEL_SETTINGS in names:
            text = z.read(MODEL_SETTINGS).decode("utf-8", errors="replace")
            cleaned, removed = clean_model_settings(text)
            if removed:
                changes[MODEL_SETTINGS] = cleaned.encode("utf-8")
                report["object_settings_removed"] = removed
            try:
                ET.fromstring(cleaned)
            except ET.ParseError as e:
                raise ThreeMFError(f"Het project is niet te repareren (model_settings.config: {e}).") from None
        if ((changed and any(changed.values())) or project_values) and PROJECT_SETTINGS in names:
            ps = json.loads(z.read(PROJECT_SETTINGS))
            for key, value in (project_values or {}).items():
                ps[key] = value
            changed = changed or {}
            n_fil = max(1, len(ps.get("filament_settings_id") or [1]))
            diff = list(ps.get("different_settings_to_system") or [])
            diff += [""] * (n_fil + 2 - len(diff))

            def merge(i: int, keys: list[str]) -> None:
                have = [k for k in diff[i].split(";") if k]
                diff[i] = ";".join(sorted(set(have) | set(keys)))

            merge(0, changed.get("process", []))
            for i in range(1, n_fil + 1):
                merge(i, changed.get("filament", []))
            merge(n_fil + 1, changed.get("machine", []))
            ps["different_settings_to_system"] = diff
            changes[PROJECT_SETTINGS] = json.dumps(ps, indent=4, ensure_ascii=False).encode("utf-8")
    if changes:
        rewrite(path, changes)
    return report
