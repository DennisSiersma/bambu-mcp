# Voortgang bambu-mcp

MCP-connector die Bambu Studio via zijn opdrachtregel aanstuurt. De printer zelf blijft buiten
beeld: versturen gebeurt in de app.

## Nu

- Eerste versie (0.1.0) staat op `main`, openbaar op https://github.com/DennisSiersma/bambu-mcp
  (eerste commit `a74933a`).
- Uitbreidingen (kopieën, draaien, schalen, 3MF zonder instellingen, meerdere filamenten, Engelse
  README, tests op GitHub) staan op de branch `uitbreidingen`, pull request
  https://github.com/DennisSiersma/bambu-mcp/pull/1. Nog niet samengevoegd met `main`; de server
  die in Claude Code en Claude Desktop is ingesteld draait uit deze map en gebruikt dus de branch
  die hier is uitgecheckt.

## Wacht op een besluit van Dennis

- Pull request 1 samenvoegen met `main`.

## Af

### 5 december 2026 - eerste versie (commit `a74933a`)

Zes tools: `list_presets`, `model_info`, `prepare_project`, `slice`, `render_plate`,
`open_in_bambu_studio`. Gebouwd tegen Bambu Studio 02.09.02.62.

Op 5 december 2026 met akkoord van Dennis toegevoegd aan Claude Code als `bambu-studio`
(gebruikersinstelling, `claude mcp add --scope user`); `claude mcp get bambu-studio` meldde
daarna "Connected". Dezelfde dag ook toegevoegd aan Claude Desktop (`claude_desktop_config.json`,
met een reservekopie ernaast); of Claude Desktop hem na een herstart laadt, is niet nagekeken.

Op 5 december 2026 koos Dennis de MIT-licentie; `LICENSE` staat in de repo.

Getest op deze Mac (niets geprint):

- De server start met `uv run --directory ... bambu-mcp` en beantwoordt een MCP-client over
  stdio (initialiseren, tools opvragen, tools aanroepen, foutmelding bij een ontbrekend bestand).
- `uv run pytest -q`: 14 tests geslaagd, waaronder een kubus van STL tot geslicet bestand en
  het platslaan van elk bruikbaar profiel (systeem en eigen) zonder ontbrekende ouder.
- `tests/e2e_fiat.py`, alle tools via de server, X1 Carbon 0.4 nozzle, 0.20mm Standard @BBL X1C,
  Generic PETG, Textured PEI Plate:

  | Wat | Printtijd | Filament | Lagen | Steun |
  | --- | --- | --- | --- | --- |
  | Fiat500-onder-ringoog | 26m 00s | 4,47 g (1,46 m) | 65 | nee |
  | Fiat500-onder-airtag | 35m 06s | 7,84 g (2,57 m) | 108 | nee |
  | beide op één plaat | 44m 26s | 11,98 g (3,92 m) | 108 | nee |
  | airtag met steun aan en 25% vulling | 43m 27s | 10,12 g (3,31 m) | 108 | ja |

  De slicer gaf bij geen van deze runs een waarschuwing.
- Plaatje van de plaat: `work/plaat-iso.png` en `work/plaat-top.png` (de map `work/` staat niet
  in git).
- `open_in_bambu_studio`: het project opende in een tweede Bambu Studio-venster met de
  projectnaam als titel; het venster dat al openstond bleef ongemoeid.
- Eigen profielen: een eigen filament met het standaardproces en een eigen filament met een
  eigen proces slicen zonder fout.
- Instellingen van Bambu Studio: tijdens de tests is in `user/` niets gewijzigd en
  `BambuStudio.conf` hield zijn oude tijdstempel.

Wat onderweg bleek, en hoe het is opgelost:

- **Onbewerkte profielen geven stil een fout antwoord.** Met de systeemprofielen rechtstreeks
  meldt de opdrachtregel succes, maar rekent met standaardwaarden (PETG werd PLA, 0 gram). De
  connector slaat `inherits` en `include` zelf plat. De volgorde (ouder, include, eigen
  waarden) is vergeleken met zes projecten die eerder in de app zijn bewaard; de verschillen
  die overbleven komen uit nieuwere profielgegevens, niet uit de volgorde.
- **`--orient` maakt een ongeldig project.** De opdrachtregel zet dan het hele procesprofiel op
  elk object, met ongeldige XML. De connector haalt die kopieën weg; daarna leest de
  opdrachtregel het project weer en slicet het.
- **Standaard bouwplaat weigert PETG.** De connector geeft de standaardplaat van het
  printermodel mee.
- **Booleaanse opties werken op de opdrachtregel anders dan getallen.** Losse instellingen gaan
  daarom via het platgeslagen profiel, en worden in het project als wijziging vastgelegd.
- **Een project zonder printerinstellingen opnieuw laden met profielen laat de opdrachtregel
  crashen.** De connector maakt zulke projecten niet. Een 3MF zonder Bambu-instellingen werd in
  de eerste versie geweigerd; sinds de uitbreidingen wordt die eerst naar STL omgezet.

### 5 december 2026 - uitbreidingen (branch `uitbreidingen`, pull request 1)

Op verzoek van Dennis gebouwd:

- **Kopieën, draaien en schalen per model.** Een model is een pad of een object met `copies`,
  `rotate_x`, `rotate_y`, `rotate_z`, `scale` en `filament`. Kopieën gaan via `--clone-objects`;
  draaien en schalen gebeurt op een tijdelijke kopie van de STL (`mesh.py`), omdat `--rotate` en
  `--scale` van de opdrachtregel voor alle objecten tegelijk gelden. Het origineel verandert niet.
- **3MF zonder Bambu-instellingen als invoer** (bijvoorbeeld uit Fusion). De connector laat
  Bambu Studio er eerst STL's van maken, één per lichaam, en zet die op de plaat.
- **Meerdere filamenten.** `filament` mag een lijst zijn, `filament_colors` geeft een kleur per
  plek, en een model kiest zijn plek met `filament`. Steun in een ander filament gaat via
  `settings` (getest met `support_interface_filament`).
- **Engelse README** (`README.md`); de Nederlandse staat in `README.nl.md`.
- **Tests op GitHub** (`.github/workflows/tests.yml`): bij elke push en pull request de tests
  zonder app op Linux, en de volledige reeks op een macOS-runner met Bambu Studio 02.09.02.62 uit
  de releases van Bambu Lab (sha256 gecontroleerd). Wekelijks dezelfde reeks met de nieuwste
  release.

Getest op deze Mac (niets geprint):

- `uv run pytest -q`: 30 tests geslaagd. Zonder de app: 20 geslaagd, 10 overgeslagen.
- `tests/e2e_fiat.py`, zelfde printer, proces, filament en plaat als hierboven:

  | Wat | Printtijd | Filament | Opmerking |
  | --- | --- | --- | --- |
  | Fiat500-boven | 16m 17s | 2,20 g | 48 lagen |
  | complete hoes ringoog (boven + onder) | 32m 28s | 6,34 g | |
  | complete hoes airtag (boven + onder) | 40m 51s | 9,71 g | |
  | 3x onder-ringoog + 1x boven | 52m 05s | 14,61 g | |
  | onder-ringoog op zijn kop (`rotate_x: 180`) | 26m 16s | | waarschuwing "floating cantilever" |
  | onder-ringoog op 150% | 45m 27s | 13,72 g | zelfde waarschuwing |
  | complete hoes ringoog in twee kleuren | 2u 14m | 35,20 g | 23,41 g + 11,79 g, 48 wissels |
  | airtag met steunlaag in filament 2 | 50m 56s | 13,48 g | afveegtoren verplaatst naar y=214 |
  | 3MF uit Fusion (2 lichamen) | 1u 03m | 30,52 g | |

- PETG en PLA door elkaar slicet zonder fout of waarschuwing. Of dat op de printer goed gaat
  (hechting, temperaturen) zegt dat niet.

Wat onderweg bleek:

- **`--repetitions` werkt niet** bij slicen van alle platen; `--clone-objects` wel (het getal is
  het totaal per invoerbestand).
- **Meer filamenten zonder kleur per filament** geeft "grouping result does not cover filament
  1". De connector geeft altijd kleuren mee.
- **Alleen steun in het tweede filament**: de afveegtoren blijft dan op y=238 staan en Bambu
  Studio keurt zijn eigen gcode af ("outside of the printable area"). De connector zet de toren
  naar binnen; `wipe_tower_x` en `wipe_tower_y` zijn ook zelf in te stellen.
- **Een 3MF-invoer met dezelfde naam als de standaarduitvoer** zou worden overschreven; de
  uitvoer heet dan `<naam>-project.3mf`.
- **Zonder grafische omgeving meldt `--export-png` succes maar schrijft het niets.** Zo bleek op
  de runner van GitHub. `render_plate` zegt dat nu met zoveel woorden.

## Open

Niet getest of niet bewezen:

- **Het plaatje op GitHub**: op de macOS-runner slaagden bij de eerste run 26 van de 27 tests,
  ook het slicen. Alleen `--export-png` schreef daar geen plaatje (geen grafische omgeving);
  die test wordt op GitHub overgeslagen en is dus alleen op deze Mac bewezen.
- **De wekelijkse run met de nieuwste Bambu Studio** heeft nog niet gedraaid.
- **Meerkleurendruk op de printer**: alleen gesliced. De plek van de afveegtoren en de
  spoelhoeveelheden zijn de standaardwaarden van Bambu Studio en zijn niet beoordeeld.
- **Draaien over andere hoeken dan 180 graden** is alleen met een kubus en een balk getest, niet
  met de hoes.
- **3MF uit Fusion**: getest met één bestand met twee lichamen. Kleuren of eenheden anders dan
  millimeter in zo'n bestand zijn niet getest.

- **Er is niets geprint.** Tijden en gewichten zijn schattingen van de slicer.
- **Versturen vanuit de app** met een bestand van deze connector is niet geprobeerd. In het
  geslicete bestand is `printer_model_id` leeg; of Bambu Studio daar bij versturen over valt
  is onbekend. Het project openen en in de app slicen omzeilt dat.
- **Wat de app na het openen laat zien** (gekozen printer, proces, filament, en of losse
  instellingen als wijziging op het profiel verschijnen) is niet bekeken; alleen dat het
  venster met het project opent.
- **Automatisch oriënteren**: het werkt technisch, maar bij de AirTag-helft bleef de hoogte
  gelijk. Of de gekozen stand beter is, is niet beoordeeld.
- **Meer platen**: als de objecten niet op één plaat passen, meldt `prepare_project` het
  aantal platen. Met echt overvolle platen is niet getest.
- **Tijdslimiet**: getest met een kunstmatig korte limiet (proces stopt, duidelijke melding).
  De situatie waarin de app op een dialoog wacht, is niet nagebootst.
- **Andere printers, nozzles en merken**: alleen de X1 Carbon 0.4 is gesliced. Profielen van
  andere merken dan Bambu Lab worden niet getoond.
- **Andere versies van Bambu Studio** dan 02.09.02.62.

Niet gebouwd (bewust buiten deze versie):

- Alles richting printer: versturen, status, camera.
- Een bestaand Bambu Studio-project opnieuw indelen (objecten toevoegen of verplaatsen).
- Draaien en schalen per lichaam binnen een 3MF; het geldt voor het hele bestand.
- Meerdere kleuren binnen één object (schilderen); een filament geldt per model.
- Foutmeldingen in het Engels; ze zijn Nederlands.
