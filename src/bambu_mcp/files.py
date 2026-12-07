"""Uitvoer neerzetten en uitleggen waarom een bestand niet te lezen of te schrijven is.

Aanleiding (7 december 2026): beveiligingssoftware liet de Python van deze connector op een externe
schijf wel een nieuw bestand aanmaken en vullen, maar weigerde daarna openen, hernoemen en wissen,
steeds met "[Errno 1] Operation not permitted". `shutil.move` meldde daardoor een fout terwijl het
bestand er heel stond, en het project was daarna niet terug te lezen.

Daarom hier:

- vooraf kijken of dit programma op de bestemming bestaande bestanden mag openen, zodat er bij een
  blokkade niets wordt aangemaakt;
- schrijven naar een tijdelijke naam naast de bestemming en dan in één stap op zijn plek zetten,
  zodat er onder de gevraagde naam nooit een half bestand staat;
- bij een fout opruimen wat is aangemaakt, en erbij zeggen wat niet weg mocht.
"""

from __future__ import annotations

import errno
import os
import shutil
import sys
from pathlib import Path
from typing import Callable

# Zoveel mappen omhoog wordt naar een bestaand bestand gezocht om de toegang mee te proberen.
_PROBE_LEVELS = 4
_PROBE_FILES = 3


class AccessError(Exception):
    """Lezen of schrijven mislukte; de melding kan zo aan de gebruiker getoond worden."""


def blocked(e: BaseException) -> bool:
    """EPERM: het systeem of beveiligingssoftware houdt het tegen (gewone bestandsrechten geven EACCES)."""
    return isinstance(e, OSError) and e.errno == errno.EPERM


def program() -> str:
    """Het programma dat de toegang nodig heeft: de Python waar de connector in draait."""
    try:
        return os.path.realpath(sys.executable)
    except OSError:
        return sys.executable


def explain(e: OSError) -> str:
    """Zin achter een foutmelding die zegt waar het aan ligt, voor zover dat uit de fout blijkt."""
    if blocked(e):
        return (
            "Dit komt niet door het bestand of de rechten erop: macOS of beveiligingssoftware (zoals F-Secure) "
            f"weigert dit programma de toegang tot deze plek. Het programma is {program()}. Sta het toe in de "
            "beveiligingssoftware of in Systeeminstellingen > Privacy en beveiliging, of gebruik een map op de "
            "interne schijf."
        )
    if isinstance(e, PermissionError):
        return "De rechten op het bestand of de map staan dit niet toe."
    return ""


def read_error(path: Path, e: OSError) -> str:
    return " ".join(filter(None, [f"Kon {path} niet lezen: {e.strerror or e}.", explain(e)]))


def _probe_files(dst: Path) -> list[Path]:
    """Bestaande bestanden bij de bestemming: de bestemming zelf, anders wat er in de buurt staat."""
    if dst.is_file():
        return [dst]
    found: list[Path] = []
    folder = dst.parent
    for _ in range(_PROBE_LEVELS):
        if folder.is_dir():
            try:
                with os.scandir(folder) as it:
                    for entry in it:
                        if entry.is_file(follow_symlinks=False):
                            found.append(Path(entry.path))
                            if len(found) >= _PROBE_FILES:
                                break
            except OSError:
                pass
            if found or os.path.ismount(folder):
                break
        if folder.parent == folder:
            break
        folder = folder.parent
    return found


def check_destination(dst: Path) -> None:
    """Stop vóór er iets is aangemaakt als dit programma op de bestemming niets mag openen.

    Er wordt alleen gelezen: een bestaand bestand bij de bestemming wordt geopend en weer gesloten.
    Een proef met een nieuw bestand kan niet, want bij de blokkade waar dit voor is mag dat bestand
    daarna niet meer weg. Staat er niets in de buurt, dan is er niets te proberen en blijkt het bij
    het schrijven.
    """
    probes = _probe_files(dst)
    if not probes:
        return
    denied: OSError | None = None
    for f in probes:
        try:
            os.close(os.open(f, os.O_RDONLY))
            return  # één bestand dat opengaat is genoeg
        except OSError as e:
            if not blocked(e):
                return  # iets anders dan een blokkade (rechten op dat ene bestand, weg sinds het zoeken)
            denied = e
    if denied is not None:
        raise AccessError(
            f"Kon {dst} niet schrijven: {denied.strerror} bij het openen van {probes[0]}. {explain(denied)} "
            "Er is niets aangemaakt of gewijzigd."
        )


def _install(dst: Path, write: Callable) -> bool:
    """Schrijf via een tijdelijk bestand naast `dst`. Geeft terug of er een bestaand bestand is vervangen."""
    dst = Path(dst)
    check_destination(dst)
    replaced = dst.exists()
    tmp = dst.with_name(f".{dst.name}.{os.getpid()}.tmp")
    made_dirs: list[Path] = []
    made_tmp = False
    try:
        missing = []
        folder = dst.parent
        while not folder.exists():
            missing.append(folder)
            folder = folder.parent
        for folder in reversed(missing):
            folder.mkdir()
            made_dirs.append(folder)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        made_tmp = True
        with os.fdopen(fd, "wb") as out:
            expected = write(out)
            out.flush()
            os.fsync(out.fileno())
            size = os.fstat(out.fileno()).st_size
        if expected is not None and size != expected:
            raise OSError(errno.EIO, f"onvolledig geschreven ({size} van {expected} bytes)")
        os.replace(tmp, dst)
        made_tmp = False
    except OSError as e:
        left: list[Path] = []
        if made_tmp:
            try:
                os.unlink(tmp)
            except OSError:
                if os.path.lexists(tmp):
                    left.append(tmp)
        for folder in reversed(made_dirs):  # binnenste eerst
            try:
                folder.rmdir()
            except OSError:
                if not left and folder.exists():
                    left.append(folder)
                break
        parts = [f"Kon {dst} niet schrijven: {e.strerror or e}.", explain(e)]
        parts.append("Het bestaande bestand is niet gewijzigd." if replaced else "Onder die naam is geen bestand aangemaakt.")
        if left:
            parts.append(
                "Achtergebleven, omdat de connector het niet mag weghalen: " + ", ".join(str(p) for p in left) + "."
            )
        raise AccessError(" ".join(filter(None, parts))) from None
    return replaced


def place(src: Path, dst: Path) -> bool:
    """Zet het bestand `src` (uit de tijdelijke werkmap) op `dst`. Geeft terug of `dst` al bestond."""
    src = Path(src)

    def write(out) -> int:
        with open(src, "rb") as f:
            shutil.copyfileobj(f, out, 1024 * 1024)
        return src.stat().st_size

    replaced = _install(dst, write)
    try:
        src.unlink()
    except OSError:
        pass  # staat in de tijdelijke werkmap en verdwijnt daarmee
    return replaced


def write_bytes(dst: Path, data: bytes) -> bool:
    """Schrijf `data` naar `dst`. Geeft terug of `dst` al bestond."""

    def write(out) -> int:
        out.write(data)
        return len(data)

    return _install(dst, write)
