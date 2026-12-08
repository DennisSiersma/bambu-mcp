"""Uitvoer neerzetten en teruglezen, ook als het systeem dat tegenhoudt.

Op 7 december 2026 blokkeerde beveiligingssoftware de Python van de connector op een externe schijf:
een nieuw bestand aanmaken en vullen mocht, een bestaand bestand openen, hernoemen of wissen gaf
"[Errno 1] Operation not permitted". `blokkade` bootst precies dat na, zodat de tests zonder die
schijf en zonder die software draaien.
"""

import errno
import os
import shutil
import zipfile
from pathlib import Path

import pytest

from bambu_mcp import cli, core, files, threemf

from conftest import needs_app

EPERM = "Operation not permitted"


@pytest.fixture
def blokkade(tmp_path, monkeypatch):
    """Map waarin bestaande bestanden niet geopend, hernoemd of gewist mogen worden (nieuwe aanmaken mag)."""
    root = tmp_path / "schijf"
    root.mkdir()
    base = root.resolve()

    def inside(p) -> bool:
        return isinstance(p, (str, os.PathLike)) and Path(os.fspath(p)).resolve().is_relative_to(base)

    def deny(p):
        raise PermissionError(errno.EPERM, EPERM, os.fspath(p))

    real_open, real_replace, real_unlink, real_zip = os.open, os.replace, os.unlink, zipfile.ZipFile

    def fake_open(path, flags, *args, **kwargs):
        if inside(path) and os.path.lexists(path):
            deny(path)
        return real_open(path, flags, *args, **kwargs)

    def fake_replace(src, dst, **kwargs):
        if inside(src) or inside(dst):
            deny(src)
        return real_replace(src, dst, **kwargs)

    def fake_unlink(path, **kwargs):
        if inside(path):
            deny(path)
        return real_unlink(path, **kwargs)

    def fake_zip(file, *args, **kwargs):
        if inside(file) and os.path.lexists(file):
            deny(file)
        return real_zip(file, *args, **kwargs)

    monkeypatch.setattr(os, "open", fake_open)
    monkeypatch.setattr(os, "replace", fake_replace)
    monkeypatch.setattr(os, "unlink", fake_unlink)
    monkeypatch.setattr(threemf.zipfile, "ZipFile", fake_zip)
    return root


def _project(path: Path) -> Path:
    """Kleinste bestand dat als Bambu Studio-project telt."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(threemf.PROJECT_SETTINGS, "{}")
    return path


def _source(tmp_path: Path, data: bytes = b"PK-inhoud") -> Path:
    work = tmp_path / "werk"
    work.mkdir(exist_ok=True)
    src = work / "project.3mf"
    src.write_bytes(data)
    return src


# ----------------------------------------------------------------------------
# gewoon neerzetten
# ----------------------------------------------------------------------------
def test_place_creates_missing_folders(tmp_path):
    src = _source(tmp_path)
    dst = tmp_path / "uit" / "print" / "hoes.3mf"
    assert files.place(src, dst) is False
    assert dst.read_bytes() == b"PK-inhoud"
    assert not src.exists()
    assert os.listdir(dst.parent) == ["hoes.3mf"]  # geen tijdelijk bestand achtergebleven


def test_place_replaces_existing_file(tmp_path):
    dst = tmp_path / "hoes.3mf"
    dst.write_bytes(b"oud")
    assert files.place(_source(tmp_path, b"nieuw"), dst) is True
    assert dst.read_bytes() == b"nieuw"
    assert sorted(os.listdir(tmp_path)) == ["hoes.3mf", "werk"]


def test_write_bytes(tmp_path):
    dst = tmp_path / "plaatjes" / "plaat.png"
    assert files.write_bytes(dst, b"png") is False
    assert files.write_bytes(dst, b"png2") is True
    assert dst.read_bytes() == b"png2"
    assert os.listdir(dst.parent) == ["plaat.png"]


# ----------------------------------------------------------------------------
# mislukken zonder half resultaat
# ----------------------------------------------------------------------------
def _full_disk(monkeypatch):
    def fail(*_args, **_kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(files.shutil, "copyfileobj", fail)


def test_failed_copy_leaves_nothing_behind(tmp_path, monkeypatch):
    src = _source(tmp_path)
    dst = tmp_path / "uit" / "print" / "hoes.3mf"
    _full_disk(monkeypatch)
    with pytest.raises(files.AccessError) as e:
        files.place(src, dst)
    assert "No space left on device" in str(e.value)
    assert "geen bestand aangemaakt" in str(e.value)
    assert "Achtergebleven" not in str(e.value)
    assert not (tmp_path / "uit").exists()  # ook de mappen die ervoor zijn aangemaakt zijn weer weg
    assert src.exists()


def test_failed_copy_keeps_existing_file(tmp_path, monkeypatch):
    dst = tmp_path / "hoes.3mf"
    dst.write_bytes(b"oud")
    _full_disk(monkeypatch)
    with pytest.raises(files.AccessError) as e:
        files.place(_source(tmp_path, b"nieuw"), dst)
    assert "niet gewijzigd" in str(e.value)
    assert dst.read_bytes() == b"oud"
    assert sorted(os.listdir(tmp_path)) == ["hoes.3mf", "werk"]


# ----------------------------------------------------------------------------
# de blokkade van 7 december 2026
# ----------------------------------------------------------------------------
def test_explain_tells_block_from_permissions():
    block = files.explain(PermissionError(errno.EPERM, EPERM))
    assert "beveiligingssoftware" in block and files.program() in block
    rights = files.explain(PermissionError(errno.EACCES, "Permission denied"))
    assert "rechten" in rights and "beveiligingssoftware" not in rights
    assert files.explain(OSError(errno.ENOSPC, "No space left on device")) == ""


def test_blocked_destination_is_refused_before_anything_is_written(tmp_path, blokkade):
    (blokkade / "stl").mkdir()
    (blokkade / "model.stl").write_bytes(b"stl")
    src = _source(tmp_path)
    dst = blokkade / "print" / "hoes.3mf"  # de map print/ bestaat nog niet, zoals op 7 december
    with pytest.raises(files.AccessError) as e:
        files.place(src, dst)
    msg = str(e.value)
    assert EPERM in msg and "beveiligingssoftware" in msg and files.program() in msg
    assert "Er is niets aangemaakt of gewijzigd" in msg
    assert not dst.parent.exists()
    assert src.exists()


def test_blocked_existing_destination_is_refused(tmp_path, blokkade):
    dst = blokkade / "hoes.3mf"
    dst.write_bytes(b"oud")
    with pytest.raises(files.AccessError) as e:
        files.place(_source(tmp_path, b"nieuw"), dst)
    assert "Er is niets aangemaakt of gewijzigd" in str(e.value)
    assert dst.read_bytes() == b"oud"
    assert os.listdir(blokkade) == ["hoes.3mf"]


def test_block_found_while_writing_names_what_is_left(tmp_path, blokkade):
    """Staat er bij de bestemming niets om de toegang mee te proberen, dan blijkt de blokkade pas bij het
    op zijn plek zetten. Het tijdelijke bestand mag dan niet meer weg; de melding noemt het."""
    src = _source(tmp_path)
    dst = blokkade / "print" / "hoes.3mf"
    with pytest.raises(files.AccessError) as e:
        files.place(src, dst)
    msg = str(e.value)
    left = [p for p in dst.parent.iterdir()]
    assert EPERM in msg and "geen bestand aangemaakt" in msg
    assert not dst.exists()  # onder de gevraagde naam staat niets, dus ook geen bestand dat af lijkt
    assert len(left) == 1 and left[0].name.endswith(".tmp")
    assert "Achtergebleven" in msg and str(left[0]) in msg
    assert src.exists()


def test_unreadable_project_is_an_error_not_a_loose_model(tmp_path, blokkade):
    project = _project(blokkade / "hoes.3mf")
    with pytest.raises(threemf.ThreeMFAccessError) as e:
        threemf.is_bambu(project)
    assert EPERM in str(e.value) and str(project) in str(e.value)
    # Een bestand dat wel te lezen is maar geen 3MF is, blijft gewoon "geen project".
    loose = tmp_path / "geen-zip.3mf"
    loose.write_bytes(b"geen zip")
    assert threemf.is_bambu(loose) is False


def test_slice_reports_unreadable_project(blokkade, monkeypatch):
    """Op 7 december viel slice hier terug op "losse modellen" en vroeg om printer en filament."""
    project = _project(blokkade / "hoes.3mf")
    monkeypatch.setattr(cli, "run", lambda *a, **k: pytest.fail("Bambu Studio hoort hier niet gestart te worden"))
    with pytest.raises(core.BambuError) as e:
        core.slice_model(str(project))
    assert EPERM in str(e.value) and "beveiligingssoftware" in str(e.value)
    assert "losse modellen" not in str(e.value)


def test_prepare_refuses_blocked_output_before_running_bambu_studio(cube, blokkade, monkeypatch):
    (blokkade / "model.stl").write_bytes(b"stl")
    monkeypatch.setattr(cli, "run", lambda *a, **k: pytest.fail("Bambu Studio hoort hier niet gestart te worden"))
    out = blokkade / "print" / "kubus.3mf"
    with pytest.raises(core.BambuError) as e:
        core.prepare_project(str(cube), "Bambu Lab X1 Carbon 0.4 nozzle", "Generic PETG", output=str(out))
    assert EPERM in str(e.value) and "Er is niets aangemaakt of gewijzigd" in str(e.value)
    assert not out.parent.exists()


# ----------------------------------------------------------------------------
# op de echte schijf, alleen op verzoek
# ----------------------------------------------------------------------------
EXTERNAL = os.environ.get("BAMBU_MCP_TEST_DIR")


@needs_app
@pytest.mark.skipif(not EXTERNAL, reason="zet BAMBU_MCP_TEST_DIR op een map op de schijf die je wilt proberen")
def test_round_trip_on_the_given_disk(cube):
    """De stappen van 7 december op een echte plek: project schrijven in een nieuwe map, teruglezen, slicen.

    Draai dit met de Python waar de server mee draait; een blokkade geldt per programma.
    """
    root = Path(EXTERNAL) / f"bambu-mcp-proef-{os.getpid()}"
    project = root / "print" / "kubus.3mf"
    try:
        p = core.prepare_project([str(cube)], "Bambu Lab X1 Carbon 0.4 nozzle", "Generic PETG", output=str(project))
        assert p["project"] == str(project.resolve()) and project.is_file()
        assert os.listdir(project.parent) == ["kubus.3mf"]
        info = core.model_info(str(project))
        assert info["project"]["printer"] == "Bambu Lab X1 Carbon 0.4 nozzle" and info["object_count"] == 1
        r = core.slice_model([str(project)])
        assert r["sliced_file"] == str(project.with_name("kubus.gcode.3mf").resolve())
        assert threemf.is_sliced(Path(r["sliced_file"]))
        assert sorted(os.listdir(project.parent)) == ["kubus.3mf", "kubus.gcode.3mf"]
    finally:
        shutil.rmtree(root, ignore_errors=True)
