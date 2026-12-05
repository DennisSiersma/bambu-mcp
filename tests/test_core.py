import os
from pathlib import Path

import pytest

from bambu_mcp import core, threemf

from conftest import needs_app, needs_render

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
    assert not list(tmp_path.glob("result.json"))


@needs_app
@needs_render
def test_render_plate(cube, tmp_path):
    project = tmp_path / "kubus.3mf"
    core.prepare_project([str(cube)], X1C, "Generic PETG", output=str(project))
    png, meta = core.render_plate(str(project))
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and "export-png" in meta["rendered_by"]
    assert not list(tmp_path.glob("result.json"))


def test_common_stem():
    stem = lambda *names: core._common_stem([Path(n) for n in names])
    assert stem("Fiat500-onder.stl") == "Fiat500-onder"
    assert stem("Fiat500-onder.stl", "Fiat500-boven.stl") == "Fiat500"
    assert stem("a.stl", "b.stl") == "a-plaat"


@needs_app
def test_slicing_stl_requires_printer(cube):
    with pytest.raises(core.BambuError, match="printer en filament"):
        core.slice_model([str(cube)])


def test_specs_accept_paths_and_options(cube):
    plain, rich = core._specs([str(cube), {"path": str(cube), "copies": 3, "rotate_x": 180, "filament": 2}], (".stl",))
    assert plain.plain and not plain.transformed
    assert rich.copies == 3 and rich.transformed and rich.filament == 2
    assert not core._specs([{"path": str(cube), "rotate_z": 360}], (".stl",))[0].transformed
    for bad in ({"path": str(cube), "copies": 0}, {"path": str(cube), "scale": 0}, {"path": str(cube), "kleur": "rood"}, {}):
        with pytest.raises(core.BambuError):
            core._specs([bad], (".stl",))


def test_colors_default_and_validate():
    assert core._colors([{}, {}], None) == core.PALETTE[:2]
    assert core._colors([{"default_filament_colour": ["#112233"]}, {}], [None, "#abcdef"]) == ["#112233", "#ABCDEF"]
    with pytest.raises(core.BambuError):
        core._colors([{}], ["rood"])
    with pytest.raises(core.BambuError):
        core._colors([{}], ["#000000", "#FFFFFF"])


def test_project_values_move_tower_only_when_needed():
    ps = {"enable_prime_tower": "1", "wipe_tower_x": ["165"], "wipe_tower_y": ["238"],
          "printable_area": ["0x0", "256x0", "256x256", "0x256"]}
    notes: list[str] = []
    assert core._project_values(ps, {}, 2, notes) == {"wipe_tower_y": ["214"]} and notes
    assert core._project_values(ps, {}, 1, []) == {}                       # één filament: geen toren
    assert core._project_values({**ps, "wipe_tower_y": ["200"]}, {}, 2, []) == {}
    assert core._project_values(ps, {"wipe_tower_y": 150, "wipe_tower_x": 30}, 2, []) == {
        "wipe_tower_y": ["150"], "wipe_tower_x": ["30"]}
    with pytest.raises(core.BambuError, match="wipe_tower_y"):
        core._project_values(ps, {"wipe_tower_z": 1}, 2, [])


@needs_app
def test_copies_rotation_and_scale(cube, tmp_path):
    project = tmp_path / "p.3mf"
    p = core.prepare_project([{"path": str(cube), "copies": 3}, {"path": str(cube), "rotate_x": 90, "scale": 0.5}],
                             X1C, "Generic PETG", output=str(project))
    assert p["object_count"] == 4 and len(p["plates"]) == 1
    assert {"model": "kubus.stl", "size_mm": [10.0, 10.0, 10.0], "rotated_xyz_deg": [90.0, 0.0, 0.0], "scale": 0.5} in p["models"]
    sizes = sorted(o["size_mm"][2] for o in core.model_info(str(project))["objects"])
    assert sizes == [10.0, 20.0, 20.0, 20.0]
    r = core.slice_model([str(project)])
    assert r["plates"][0]["layers"] == 100 and len(r["plates"][0]["objects"]) == 4


@needs_app
def test_two_filaments(cube, tmp_path):
    fils = ["Generic PETG", "Bambu PETG Basic @BBL X1C"]
    r = core.slice_model([str(cube), {"path": str(cube), "filament": 2}], printer=X1C, filament=fils,
                         filament_colors=["#FFFFFF", "#FF0000"], output=str(tmp_path / "duo.gcode.3mf"))
    plate = r["plates"][0]
    assert r["filaments"] == fils and [f["slot"] for f in plate["filaments"]] == [1, 2]
    assert [f["color"] for f in plate["filaments"]] == ["#FFFFFF", "#FF0000"]
    assert all(f["used_g"] > 1 for f in plate["filaments"]) and plate["filament_changes"] > 50
    with pytest.raises(core.BambuError, match="filament 3 bestaat niet"):
        core.prepare_project([{"path": str(cube), "filament": 3}], X1C, fils, output=str(tmp_path / "x.3mf"))


@needs_app
def test_support_in_second_filament_slices(cube, tmp_path):
    """Zonder de torencorrectie keurt Bambu Studio hier zijn eigen gcode af."""
    r = core.slice_model([{"path": str(cube), "rotate_x": 45}], printer=X1C,
                         filament=["Generic PETG", "Bambu PETG Basic @BBL X1C"],
                         settings={"enable_support": True, "support_interface_filament": 2},
                         output=str(tmp_path / "steun.gcode.3mf"))
    assert r["support_used"] and any("prime tower" in w for w in r["warnings"])


@needs_app
def test_plain_3mf_without_bambu_settings(box_3mf, tmp_path):
    info = core.model_info(str(box_3mf))
    assert info["objects"][0]["size_mm"] == [30.0, 20.0, 10.0] and "project" not in info
    project = tmp_path / "balk-project.3mf"   # standaardnaam: niet over de invoer heen
    p = core.prepare_project([{"path": str(box_3mf), "copies": 2}], X1C, "Generic PETG")
    assert p["project"] == str(project.resolve()) and box_3mf.exists()
    assert p["object_count"] == 2 and p["models"][0]["from"] == "balk.3mf"
    assert core.slice_model([str(project)])["plates"][0]["layers"] == 50
    with pytest.raises(core.BambuError, match="al een Bambu Studio-project"):
        core.prepare_project([str(project)], X1C, "Generic PETG", output=str(tmp_path / "nogmaals.3mf"))
    with pytest.raises(core.BambuError, match="overschrijven"):
        core.prepare_project([str(box_3mf)], X1C, "Generic PETG", output=str(box_3mf))


def test_render_without_graphics_says_so(cube, monkeypatch):
    """Zonder grafische omgeving meldt Bambu Studio succes maar schrijft het geen plaatje."""
    from bambu_mcp import cli

    def fake_run(args, work, timeout=None, check=True):
        return cli.CliRun(0, "", "", work / "out")

    monkeypatch.setattr(cli, "run", fake_run)
    with pytest.raises(core.BambuError, match="geen grafische omgeving"):
        core.render_plate(str(cube))
