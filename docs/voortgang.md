# Voortgang bambu-mcp

MCP-connector die Bambu Studio via zijn opdrachtregel aanstuurt. De printer zelf blijft buiten
beeld: versturen gebeurt in de app.

## Nu

- Alles staat op `main`, openbaar op https://github.com/DennisSiersma/bambu-mcp. Er loopt geen
  ander werk. De server die in Claude Code en Claude Desktop is ingesteld draait uit deze map,
  waar `main` weer is uitgecheckt. De branch `toegangsfout-tb5` bestaat nog, lokaal en op GitHub.
- **F-Secure blokkeert niet meer** (stand 7 december 2026, 21:15): de Python van uv leest en
  schrijft weer op de TB5 SSD en `uv run` werkt. Dennis heeft die avond twee regels in F-Secure
  toegevoegd; zie 7 december hieronder, ook voor wat daar niet aan bewezen is.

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
  crashen.** De connector maakt zulke projecten niet. Een 3MF zonder Bambu-instellingen werd in
  de eerste versie geweigerd; sinds de uitbreidingen wordt die eerst naar STL omgezet.

### 5 december 2026 - uitbreidingen (pull request 1, samengevoegd als `30fcb31`)

https://github.com/DennisSiersma/bambu-mcp/pull/1, met akkoord van Dennis samengevoegd nadat beide
tests op GitHub groen waren (macOS: 29 geslaagd, het plaatje overgeslagen).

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

### 7 december 2026 - "Operation not permitted" op de TB5 SSD (pull request 2, samengevoegd als `826b1c2`)

https://github.com/DennisSiersma/bambu-mcp/pull/2, op 8 december 2026 met akkoord van Dennis
samengevoegd nadat beide tests op GitHub groen waren op de laatste commit (`9b66bf7`). De volledige
reeks op macOS was daar eerst door GitHub afgebroken omdat er geen runner beschikbaar kwam, en is
opnieuw gestart. Na het samenvoegen op deze Mac op `main`: `uv run --locked pytest -q`, 42
geslaagd, 1 overgeslagen (de rondgang zonder `BAMBU_MCP_TEST_DIR`).

Wat er gebeurde, vanuit een andere sessie: `prepare_project` met uitvoer in een nieuwe map op de
TB5 SSD meldde "Kon ... niet schrijven: [Errno 1] Operation not permitted", terwijl het project
(146033 bytes) er heel stond. Daarna kon `model_info` dat project niet openen, en `slice` behandelde
het als los model en vroeg om printer en filament.

**Oorzaak: F-Secure, niet de connector en niet het bestand.** Het systeemlogboek (`log show`,
proces `fscxfenced`) laat per geweigerde handeling zien: "Not showing the access prompt in simple
mode", "no valid user response (code 4), denying access", regel "<no rule; user agent blocked
access>". Het gaat om programma's zonder handtekening van een ontwikkelaar: de Python die uv
installeert en `uv` van Homebrew zijn alleen lokaal ("ad hoc") ondertekend. Programma's met een
geldige handtekening en team-ID laat F-Secure volgens hetzelfde logboek door "as per system
policy"; Bambu Studio heeft zo'n handtekening en `cat` en de Python van macOS zijn van Apple. Het
bestand zelf heeft gewone rechten en geen bijzondere kenmerken.

Nagebootst op 7 december rond 14:58 met de Python van uv in een eigen proefmap onder `work/`:

| Handeling op de TB5 SSD | Uitkomst |
| --- | --- |
| map aanmaken, map lezen, `stat`, tijdstempel zetten | mag |
| nieuw bestand aanmaken en vullen | mag |
| bestaand bestand openen (lezen of aanvullen) | geweigerd |
| hernoemen, wissen, lege map weghalen | geweigerd |
| kopiëren zoals `shutil.move` dat doet (`fcopyfile`) | alle bytes staan er, daarna toch een fout |

Dat verklaart alles wat er gebeurde:

- `shutil.move` van de tijdelijke map naar de schijf kopieert eerst; de gegevens kwamen aan, de
  laatste stap van het kopiëren werd geweigerd, dus een foutmelding met een heel bestand. De bron
  in de tijdelijke map bleef staan.
- Teruglezen opent een bestaand bestand en werd dus geweigerd. `threemf.is_bambu` slikte die fout
  in en zei "geen project"; daardoor viel `slice` terug op losse modellen.
- Een STL op dezelfde schijf "werkte" omdat de connector een STL nooit zelf opent: Bambu Studio
  leest hem. Hetzelfde geldt voor `render_plate` en `open_in_bambu_studio`.
- Een kopie in `/private/tmp` werkte omdat de blokkade daar niet geldt.

Tijdlijn uit het logboek: blokkades van deze programma's op de TB5 SSD op 7 december van 07:56 tot
08:10 en vanaf 14:44:02 (de schrijfactie hierboven). Op 5 en 6 december staat er geen enkele in het
logboek. Vanaf 14:50 weigert F-Secure ook `uv` zelf (lezen van `pyproject.toml` op de schijf), en om
15:02 het schrijven in zijn eigen cache in de thuismap. Zolang dat duurde startte de server niet in
een nieuwe sessie; `albelli-mcp`, dat op dezelfde manier vanaf deze schijf draait, ook niet.

Wat er in de connector is veranderd (de blokkade zelf blijft staan; de connector gaat er niet
omheen, bijvoorbeeld door het kopiëren aan een ander programma over te laten):

- **Nieuw `files.py`.** Uitvoer gaat via een tijdelijk bestand naast de bestemming en wordt in één
  stap op zijn plek gezet, zodat er onder de gevraagde naam nooit een half bestand staat. Mislukt
  het, dan ruimt de connector het tijdelijke bestand en de mappen die hij zelf aanmaakte weer op,
  en zegt hij erbij of het bestaande bestand ongemoeid is en wat hij niet mocht weghalen.
- **Vooraf kijken.** `prepare_project` en `slice` openen, vóór Bambu Studio gaat rekenen, een
  bestaand bestand bij de bestemming (alleen lezen). Wordt dat geweigerd, dan stoppen ze met een
  melding en is er niets aangemaakt. Een proef met een nieuw bestand kan niet: onder deze blokkade
  mag dat daarna niet meer weg.
- **De melding zegt waar het aan ligt.** Bij "Operation not permitted": dat het niet aan het bestand
  ligt, dat macOS of beveiligingssoftware het programma tegenhoudt, en welk programma dat is. Gewone
  rechtenfouten ("Permission denied") krijgen een eigen, kortere zin.
- **Een project dat niet gelezen mag worden is een fout**, geen "los model": `slice`, `model_info`,
  `prepare_project` en `render_plate` melden het. `open_in_bambu_studio` opent het bestand toch en
  zegt dat de connector het zelf niet kon lezen.
- `render_plate` schrijft zijn plaatje op dezelfde manier weg.

Getest op deze Mac op 7 december (niets geprint):

- 42 tests geslaagd, 1 overgeslagen, waaronder 12 nieuwe in `tests/test_files.py`. Die bootsen de
  blokkade na (bestaand bestand openen, hernoemen en wissen geven "Operation not permitted") en
  draaien zonder de schijf en zonder F-Secure. **Niet met `uv run pytest` gedraaid**, want `uv` was
  geblokkeerd: de tests zijn gedraaid met de Python van uv rechtstreeks, op een kopie van de repo
  en van de pakketten uit `.venv` in een tijdelijke map.
- De overgeslagen test is de rondgang op een echte plek (`BAMBU_MCP_TEST_DIR`): project in een
  nieuwe map, teruglezen, slicen. Op een map op de interne schijf: geslaagd.
- Dezelfde rondgang en losse aanroepen op de TB5 SSD, met de blokkade actief: `prepare_project`
  stopt vooraf met de nieuwe melding en maakt geen map en geen bestand aan; `slice` en `model_info`
  op het project van 7 december geven de nieuwe leesmelding in plaats van de vraag om printer en
  filament.

Later op 7 december: regels in F-Secure, en de rondgang op de schijf.

- **Twee regels in F-Secure, door Dennis toegevoegd.** Volgens de sessie die eraan werkte
  (fiat-sleutelhoes; in deze sessie is de app niet bekeken): in DeepGuard twee regels "Toestaan"
  voor lezen, schrijven en maken (niet uitvoeren), voor elk bovenliggend proces, voor paden die
  beginnen met `/Volumes/TB5 SSD/MacBuilds/`. Eén voor de Python van uv
  (`~/.local/share/uv/python/cpython-3.13.13-macos-aarch64-none/bin/python3.13`) en één voor `uv`
  (`/opt/homebrew/Cellar/uv/0.11.14/bin/uv`). De regels gelden op pad, zonder controle van de
  inhoud: **na een update van uv of van die Python gelden ze niet meer** (het pad bevat het
  versienummer). In het logboek staat om 21:13:03 "configuration for ruleset 0 committed
  successfully".
- **De blokkade was al voorbij vóór de regels er waren.** In het logboek staat de laatste
  weigering van deze twee programma's om 15:04; de andere sessie zag om 19:08 dat de Python van
  uv weer een bestaand .3mf op de schijf kon lezen. Dat het daarna werkt, bewijst de regels dus
  niet: dat blijkt pas als F-Secure weer een periode zou gaan blokkeren.
- **Rondgang op de TB5 SSD geslaagd** (21:15, deze sessie): `uv run --locked pytest -q` met
  `BAMBU_MCP_TEST_DIR` op een map onder `work/`: 43 geslaagd, niets overgeslagen. Daarin zit het
  project schrijven in een nieuwe map op de schijf, teruglezen met `model_info` en slicen. De
  proefmap is weer weggehaald.
- **Tests op GitHub voor pull request 2**: beide controles geslaagd, geen mislukt (stand 21:15).
- **Aanwijzing voor het komen en gaan, niet verder nagegaan:** tijdens de blokkade gaf het logboek
  voor beide programma's "cloud = (null)" (geen oordeel van de Security Cloud van F-Secure), om
  21:13 voor `uv` "known_clean". Mogelijk blokkeert F-Secure dus als dat oordeel ontbreekt.

Niet gedaan of niet nagegaan:

- Of de twee regels een nieuwe blokkade echt voorkomen (zie hierboven). Ze dekken alleen
  `/Volumes/TB5 SSD/MacBuilds/`; uitvoer naar een andere map op een externe schijf valt erbuiten.
- Waarom de blokkade komt en gaat (5 en 6 december niets, 7 december van 07:56 tot 08:10 en van
  14:44 tot 15:04) is niet vastgesteld, op de aanwijzing hierboven na.
- De server is met de nieuwe code niet via een MCP-client aangeroepen. De server die sinds
  5 december draait heeft de oude code nog in het geheugen; een nieuwe sessie start de nieuwe.
- Het project van die middag in `fiat-sleutelhoes/print/` is door deze sessie niet gewijzigd. In de
  gebeurtenissenlijst van F-Secure staan door de proeven extra meldingen over de Python van uv.

## Open

Niet getest of niet bewezen:

- **De toegangsfout van 7 december**: zie de lijst "Niet gedaan of niet nagegaan" daar. Blijft de
  blokkade terugkomen na een update van uv of Python, dan moeten de regels in F-Secure opnieuw.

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
