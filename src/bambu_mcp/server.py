"""MCP-server (stdio) voor Bambu Studio."""

from __future__ import annotations

from typing import Literal

from mcp.server.fastmcp import FastMCP, Image
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field

from . import core
from .core import BambuError

mcp = FastMCP(
    "bambu-studio",
    instructions=(
        "Prepare and slice 3D models with the Bambu Studio installed on this Mac, through its command line. "
        "This server does NOT talk to the printer: it cannot send jobs, read status or see the camera, and it never "
        "needs an IP address or access code. The user sends the job to the printer in the Bambu Studio app. "
        "Typical flow: list_presets(printer=...) to get exact preset names -> model_info to check size and bodies -> "
        "prepare_project (models on a plate, with copies, rotation, scale and one or more filaments, saved as a project .3mf) -> slice (gives time, grams, layers, support, "
        "warnings and a .gcode.3mf) -> render_plate to look at the plate -> open_in_bambu_studio so the user can "
        "review and print. Preset names must match exactly; ask list_presets when unsure. Lengths are in mm. "
        "Times and weights are the slicer's estimates. Nothing is printed and the user's Bambu Studio settings "
        "are only read, never changed."
    ),
)


class Model(BaseModel):
    """A model file with what to do to it before it goes on the plate."""

    path: str = Field(description="STL file, or a 3MF without Bambu settings (e.g. exported from Fusion)")
    copies: int = Field(1, ge=1, le=core.MAX_COPIES, description="How many of this model to put on the plate")
    rotate_x: float = Field(0, description="Degrees around X, applied first (180 turns the model upside down)")
    rotate_y: float = Field(0, description="Degrees around Y, applied second")
    rotate_z: float = Field(0, description="Degrees around Z (the vertical axis), applied last")
    scale: float = Field(1, gt=0, description="Scale factor, 1 = true size, 1.5 = 150%")
    filament: int = Field(1, ge=1, description="Filament slot (1 = first name in `filament`) this model is printed with")


def _guard(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except BambuError as e:
        raise ToolError(str(e)) from None


@mcp.tool()
def list_presets(
    printer: str | None = None,
    kind: Literal["printer", "process", "filament"] | None = None,
    search: str | None = None,
) -> dict:
    """Printer, process and filament presets known to Bambu Studio (Bambu Lab system presets plus the user's own).

    Without arguments: the printers. With `printer` (exact preset name, e.g. "Bambu Lab X1 Carbon 0.4 nozzle"):
    that printer's details plus the process and filament presets that are compatible with it. `kind` limits the
    answer to one list; `search` filters names (case-insensitive substring). `source` is "system" or "user"."""
    return _guard(core.list_presets, printer, kind, search)


@mcp.tool()
def model_info(path: str) -> dict:
    """Size (mm), volume (cm3), triangle count, number of bodies and watertightness of an STL or 3MF, per object.
    For a Bambu Studio 3MF it also reports the stored printer, process, filament and what is on each plate."""
    return _guard(core.model_info, path)


@mcp.tool()
def prepare_project(
    models: list[str | Model],
    printer: str,
    filament: str | list[str],
    process: str | None = None,
    output: str | None = None,
    arrange: bool = True,
    orient: bool = False,
    bed_type: str | None = None,
    settings: dict | None = None,
    filament_colors: list[str] | None = None,
) -> dict:
    """Put models on a plate with the chosen printer, process and filament(s) and save a Bambu Studio project
    (.3mf). Nothing is sliced yet.

    `models`: STL files, or 3MF files without Bambu settings (e.g. from Fusion; each body becomes an object). Give
    a plain path, or an object {"path", "copies", "rotate_x", "rotate_y", "rotate_z", "scale", "filament"} to make
    copies, turn or scale that model (the original file is not changed) or to pick its filament slot.
    `filament`: one preset name, or a list for multi-material; a model's `filament` number is the position in
    that list. `filament_colors` gives a hex colour per filament (defaults are filled in). With more than one
    filament on a single-nozzle printer every change costs purge time and material.
    `process` defaults to the printer's default process. `arrange` spreads the objects over the plate; `orient` lets
    Bambu Studio pick an orientation (off by default: the model's own orientation is kept). `bed_type` defaults to
    the printer's default plate (e.g. "Textured PEI Plate", "Cool Plate", "Engineering Plate", "High Temp Plate").
    `settings` overrides single values of the presets by their Bambu key, e.g.
    {"enable_support": true, "sparse_infill_density": "25%", "wall_loops": 3, "support_interface_filament": 2}.
    `output` defaults to a .3mf next to the first model."""
    return _guard(
        core.prepare_project, models, printer, filament, process, output, arrange, orient, bed_type, settings,
        filament_colors,
    )


@mcp.tool(name="slice")
def slice_(
    models: list[str | Model],
    printer: str | None = None,
    process: str | None = None,
    filament: str | list[str] | None = None,
    output: str | None = None,
    arrange: bool = True,
    orient: bool = False,
    bed_type: str | None = None,
    settings: dict | None = None,
    filament_colors: list[str] | None = None,
    timeout_s: float | None = None,
) -> dict:
    """Slice a project .3mf (from prepare_project or saved in Bambu Studio), or models directly, and write a
    .gcode.3mf. Returns per plate and in total: print time, filament in grams and metres, layer count, whether
    support material was generated, filament changes, and the slicer's warnings.

    For a project the stored presets are used; pass printer/process/filament or `settings` only to change them.
    For loose models (STL, or 3MF without Bambu settings) `printer` and `filament` are required and the same
    options as in prepare_project apply. Check `warnings` and `support_used` before telling the user the part is
    ready to print: support is only generated when the process enables it."""
    return _guard(
        core.slice_model, models, printer, process, filament, output, arrange, orient, bed_type, settings,
        filament_colors, timeout_s,
    )


@mcp.tool()
def render_plate(
    model: str,
    view: Literal["iso", "top", "top_front", "left", "right", "iso_1", "iso_2", "iso_3"] = "iso",
    plate: int = 1,
    output: str | None = None,
) -> list:
    """Picture (512 px PNG) of a plate of a project/sliced .3mf, or of a single STL, so you can check placement and
    orientation. It shows the models, not the bed and not the toolpaths. `view` "top" uses the top view stored in
    the 3MF. With `output` the PNG is also saved there."""
    data, info = _guard(core.render_plate, model, view, plate, output)
    text = f"Plate {info['plate']} of {info['source']}, view {info['view']} ({info.get('rendered_by', '')})."
    if info.get("saved"):
        text += f" Saved as {info['saved']}."
    return [text, Image(data=data, format="png")]


@mcp.tool()
def open_in_bambu_studio(path: str) -> dict:
    """Open a project .3mf, a sliced .gcode.3mf or an STL in the Bambu Studio app, where the user reviews it and
    sends it to the printer. This is the last step; printing itself is not available here."""
    return _guard(core.open_in_bambu_studio, path)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
