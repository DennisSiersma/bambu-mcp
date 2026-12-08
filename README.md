# bambu-mcp

[![tests](https://github.com/DennisSiersma/bambu-mcp/actions/workflows/tests.yml/badge.svg)](https://github.com/DennisSiersma/bambu-mcp/actions/workflows/tests.yml)

*Nederlands: [README.nl.md](README.nl.md)*

An MCP server for [Bambu Studio](https://bambulab.com/en/download/studio) on macOS. It lets Claude
(or any other MCP client) put models on a plate, slice them and look at the result, and then open
it in the Bambu Studio app. You review it there and send it to the printer yourself.

The server only drives Bambu Studio's command line. **It does not talk to the printer**: no IP
address, no access code, no LAN mode, no sending, status or camera. Your Bambu Studio settings are
read, never changed.

Built and tested with Bambu Studio 02.09.02.62 on macOS, for an X1 Carbon with a 0.4 nozzle.

## Install

Requires macOS, [uv](https://docs.astral.sh/uv/) and Bambu Studio in `/Applications`.

```bash
git clone https://github.com/DennisSiersma/bambu-mcp.git
```

Claude Code (all projects), with the path to the clone:

```bash
claude mcp add --scope user bambu-studio -- uv run --directory /path/to/bambu-mcp bambu-mcp
```

Claude Desktop, in `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "bambu-studio": {
      "command": "/opt/homebrew/bin/uv",
      "args": ["run", "--directory", "/path/to/bambu-mcp", "bambu-mcp"]
    }
  }
}
```

If the app lives somewhere else, set `BAMBU_STUDIO_APP=/path/to/BambuStudio.app`.

## Tools

| Tool | What it does |
| --- | --- |
| `list_presets` | printers, process presets and filaments (Bambu Lab system presets plus your own); with `printer` only what fits that printer |
| `model_info` | size, volume, triangles, number of bodies and watertightness of an STL or 3MF; for a Bambu project also printer, process, filament and what is on each plate |
| `prepare_project` | models on a plate with printer, process and filament(s), saved as a project 3MF; copies, rotation and scale per model |
| `slice` | slice a project or loose models to `.gcode.3mf`; returns print time, grams and metres of filament, layer count, whether support was generated, filament changes and the slicer's warnings |
| `render_plate` | PNG of the plate (512 px), isometric or top view, to check placement and orientation |
| `open_in_bambu_studio` | open the project or the sliced file in the app |

Usual order: `list_presets` → `model_info` → `prepare_project` → `slice` → `render_plate` →
`open_in_bambu_studio`.

### Models

A model is a path to an STL, or to a 3MF without Bambu settings (a CAD export, for instance from
Fusion; every body becomes its own object). To do more with a model, pass an object instead of a
path:

```json
{"path": "/path/part.stl", "copies": 3, "rotate_x": 180, "scale": 1.5, "filament": 2}
```

- `copies`: how many of this model go on the plate.
- `rotate_x`, `rotate_y`, `rotate_z`: degrees, applied in that order. `rotate_x: 180` turns the
  model upside down.
- `scale`: factor, 1 is true size.
- `filament`: the filament slot this model prints with.

The original file is never changed; rotation and scaling are done on a temporary copy.

### Filaments

`filament` is one preset name or a list. With a list, a model's `filament` number is the position
in that list, and `filament_colors` sets a hex colour per slot. On a single-nozzle printer every
filament change costs purge time and material: in the test, a two-colour key cover took 2 h 14 min
and 35 g against 32 min and 6 g in one colour.

### Settings

Single values of the presets are overridden with `settings`, using Bambu Studio's own key names:

```json
{"enable_support": true, "sparse_infill_density": "25%", "wall_loops": 3, "support_interface_filament": 2}
```

They are recorded in the project as changes on top of the chosen preset. Values that belong to the
project rather than a preset, such as `wipe_tower_x` and `wipe_tower_y`, work the same way.

## How it works

- **Flattening presets.** A Bambu Studio preset only holds what differs from its parent
  (`inherits`) plus shared fragments (`include`). Hand such a file straight to the command line and
  it reports success but calculates with defaults: in the test, "Generic PETG" came out as PLA with
  0 grams. The server follows the whole chain itself (parent, then include, then the preset's own
  values) and passes one complete JSON file.
- **Temporary directory.** Every call runs with its own `--datadir` and `--outputdir` in a
  temporary directory and with a time limit. Without `--outputdir` Bambu Studio leaves a
  `result.json` in the current directory.
- **Repair after `--orient`.** With auto-orient, Bambu Studio 02.09 writes the whole process preset
  onto every object, which produces invalid XML that its own command line cannot read back. The
  server removes those copies.
- **Build plate.** Defaults to the printer model's default plate (X1 Carbon: Textured PEI Plate).
  With the command line's own default (Cool Plate), PETG is refused.
- **Filament colours.** With more than one filament Bambu Studio refuses to slice unless every
  slot has a colour, so the server always passes one.
- **Prime tower.** When only the support uses a second filament, Bambu Studio leaves the prime
  tower against the plate edge and then rejects its own G-code. The server moves it inward.

## Limitations

- Nothing towards the printer. Sending, status and camera stay in the app.
- An existing Bambu Studio project cannot be re-plated; `slice` can re-slice it with other presets
  or settings.
- Rotation and scale apply per model, not per body inside a 3MF.
- The picture shows the models, not the bed and not the toolpaths. It needs a graphical session:
  on a machine without one (a server, a CI runner) `render_plate` reports that no picture was made.
- Only Bambu Lab (`BBL`) presets and your own presets are listed, not other vendors'.
- Print time and weight are the slicer's estimates.
- Error messages are in Dutch.
- The server reads and writes model files itself, with the Python it runs in. If macOS or security
  software denies that program access to a folder ("Operation not permitted"), the tools say so and
  write nothing; they do not work around it. Allow the program named in the message, or use a
  folder it may use. Seen with F-Secure on an external disk, see
  [docs/voortgang.md](docs/voortgang.md).
- A Bambu Studio update can change options and file layout; run the tests again after one.

## Tests

```bash
uv run pytest -q
```

Tests that need Bambu Studio are skipped when the app is not installed. On GitHub
([tests.yml](.github/workflows/tests.yml)) every push and pull request runs the tests that need no
app on Linux, and the full suite on a macOS runner with Bambu Studio 02.09.02.62 downloaded from
Bambu Lab's releases. A weekly run does the same with the newest release, so a Bambu Studio update
that breaks something shows up there. The one test that is skipped on GitHub is the plate picture:
a hosted runner has no graphics, and Bambu Studio then writes no image.

To check that the server can write and read back in a particular place (an external disk, a
network share), point `BAMBU_MCP_TEST_DIR` at a folder there; one extra test then makes a project
in a new subfolder, reads it back, slices it and removes the subfolder again:

```bash
BAMBU_MCP_TEST_DIR="/Volumes/Some Disk/some folder" uv run pytest -q -k round_trip
```

```bash
uv run python tests/e2e_fiat.py
```

The second script calls every tool through the MCP server and slices three STL files from a
separate project (expected next to this directory, or set `FIAT_STL_DIR`). With `--open` it then
opens the project in Bambu Studio. Output goes to `work/`. Nothing is printed.

Status and what has not been tested: [docs/voortgang.md](docs/voortgang.md) (in Dutch).

## License

[MIT](LICENSE). Bambu Studio itself belongs to Bambu Lab and has its own licence (AGPL-3.0); this
server contains none of its code and only calls the installed app.
