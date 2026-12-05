import os

import pytest

from bambu_mcp import core, threemf

from conftest import needs_app

X1C = "Bambu Lab X1 Carbon 0.4 nozzle"


def test_fmt_time():
    assert core.fmt_time(1560) == "26m 00s"
    assert core.fmt_time(3900) == "1u 05m"
    assert core.fmt_time(None) is None


def test_coerce_keeps_shape():
    assert core._coerce(True, "0") == "1"
    assert core._coerce(3, "2") == "3"
    assert core._coerce(100, ["200", "350"]) == ["100", "100"]
    assert core._coerce(["1", "2"], ["0", "0"]) == ["1", "2"]


def test_parse_info_ignores_log_lines():
    text = """[2026-12-05 10:18:32.059905] [0x1] [warning] [BambuStudio.cpp:1917 run] cli mode
[a.stl]
size_x = 79.750000
size_y = 35.699997
size_z = 21.500010
number_of_facets = 5824
manifold = yes
number_of_parts =  1
volume = 8876.612305
"""
    assert core._parse_info(text) == [
        {"size_mm": [79.75, 35.7, 21.5], "volume_cm3": 8.877, "triangles": 5824, "bodies": 1, "manifold": True}
    ]


def test_missing_file_gives_clear_error():
    with pytest.raises(core.BambuError, match="bestaat niet"):
        core.model_info("/bestaat/niet.stl")


@needs_app
def test_cube_from_stl_to_sliced_file(cube, tmp_path):
    info = core.model_info(str(cube))
    assert info["objects"][0]["size_mm"] == [20.0, 20.0, 20.0] and info["total_volume_cm3"] == 8.0

    project = tmp_path / "kubus.3mf"
    p = core.prepare_project([str(cube)], X1C, "Generic PETG", output=str(project), orient=True,
                             settings={"sparse_infill_density": "25%"})
    assert p["process"] == "0.20mm Standard @BBL X1C" and p["plates"][0]["objects"] == ["kubus.stl"]
    assert p["changed_settings"] == ["sparse_infill_density"]
    s = threemf.summary(project)
    assert s["filament_types"] == ["PETG"] and s["sparse_infill_density"] == "25%" and not s["sliced"]

    r = core.slice_model([str(project)])
    plate = r["plates"][0]
    assert os.path.exists(r["sliced_file"]) and r["sliced_file"].endswith("kubus.gcode.3mf")
    assert plate["layers"] == 100 and plate["print_time_s"] > 300
    assert 2.0 < r["total"]["filament_g"] < 12.0   # 8 cm3 massief PETG zou ~10 g zijn
    assert r["filaments"] == ["Generic PETG"] and r["support_used"] is False

    png, meta = core.render_plate(str(project))
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and "export-png" in meta["rendered_by"]
    assert not list(tmp_path.glob("result.json"))


@needs_app
def test_slicing_stl_requires_printer(cube):
    with pytest.raises(core.BambuError, match="printer en filament"):
        core.slice_model([str(cube)])
