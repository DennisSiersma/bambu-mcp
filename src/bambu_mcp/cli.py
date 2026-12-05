"""De opdrachtregel van Bambu Studio draaien, altijd met tijdslimiet en in een tijdelijke map.

Zonder `--outputdir` schrijft Bambu Studio een `result.json` in de map waar je staat, en zonder
`--datadir` gebruikt het de instellingenmap van de gebruiker. Beide worden hier naar een
tijdelijke map gestuurd, zodat er buiten de gevraagde uitvoer niets verandert.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from .profiles import binary_path

DEFAULT_TIMEOUT = float(os.environ.get("BAMBU_MCP_TIMEOUT", "120"))
SLICE_TIMEOUT = float(os.environ.get("BAMBU_MCP_SLICE_TIMEOUT", "900"))

_LOG = re.compile(r"\[(warning|error|fatal)\]\s+\[[^\]]*\]\s*(.*)")
# Meldingen die bij elke run komen en niets over het model zeggen.
_NOISE = (
    "cli mode, Current BambuStudio Version",
    "no filament colors found",
    "can not find system preset file",
    "building nozzle list",
    "filament_diameter_map not passed",
    "tree support default to organic",
    "disable_wipe_tower_after_mapping",
    # Bij een eigen profiel zoekt de CLI het ouderprofiel in een map die de Mac-app niet heeft.
    # Het meegegeven profiel is al volledig, dus de melding zegt niets (gcode is identiek).
    "can not load parent",
    # Dezelfde melding komt ook uit het resultaat van de plaat; hier is het een herhaling.
    "found NON_CRITICAL slicing warnings",
)


class CliError(Exception):
    pass


@dataclass
class CliRun:
    returncode: int
    stdout: str
    stderr: str
    outdir: Path
    result: dict = field(default_factory=dict)
    log: list[str] = field(default_factory=list)  # waarschuwingen en fouten uit het logboek


@contextmanager
def workdir():
    tmp = Path(tempfile.mkdtemp(prefix="bambu-mcp-"))
    try:
        (tmp / "data").mkdir()
        (tmp / "out").mkdir()
        yield tmp
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _log_lines(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        m = _LOG.search(line)
        if not m:
            continue
        msg = m.group(2).strip()
        if not msg or any(n in msg for n in _NOISE):
            continue
        # "run" is de functienaam uit het logboek; laat alleen de melding staan.
        msg = re.sub(r"^\w+\]\s*", "", msg)
        entry = f"{m.group(1)}: {msg}"
        if entry not in out:
            out.append(entry)
    return out


def run(args: list[str], work: Path, timeout: float | None = None, check: bool = True) -> CliRun:
    """Draai BambuStudio met `args`; uitvoer komt in work/out."""
    binary = binary_path()
    if not binary.exists():
        raise CliError(f"Bambu Studio niet gevonden op {binary}. Zet BAMBU_STUDIO_APP als de app ergens anders staat.")
    limit = timeout or DEFAULT_TIMEOUT
    out = work / "out"
    cmd = [str(binary), "--debug", "2", "--datadir", str(work / "data"), "--outputdir", str(out), *args]
    try:
        r = subprocess.run(
            cmd, capture_output=True, text=True, errors="replace", timeout=limit, cwd=str(work), stdin=subprocess.DEVNULL
        )
    except subprocess.TimeoutExpired:
        raise CliError(
            f"Bambu Studio gaf binnen {limit:.0f} s geen antwoord en is gestopt. Bij een groot model: geef een hogere "
            "timeout_s. Anders wacht de app mogelijk op een dialoog; open Bambu Studio één keer met de hand en probeer opnieuw."
        ) from None
    result: dict = {}
    rj = out / "result.json"
    if rj.exists():
        try:
            result = json.loads(rj.read_text(encoding="utf-8", errors="replace"))
        except ValueError:
            pass
    run_ = CliRun(r.returncode, r.stdout, r.stderr, out, result, _log_lines(r.stdout))
    if check and r.returncode != 0:
        raise CliError(describe_failure(run_))
    return run_


def describe_failure(r: CliRun) -> str:
    if r.returncode < 0:
        head = f"Bambu Studio is gecrasht (signaal {-r.returncode})."
    else:
        head = f"Bambu Studio meldt een fout (code {r.returncode})."
    parts = [head]
    err = (r.result.get("error_string") or "").strip()
    if err and err != "Success.":
        parts.append(err)
    stderr = " ".join(s.strip() for s in r.stderr.splitlines() if s.strip())
    if stderr and stderr not in " ".join(parts):
        parts.append(stderr[-600:])
    errors = [l for l in r.log if l.startswith(("error", "fatal"))]
    for l in errors[-4:]:
        if l.split(": ", 1)[-1] not in " ".join(parts):
            parts.append(l)
    return " ".join(parts)
