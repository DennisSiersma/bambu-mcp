import struct

import pytest

from bambu_mcp import profiles


def _cube_stl(path, size=20.0):
    """Binaire STL van een kubus met de onderkant op z=0."""
    s = size
    v = [(0, 0, 0), (s, 0, 0), (s, s, 0), (0, s, 0), (0, 0, s), (s, 0, s), (s, s, s), (0, s, s)]
    faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
             (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    data = b"\0" * 80 + struct.pack("<I", len(faces))
    for a, b, c in faces:
        data += struct.pack("<3f", 0, 0, 0)
        for i in (a, b, c):
            data += struct.pack("<3f", *v[i])
        data += b"\0\0"
    path.write_bytes(data)
    return path


@pytest.fixture
def cube(tmp_path):
    return _cube_stl(tmp_path / "kubus.stl")


needs_app = pytest.mark.skipif(not profiles.binary_path().exists(), reason="Bambu Studio staat niet in /Applications")
