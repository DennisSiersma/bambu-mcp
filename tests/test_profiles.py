import json

import pytest

from bambu_mcp import profiles as P

from conftest import needs_app

X1C = "Bambu Lab X1 Carbon 0.4 nozzle"


def _write(d, kind, name, **cfg):
    f = d / kind / f"{name}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"name": name, **cfg}))
    return P.Entry(kind, name, f, "system")


def test_flatten_merges_parent_include_and_own(tmp_path):
    idx = P.Index()
    for e in (
        _write(tmp_path, "process", "root", layer_height="0.2", wall_loops="2", sparse_infill_density="15%"),
        _write(tmp_path, "process", "stuk", instantiation="false", wall_loops="9", brim_width="5"),
        _write(tmp_path, "process", "kind", inherits="root", include=["stuk"], sparse_infill_density="30%",
               instantiation="true", setting_id="X"),
    ):
        idx.by_kind["process"][e.name] = e
    cfg = P.flat_profile(idx, "process", "kind")
    assert cfg["layer_height"] == "0.2"          # van de ouder
    assert cfg["wall_loops"] == "9"              # include gaat voor de ouder
    assert cfg["brim_width"] == "5"
    assert cfg["sparse_infill_density"] == "30%"  # eigen waarde gaat voor
    assert cfg["inherits"] == "" and "include" not in cfg and "setting_id" not in cfg
    assert cfg["type"] == "process" and cfg["name"] == "kind" and cfg["from"] == "system"


def test_flatten_detects_cycle(tmp_path):
    idx = P.Index()
    for e in (_write(tmp_path, "process", "a", inherits="b"), _write(tmp_path, "process", "b", inherits="a")):
        idx.by_kind["process"][e.name] = e
    with pytest.raises(P.ProfileError):
        P.flat_profile(idx, "process", "a")


def test_compatible_with():
    assert P.compatible_with({"compatible_printers": [X1C]}, X1C)
    assert not P.compatible_with({"compatible_printers": ["Bambu Lab A1 0.4 nozzle"]}, X1C)
    assert P.compatible_with({}, X1C)


@needs_app
def test_system_presets_flatten_completely():
    idx = P.build_index()
    machine = P.flat_profile(idx, "machine", X1C)
    process = P.flat_profile(idx, "process", "0.20mm Standard @BBL X1C")
    filament = P.flat_profile(idx, "filament", "Generic PETG")
    assert machine["model_id"] == "BL-P001"
    assert "G28" in machine["machine_start_gcode"] or len(machine["machine_start_gcode"]) > 500  # uit include
    assert machine["printable_area"] and process["layer_height"] == "0.2"
    assert filament["filament_type"] == ["PETG"] and float(filament["filament_density"][0]) > 1.2
    for cfg in (machine, process, filament):
        assert cfg["inherits"] == "" and "include" not in cfg and cfg["from"] == "system"


@needs_app
def test_every_usable_preset_flattens():
    """Geen enkel bruikbaar profiel mag op een ontbrekende ouder of include stuklopen."""
    idx = P.build_index()
    broken = []
    for kind in P.KINDS:
        for row in P.list_names(idx, kind):
            try:
                P.flat_profile(idx, kind, row["name"])
            except P.ProfileError as e:
                broken.append(f"{kind}/{row['name']}: {e}")
    assert not broken, broken[:5]


@needs_app
def test_resolve_name_suggests():
    idx = P.build_index()
    assert P.resolve_name(idx, "filament", "generic petg") == "Generic PETG"
    with pytest.raises(P.ProfileError, match="Generic PETG"):
        P.resolve_name(idx, "filament", "Generic PETX")
