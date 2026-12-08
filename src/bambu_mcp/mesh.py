"""STL-bestanden draaien en schalen.

De opdrachtregel van Bambu Studio kent `--rotate` en `--scale` alleen voor alle objecten tegelijk.
Om per model te kunnen draaien of schalen, wordt hier een aangepaste kopie van de STL geschreven
en die gaat naar Bambu Studio. Het origineel blijft ongemoeid.
"""

from __future__ import annotations

import math
import struct
from pathlib import Path

from . import files

_TRI = struct.Struct("<12fH")


class MeshError(Exception):
    pass


def _is_binary(data: bytes) -> bool:
    if len(data) < 84:
        return False
    (n,) = struct.unpack_from("<I", data, 80)
    if len(data) == 84 + 50 * n:
        return True
    return not data[:5].lower() == b"solid"


def read_stl(path: Path) -> list[float]:
    """Geef alle hoekpunten als platte lijst: 9 getallen per driehoek."""
    try:
        data = Path(path).read_bytes()
    except OSError as e:
        raise MeshError(files.read_error(Path(path), e)) from None
    verts: list[float] = []
    if _is_binary(data):
        (n,) = struct.unpack_from("<I", data, 80)
        if len(data) < 84 + 50 * n:
            raise MeshError(f"{Path(path).name} is afgekapt of geen geldige STL.")
        for t in _TRI.iter_unpack(data[84 : 84 + 50 * n]):
            verts.extend(t[3:12])
    else:
        for line in data.decode("utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) == 4 and parts[0] == "vertex":
                try:
                    verts.extend(float(p) for p in parts[1:])
                except ValueError:
                    raise MeshError(f"{Path(path).name}: onleesbare regel in ASCII-STL.") from None
        if len(verts) % 9:
            raise MeshError(f"{Path(path).name}: onvolledige driehoek in ASCII-STL.")
    if not verts:
        raise MeshError(f"{Path(path).name} bevat geen driehoeken.")
    return verts


def write_stl(path: Path, verts: list[float]) -> None:
    """Schrijf een binaire STL. Normalen blijven nul; een slicer rekent ze zelf uit."""
    n = len(verts) // 9
    out = bytearray(b"bambu-mcp".ljust(80, b"\0"))
    out += struct.pack("<I", n)
    for i in range(0, len(verts), 9):
        out += _TRI.pack(0.0, 0.0, 0.0, *verts[i : i + 9], 0)
    Path(path).write_bytes(bytes(out))


def _cos_sin(deg: float) -> tuple[float, float]:
    """Exact voor veelvouden van 90 graden, zodat een kwartslag geen afrondingsruis geeft."""
    q = deg % 360
    exact = {0: (1.0, 0.0), 90: (0.0, 1.0), 180: (-1.0, 0.0), 270: (0.0, -1.0)}
    if q in exact:
        return exact[q]
    r = math.radians(deg)
    return math.cos(r), math.sin(r)


def matrix(rotate_x: float = 0, rotate_y: float = 0, rotate_z: float = 0, scale: float = 1) -> list[list[float]]:
    """Draaien om X, dan Y, dan Z (graden, rechtsom gezien langs de as naar de oorsprong), daarna schalen."""
    cx, sx = _cos_sin(rotate_x)
    cy, sy = _cos_sin(rotate_y)
    cz, sz = _cos_sin(rotate_z)
    rx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
    ry = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
    rz = [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]

    def mul(a, b):
        return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]

    m = mul(rz, mul(ry, rx))
    return [[v * scale for v in row] for row in m]


def transform(verts: list[float], m: list[list[float]]) -> list[float]:
    (a, b, c), (d, e, f), (g, h, i) = m
    out = [0.0] * len(verts)
    for k in range(0, len(verts), 3):
        x, y, z = verts[k], verts[k + 1], verts[k + 2]
        out[k] = a * x + b * y + c * z
        out[k + 1] = d * x + e * y + f * z
        out[k + 2] = g * x + h * y + i * z
    return out


def size(verts: list[float]) -> list[float]:
    return [round(max(verts[a::3]) - min(verts[a::3]), 3) for a in range(3)]


def transformed_copy(
    src: Path, dst: Path, rotate_x: float = 0, rotate_y: float = 0, rotate_z: float = 0, scale: float = 1
) -> list[float]:
    """Schrijf een gedraaide/geschaalde kopie van `src` naar `dst`; geeft de nieuwe afmetingen (mm)."""
    if scale <= 0:
        raise MeshError("scale moet groter dan 0 zijn (1 = ware grootte).")
    verts = transform(read_stl(src), matrix(rotate_x, rotate_y, rotate_z, scale))
    write_stl(dst, verts)
    return size(verts)
