# Voortgang bambu-mcp

MCP-connector die Bambu Studio via zijn opdrachtregel aanstuurt. De printer zelf blijft buiten
beeld: versturen gebeurt in de app.

## Nu

- Eerste versie (0.1.0) staat op `main`, openbaar op https://github.com/DennisSiersma/bambu-mcp
  (eerste commit `a74933a`). Er loopt geen ander werk.

## Wacht op een besluit van Dennis

- Niets.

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
  crashen.** De connector maakt zulke projecten niet en weigert een 3MF zonder
  Bambu-instellingen.

## Open

Niet getest of niet bewezen:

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
- Meerkleurendruk en meerdere filamenten.
- Geometrie-3MF (zonder Bambu-instellingen) als invoer voor `prepare_project`.
- Aantal kopieën, schalen en draaien via de tools.
