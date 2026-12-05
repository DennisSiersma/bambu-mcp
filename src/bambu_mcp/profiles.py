"""Profielen (presets) van Bambu Studio vinden en platslaan.

Bambu Studio bewaart een profiel als json met alleen de afwijkingen van een ouder
(`inherits`) en soms losse stukken die erbij horen (`include`, bijvoorbeeld de start-gcode).
De opdrachtregel lost dat niet betrouwbaar zelf op, dus hier wordt de keten gevolgd tot
één volledig json-bestand.

Er wordt alleen gelezen: uit de app-bundel en uit de eigen profielen in
`~/Library/Application Support/BambuStudio/user/`.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

KINDS = ("machine", "process", "filament")
VENDOR = "BBL"

# Sleutels die bij het bestand horen en niet bij de instellingen zelf.
_META_DROP = ("inherits", "include", "instantiation", "setting_id", "base_id", "description", "url")


class ProfileError(Exception):
    pass


def app_path() -> Path:
    return Path(os.environ.get("BAMBU_STUDIO_APP", "/Applications/BambuStudio.app"))


def binary_path() -> Path:
    return app_path() / "Contents" / "MacOS" / "BambuStudio"


def resources_dir() -> Path:
    return app_path() / "Contents" / "Resources"


def system_dir() -> Path:
    return resources_dir() / "profiles"


def user_root() -> Path:
    return Path(
        os.environ.get("BAMBU_STUDIO_USER_DIR", Path.home() / "Library/Application Support/BambuStudio/user")
    )


@dataclass(frozen=True)
class Entry:
    kind: str
    name: str
    path: Path
    source: str  # "system" of "user"


@dataclass
class Index:
    by_kind: dict[str, dict[str, Entry]] = field(default_factory=lambda: {k: {} for k in KINDS})
    models: dict[str, Path] = field(default_factory=dict)

    def find(self, kind: str, name: str) -> Entry | None:
        return self.by_kind[kind].get(name)


@lru_cache(maxsize=None)
def _read(path: Path) -> dict:
    """Leest één profielbestand. Het resultaat wordt gedeeld: niet wijzigen."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise ProfileError(f"Kon profiel niet lezen: {path.name} ({e})") from None
    if not isinstance(data, dict):
        raise ProfileError(f"Onverwachte inhoud in {path.name}")
    return data


@lru_cache(maxsize=1)
def _system_index() -> tuple[dict[str, dict[str, Entry]], dict[str, Path]]:
    base = system_dir()
    manifest = base / f"{VENDOR}.json"
    if not manifest.exists():
        raise ProfileError(f"Systeemprofielen niet gevonden in {base}. Staat Bambu Studio in /Applications?")
    data = _read(manifest)
    by_kind: dict[str, dict[str, Entry]] = {k: {} for k in KINDS}
    for kind in KINDS:
        for item in data.get(f"{kind}_list", []):
            p = base / VENDOR / item["sub_path"]
            by_kind[kind][item["name"]] = Entry(kind, item["name"], p, "system")
    models = {m["name"]: base / VENDOR / m["sub_path"] for m in data.get("machine_model_list", [])}
    return by_kind, models


def build_index() -> Index:
    """Systeemprofielen (uit de app) plus eigen profielen. Eigen profielen gaan voor bij gelijke naam."""
    sys_kinds, models = _system_index()
    idx = Index(by_kind={k: dict(v) for k, v in sys_kinds.items()}, models=dict(models))
    root = user_root()
    if root.is_dir():
        for kind in KINDS:
            for p in sorted(root.glob(f"*/{kind}/**/*.json")):
                try:
                    name = _read(p).get("name") or p.stem
                except ProfileError:
                    continue
                idx.by_kind[kind][name] = Entry(kind, name, p, "user")
    return idx


def _is_true(v) -> bool:
    return str(v).lower() in ("true", "1")


def flatten(idx: Index, kind: str, name: str, _seen: tuple[str, ...] = ()) -> tuple[dict, list[str]]:
    """Geef (volledige instellingen, keten van namen van kind naar wortel)."""
    if name in _seen:
        raise ProfileError(f"Kringverwijzing in profielen: {' -> '.join(_seen + (name,))}")
    entry = idx.find(kind, name)
    if entry is None:
        raise ProfileError(f"Profiel '{name}' ({kind}) niet gevonden.")
    own = _read(entry.path)
    merged: dict = {}
    chain = [name]
    parent = own.get("inherits")
    if parent:
        # Een eigen profiel erft van een systeemprofiel; zoek de ouder dus eerst daar.
        merged, pchain = flatten(idx, kind, parent, _seen + (name,))
        chain += pchain
    for inc in own.get("include") or []:
        inc_cfg, _ = flatten(idx, kind, inc, _seen + (name,))
        for k, v in inc_cfg.items():
            if k not in ("name", "type", "from"):
                merged[k] = v
    merged.update(own)
    return merged, chain


def flat_profile(idx: Index, kind: str, name: str) -> dict:
    """Volledig profiel in de vorm die de opdrachtregel verwacht."""
    entry = idx.find(kind, name)
    if entry is None:
        raise ProfileError(f"Profiel '{name}' ({kind}) niet gevonden. Gebruik list_presets voor de namen.")
    cfg, chain = flatten(idx, kind, name)
    root_system = next((n for n in chain if (e := idx.find(kind, n)) and e.source == "system"), "")
    for k in _META_DROP:
        cfg.pop(k, None)
    cfg["type"] = kind
    cfg["name"] = name
    if kind == "machine":
        model = model_info(idx, cfg.get("printer_model"))
        if model.get("model_id"):
            cfg["model_id"] = model["model_id"]
    if entry.source == "system":
        cfg["from"] = "system"
        cfg["inherits"] = ""
    else:
        cfg["from"] = "User"
        # Laat staan van welk systeemprofiel het komt; de waarden zelf zijn al volledig.
        cfg["inherits"] = root_system if root_system != name else ""
    return cfg


def model_info(idx: Index, model_name: str | None) -> dict:
    """Gegevens van het printermodel (o.a. model_id en de standaard bouwplaat)."""
    path = idx.models.get(model_name or "")
    if not path:
        return {}
    try:
        return _read(path)
    except ProfileError:
        return {}


def resolve_name(idx: Index, kind: str, name: str) -> str:
    """Exacte naam, anders hoofdletterongevoelig; bij twijfel een fout met suggesties."""
    names = idx.by_kind[kind]
    if name in names:
        return name
    low = name.strip().lower()
    hits = [n for n in names if n.lower() == low]
    if len(hits) == 1:
        return hits[0]
    import difflib

    close = difflib.get_close_matches(name, list(names), n=5, cutoff=0.5)
    part = [n for n in names if low in n.lower()][:8]
    tips = list(dict.fromkeys(close + part))[:8]
    label = {"machine": "Printer", "process": "Procesprofiel", "filament": "Filament"}[kind]
    hint = f" Bedoel je: {'; '.join(tips)}?" if tips else " Gebruik list_presets voor de namen."
    raise ProfileError(f"{label} '{name}' niet gevonden.{hint}")


def summarize(idx: Index, kind: str, name: str) -> dict:
    cfg, chain = flatten(idx, kind, name)
    entry = idx.find(kind, name)
    out = {"name": name, "source": entry.source if entry else "?"}
    if len(chain) > 1:
        out["inherits"] = chain[1]
    if kind == "machine":
        out["model"] = cfg.get("printer_model")
        out["nozzle"] = _first(cfg.get("nozzle_diameter"))
        out["default_process"] = cfg.get("default_print_profile")
    elif kind == "process":
        out["layer_height"] = cfg.get("layer_height")
    else:
        out["type"] = _first(cfg.get("filament_type"))
        out["vendor"] = _first(cfg.get("filament_vendor"))
        out["nozzle_temp"] = _first(cfg.get("nozzle_temperature"))
    return out


def _first(v):
    if isinstance(v, list):
        return v[0] if v else None
    return v


def compatible_with(cfg: dict, printer: str) -> bool:
    """Volgt `compatible_printers`; een leeg of ontbrekend lijstje telt als 'past overal'."""
    printers = cfg.get("compatible_printers")
    if not printers:
        return True
    if isinstance(printers, str):
        printers = [printers]
    return printer in printers


def list_names(idx: Index, kind: str, printer: str | None = None, search: str | None = None) -> list[dict]:
    """Bruikbare (instantieerbare) profielen van één soort, eventueel passend bij een printer."""
    out = []
    needle = (search or "").lower()
    for name, entry in sorted(idx.by_kind[kind].items()):
        if needle and needle not in name.lower():
            continue
        try:
            own = _read(entry.path)
        except ProfileError:
            continue
        if entry.source == "system" and not _is_true(own.get("instantiation", "false")):
            continue
        if entry.source == "user" and "instantiation" in own and not _is_true(own["instantiation"]):
            continue
        if kind == "machine" and own.get("type") == "machine_model":
            continue
        try:
            cfg, _ = flatten(idx, kind, name)
        except ProfileError:
            continue
        if printer and kind != "machine" and not compatible_with(cfg, printer):
            continue
        out.append(summarize(idx, kind, name))
    return out
