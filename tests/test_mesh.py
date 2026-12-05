import pytest

from bambu_mcp import mesh


def test_read_write_roundtrip(cube, tmp_path):
    verts = mesh.read_stl(cube)
    assert len(verts) == 12 * 9 and mesh.size(verts) == [20.0, 20.0, 20.0]
    out = tmp_path / "kopie.stl"
    mesh.write_stl(out, verts)
    assert mesh.read_stl(out) == verts


def test_ascii_stl(tmp_path):
    f = tmp_path / "a.stl"
    f.write_text("solid a\nfacet normal 0 0 1\n outer loop\n  vertex 0 0 0\n  vertex 10 0 0\n  vertex 0 5 0\n"
                 " endloop\nendfacet\nendsolid a\n")
    assert mesh.read_stl(f) == [0, 0, 0, 10, 0, 0, 0, 5, 0]


def test_quarter_turns_are_exact():
    v = [1.0, 2.0, 3.0]
    assert mesh.transform(v, mesh.matrix(rotate_x=90)) == [1.0, -3.0, 2.0]
    assert mesh.transform(v, mesh.matrix(rotate_y=90)) == [3.0, 2.0, -1.0]
    assert mesh.transform(v, mesh.matrix(rotate_z=90)) == [-2.0, 1.0, 3.0]
    assert mesh.transform(v, mesh.matrix(rotate_x=180)) == [1.0, -2.0, -3.0]
    assert mesh.transform(v, mesh.matrix(rotate_z=360, scale=2)) == [2.0, 4.0, 6.0]


def test_rotation_order_is_x_then_y_then_z():
    # eerst om X (z-as wordt -y), dan om Z (-y wordt +x)
    assert mesh.transform([0.0, 0.0, 1.0], mesh.matrix(rotate_x=90, rotate_z=90)) == [1.0, 0.0, 0.0]


def test_transformed_copy_changes_size_not_source(cube, tmp_path):
    before = cube.read_bytes()
    size = mesh.transformed_copy(cube, tmp_path / "t.stl", rotate_z=45, scale=0.5)
    assert size[2] == 10.0 and size[0] == pytest.approx(14.142, abs=0.001)
    assert cube.read_bytes() == before
    with pytest.raises(mesh.MeshError):
        mesh.transformed_copy(cube, tmp_path / "t.stl", scale=0)


def test_broken_file_is_reported(tmp_path):
    f = tmp_path / "leeg.stl"
    f.write_bytes(b"")
    with pytest.raises(mesh.MeshError):
        mesh.read_stl(f)
