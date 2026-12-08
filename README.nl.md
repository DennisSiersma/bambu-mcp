# bambu-mcp

*English: [README.md](README.md)*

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

```bash
git clone https://github.com/DennisSiersma/bambu-mcp.git
```

Claude Code (alle projecten), met het pad naar de kloon:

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
| `prepare_project` | modellen op een plaat met printer, proces en filament(en), bewaard als project-3MF; kopieën, draaien en schalen per model |
| `slice` | project of losse modellen slicen naar `.gcode.3mf`; geeft printtijd, gram en meter filament, aantal lagen, of er steun is gemaakt, filamentwissels en de waarschuwingen |
| `render_plate` | PNG van de plaat (512 px), schuin of van boven, om plaatsing en oriëntatie te bekijken |
| `open_in_bambu_studio` | project of geslicet bestand openen in de app |

Gebruikelijke volgorde: `list_presets` → `model_info` → `prepare_project` → `slice` →
`render_plate` → `open_in_bambu_studio`.

### Modellen

Een model is een pad naar een STL, of naar een 3MF zonder Bambu-instellingen (een CAD-export,
bijvoorbeeld uit Fusion; elk lichaam wordt een eigen object). Wil je meer met een model, geef dan
een object in plaats van een pad:

```json
{"path": "/pad/deel.stl", "copies": 3, "rotate_x": 180, "scale": 1.5, "filament": 2}
```

- `copies`: hoeveel van dit model op de plaat komen.
- `rotate_x`, `rotate_y`, `rotate_z`: graden, in die volgorde toegepast. `rotate_x: 180` legt het
  model op zijn kop.
- `scale`: factor, 1 is ware grootte.
- `filament`: de filamentplek waarmee dit model wordt geprint.

Het oorspronkelijke bestand verandert nooit; draaien en schalen gebeurt op een tijdelijke kopie.

### Filamenten

`filament` is één profielnaam of een lijst. Bij een lijst is het `filament`-nummer van een model
de plaats in die lijst, en geeft `filament_colors` een hexkleur per plek. Op een printer met één
nozzle kost elke filamentwissel spoeltijd en materiaal: in de proef duurde een tweekleurige
sleutelhoes 2 u 14 min en 35 g, tegen 32 min en 6 g in één kleur.

### Instellingen

Losse waarden van de profielen overschrijf je met `settings`, met de sleutelnamen van Bambu Studio:

```json
{"enable_support": true, "sparse_infill_density": "25%", "wall_loops": 3, "support_interface_filament": 2}
```

Ze worden in het project vastgelegd als wijziging op het gekozen profiel. Waarden die bij het
project horen en niet bij een profiel, zoals `wipe_tower_x` en `wipe_tower_y`, werken net zo.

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
- **Filamentkleuren.** Bij meer dan één filament weigert Bambu Studio te slicen als niet elke
  plek een kleur heeft; de connector geeft er daarom altijd een mee.
- **Afveegtoren.** Gebruikt alleen de steun een tweede filament, dan laat Bambu Studio de
  afveegtoren tegen de rand van de plaat staan en keurt het daarna zijn eigen gcode af. De
  connector zet hem naar binnen.

## Beperkingen

- Niets richting printer. Versturen, status en camera blijven in de app.
- Een bestaand Bambu Studio-project kun je niet opnieuw indelen; `slice` kan het wel opnieuw
  slicen met andere profielen of instellingen.
- Draaien en schalen geldt per model, niet per lichaam binnen een 3MF.
- Het plaatje toont de modellen, niet het bed en niet de printbanen. Het heeft een grafische
  omgeving nodig: op een machine zonder (een server, een runner) meldt `render_plate` dat er geen
  plaatje is gemaakt.
- Alleen de profielen van Bambu Lab (`BBL`) en je eigen profielen, niet die van andere merken.
- Printtijd en gewicht zijn schattingen van de slicer.
- De server leest en schrijft modelbestanden zelf, met de Python waarin hij draait. Weigert macOS
  of beveiligingssoftware dat programma de toegang tot een map ("Operation not permitted"), dan
  zeggen de tools dat en schrijven ze niets; ze gaan er niet omheen. Sta het programma uit de
  melding toe, of gebruik een map waar het wel mag komen. Gezien met F-Secure op een externe
  schijf, zie [docs/voortgang.md](docs/voortgang.md).
- Bij een update van Bambu Studio kunnen opties en bestandsopbouw veranderen; draai dan de
  tests opnieuw.

## Testen

```bash
uv run pytest -q
```

Tests die Bambu Studio nodig hebben worden overgeslagen als de app er niet staat. Op GitHub
([tests.yml](.github/workflows/tests.yml)) draaien bij elke push en pull request de tests zonder
app op Linux, en de volledige reeks op een macOS-runner met Bambu Studio 02.09.02.62, opgehaald
uit de releases van Bambu Lab. Een wekelijkse run doet hetzelfde met de nieuwste release; breekt
een update van Bambu Studio iets, dan zie je het daar. Eén test wordt op GitHub overgeslagen: het
plaatje van de plaat. Een runner heeft geen grafische omgeving en Bambu Studio schrijft dan geen
afbeelding.

Om na te gaan of de server op een bepaalde plek kan schrijven en teruglezen (een externe schijf,
een netwerkmap), zet je `BAMBU_MCP_TEST_DIR` op een map daar. Eén extra test maakt dan een project
in een nieuwe submap, leest het terug, slicet het en haalt de submap weer weg:

```bash
BAMBU_MCP_TEST_DIR="/Volumes/Een schijf/een map" uv run pytest -q -k round_trip
```

```bash
uv run python tests/e2e_fiat.py
```

Het tweede script roept alle tools aan via de MCP-server en slicet drie STL's uit het project
`fiat-sleutelhoes` (verwacht naast deze map, of zet `FIAT_STL_DIR`). Met `--open` opent het
daarna het project in Bambu Studio. Uitvoer komt in `work/`. Er wordt niets geprint.

Stand van zaken en wat niet is getest: [docs/voortgang.md](docs/voortgang.md).

## Licentie

[MIT](LICENSE). Bambu Studio zelf is van Bambu Lab en valt onder zijn eigen licentie (AGPL-3.0);
deze connector bevat er geen code van en roept alleen de geïnstalleerde app aan.
