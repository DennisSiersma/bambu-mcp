# bambu-mcp

MCP-connector voor [Bambu Studio](https://bambulab.com/en/download/studio) op de Mac. Hiermee kan
Claude (of een andere MCP-client) modellen op een plaat zetten, slicen en het resultaat bekijken,
en het daarna in de Bambu Studio-app openen. Daar loop je het zelf na en stuur je het naar de
printer.

De connector stuurt alleen de opdrachtregel van Bambu Studio aan. **Hij praat niet met de
printer**: geen IP-adres, geen toegangscode, geen LAN-modus, geen versturen, status of camera.
De instellingen van Bambu Studio worden alleen gelezen.

Gebouwd en getest met Bambu Studio 02.09.02.62 op macOS, voor een X1 Carbon met 0.4 nozzle.

## Installeren

Vereist: macOS, [uv](https://docs.astral.sh/uv/) en Bambu Studio in `/Applications`.

Claude Code (alle projecten), met het pad naar deze map:

```bash
claude mcp add --scope user bambu-studio -- uv run --directory /pad/naar/bambu-mcp bambu-mcp
```

Claude Desktop, in `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "bambu-studio": {
      "command": "/opt/homebrew/bin/uv",
      "args": ["run", "--directory", "/pad/naar/bambu-mcp", "bambu-mcp"]
    }
  }
}
```

Staat de app ergens anders, zet dan `BAMBU_STUDIO_APP=/pad/naar/BambuStudio.app`.

## Tools

| Tool | Doet |
| --- | --- |
| `list_presets` | printers, procesprofielen en filamenten (systeemprofielen van Bambu Lab plus je eigen profielen); met `printer` alleen wat bij die printer past |
| `model_info` | afmetingen, volume, driehoeken, aantal lichamen en waterdichtheid van een STL of 3MF; bij een Bambu-project ook printer, proces, filament en wat op welke plaat staat |
| `prepare_project` | één of meer STL's op een plaat (optioneel schikken en automatisch oriënteren) met printer, proces en filament, bewaard als project-3MF |
| `slice` | project of STL slicen naar `.gcode.3mf`; geeft printtijd, gram en meter filament, aantal lagen, of er steun is gemaakt, en de waarschuwingen |
| `render_plate` | PNG van de plaat (512 px), schuin of van boven, om plaatsing en oriëntatie te bekijken |
| `open_in_bambu_studio` | project of geslicet bestand openen in de app |

Gebruikelijke volgorde: `list_presets` → `model_info` → `prepare_project` → `slice` →
`render_plate` → `open_in_bambu_studio`.

Losse instellingen geef je mee met `settings`, met de sleutelnamen van Bambu Studio:

```json
{"enable_support": true, "sparse_infill_density": "25%", "wall_loops": 3}
```

Ze worden in het project vastgelegd als wijziging op het gekozen profiel.

## Hoe het werkt

- **Profielen platslaan.** Een profiel van Bambu Studio bevat alleen de afwijkingen van zijn
  ouder (`inherits`) en losse stukken (`include`). Geef je zo'n bestand rechtstreeks aan de
  opdrachtregel, dan meldt die succes maar rekent met standaardwaarden: bij de proef kwam
  "Generic PETG" eruit als PLA met 0 gram. De connector volgt daarom zelf de hele keten
  (ouder, dan include, dan het profiel zelf) en geeft één volledig json-bestand mee.
- **Tijdelijke map.** Elke aanroep draait met een eigen `--datadir` en `--outputdir` in een
  tijdelijke map en met een tijdslimiet. Zonder `--outputdir` laat Bambu Studio een
  `result.json` achter in de map waar je staat.
- **Reparatie na `--orient`.** Bambu Studio 02.09 schrijft bij automatisch oriënteren het hele
  procesprofiel op elk object, met ongeldige XML als gevolg; de opdrachtregel kan zijn eigen
  bestand dan niet meer lezen. De connector haalt die kopieën weg.
- **Bouwplaat.** Standaard de plaat van het printermodel (X1 Carbon: Textured PEI Plate). Met
  de standaard van de opdrachtregel (Cool Plate) wordt PETG geweigerd.

## Beperkingen

- Niets richting printer. Versturen, status en camera blijven in de app.
- Eén filament voor alle objecten; geen meerkleurendruk.
- `prepare_project` neemt alleen STL. Een 3MF zonder Bambu-instellingen (bijvoorbeeld uit
  Fusion) wordt niet omgezet.
- Het plaatje toont de modellen, niet het bed en niet de printbanen.
- Alleen de profielen van Bambu Lab (`BBL`) en je eigen profielen, niet die van andere merken.
- Printtijd en gewicht zijn schattingen van de slicer.
- Bij een update van Bambu Studio kunnen opties en bestandsopbouw veranderen; draai dan de
  tests opnieuw.

## Testen

```bash
uv run pytest -q
```

```bash
uv run python tests/e2e_fiat.py
```

Het tweede script roept alle tools aan via de MCP-server en slicet twee STL's uit het project
`fiat-sleutelhoes` (verwacht naast deze map, of zet `FIAT_STL_DIR`). Met `--open` opent het
daarna het project in Bambu Studio. Uitvoer komt in `work/`. Er wordt niets geprint.

Stand van zaken en wat niet is getest: [docs/voortgang.md](docs/voortgang.md).

## Licentie

[MIT](LICENSE). Bambu Studio zelf is van Bambu Lab en valt onder zijn eigen licentie (AGPL-3.0);
deze connector bevat er geen code van en roept alleen de geïnstalleerde app aan.
