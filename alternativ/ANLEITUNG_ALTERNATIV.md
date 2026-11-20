# Alternative Daten: Anleitung (Kategorie H, Ideen 71 bis 80)

Ziel: Daten, die nicht aus Kursen oder Konjunkturberichten kommen (Energielager, Fracht, Wetter, Suchinteresse, Schiffsverkehr), als Signale nutzen. Und zwar **zeitlich sauber**: Jeder Wert zählt im Backtest erst ab dem Tag, an dem man ihn wirklich hatte.

Kurz vorweg, ganz ehrlich: Alles hier ist bisher **nur mit künstlichen Daten getestet**. Die echten Quellen (EIA, Open-Meteo, PortWatch, FRED, Yahoo) waren aus der Cloud, in der der Code entstanden ist, nicht erreichbar. Die Abrufe sind gegen die dokumentierten Antwortformate gebaut und mit nachgebauten Antworten getestet. Ob die Server heute genau so antworten, zeigt erst dein erster echter Lauf (Schritt 3).

## Was ist neu?

Alles liegt im neuen Ordner `alternativ/`. Bestehende Dateien wurden nicht verändert (nur eine Zeile in `README.md`).

| Datei | Idee | Wofür |
|---|---|---|
| `basis.py` | alle | Verfügbarkeit („ab wann nutzbar"), Saison-Normalwerte nur aus Vorjahren, Abruf mit Schlüssel aus Umgebungsvariable, **77** Ereignisstudie |
| `energie.py` | **76** | Öl- und Erdgaslager der EIA, Überraschung gegen die Jahreszeit, Knappheit |
| `fracht.py` | **75** | Trockenfracht-ETF BDRY und Cass-Frachtindex (über FRED/ALFRED) |
| `wetter.py` | **78** | Heizgradtage für Erdgas, Hitze und Dürre im Maisgürtel (Open-Meteo) |
| `suchinteresse.py` | **79** | Google-Trends-Dateien einlesen, Vorjahresvergleich, Rausch-Test |
| `schifffahrt.py` | **73, 74** (und 58) | Durchfahrten an Meerengen (IMF PortWatch), Störungen erkennen |
| `starten.py` | alle | Lädt alles, prüft alles mit `validierung.py`, schreibt `alternativ/alternativ_bericht.txt` |
| `test_alternativ.py` | alle | 31 automatische Tests |
| `beispiel_ereignisse.csv` | **77** | Vorlage für eigene Ereignislisten |

Beim Ausführen entstehen `alternativ/cache/` (heruntergeladene Daten) und `alternativ/alternativ_bericht.txt`. Beides kommt nicht ins Repo.

## Die eine Idee hinter allem: die Verfügbarkeits-Tabelle

Der Öl-Lagerbestand „Woche bis Freitag, 8. März" erscheint erst am **Mittwoch, 13. März, um 10:30 Uhr** New Yorker Zeit. Wer im Backtest schon am 8. März damit handelt, schaut fünf Tage in die Zukunft, und der Backtest sieht besser aus, als es je live ginge.

Darum speichert der Code jede Reihe als Tabelle mit zwei Datumsangaben:

| nutzbar_ab (Index) | periode | rohoel | ... |
|---|---|---|---|
| 2024-03-13 | 2024-03-08 | 448 500 | ... |

- `periode` = wofür der Wert steht
- `nutzbar_ab` = erster Handelstag, an dessen Schlusskurs der Wert benutzt werden darf (vor 16:00 New York veröffentlicht: derselbe Tag, sonst der nächste)

Diese Tabelle kommt zusammen mit den Kursen in das `daten`-dict von `validierung.py`. Dann greifen zwei Prüfungen:

1. **`pruefe_lookahead`** (aus `validierung.py`) schneidet Kurse **und** Tabelle am Stichtag ab und findet so **Rechenfehler**, zum Beispiel einen Mittelwert über die ganze Historie.
2. **`pruefe_verzug`** (neu in `basis.py`) findet **Datierungsfehler**: ein Wert, der früher in der Tabelle steht, als er veröffentlicht sein kann. Das kann Prüfung 1 nicht sehen, weil der Fehler dann schon in den Daten steckt. Ein Test zeigt genau das.

Weitere Fallen, die der Code abfängt:
- Feiertage: Liegt ein US-Feiertag in der Berichtswoche, verschiebt die EIA ihren Bericht um einen Tag. Das wird nachgebildet.
- „Normal für diese Jahreszeit" (Saison-Norm, Klimanorm) wird **nur aus früheren Jahren** berechnet.
- Wetter: Die Quelle (ERA5) kommt mit etwa 5 Tagen Verzug. Im Backtest gilt jeder Wettertag deshalb auch erst 5 Tage später als bekannt.
- Verstummt eine Quelle (z. B. keine neuen Werte mehr), geht die Strategie nach einer Frist in Cash, statt mit uralten Werten weiterzuhandeln.

## Schritt 1: Testen ohne Internet (PowerShell, im Ordner `trading_ki`)

Neu ist, dass die Dateien in einem **Unterordner** liegen. Gestartet wird deshalb mit `-m` und einem **Punkt** statt Schrägstrich, immer aus dem Ordner `trading_ki` heraus:

```powershell
.\.venv\Scripts\Activate.ps1
python -m unittest alternativ.test_alternativ -v    # erwartet: 31 Tests, am Ende "OK"
python -m alternativ.starten --demo                 # künstliche Daten, dauert ca. 30 Sekunden
```

Neue Pakete werden nicht gebraucht.

Wenn du `python alternativ\starten.py` tippst, kommt ein Fehler wie `attempted relative import`. Dann einfach die Schreibweise mit `-m` nehmen.

## Schritt 2: Schlüssel (kostenlos)

| Quelle | Schlüssel | Woher |
|---|---|---|
| EIA (Energie, 76) | `EIA_API_KEY` | https://www.eia.gov/opendata/register.php (E-Mail eintragen, Schlüssel kommt per Mail) |
| FRED (Cass-Fracht, 75b) | `FRED_API_KEY` | denselben wie für die Makro-Bausteine |
| Open-Meteo, PortWatch, Yahoo | keiner | |

Dauerhaft speichern, danach ein **neues** PowerShell-Fenster öffnen:

```powershell
setx EIA_API_KEY "dein_schluessel"
```

Der Schlüssel steht nie im Code und erscheint auch nicht in Fehlermeldungen (er wird dort durch `***` ersetzt). Fehlt ein Schlüssel, wird nur dieser Teil übersprungen, der Rest läuft.

## Schritt 3: Echter Lauf

```powershell
python -m alternativ.starten --lage     # nur das heutige Lagebild, schnell
python -m alternativ.starten            # alles mit Validierung, einige Minuten
```

Das erste Mal dauert das Laden länger, danach kommt fast alles aus `alternativ/cache/`. Wetterdaten werden beim ersten Mal ab 1998 geholt und danach nur noch nachgeladen. Open-Meteo zählt lange Zeiträume als viele Abrufe (Gratis-Tageslimit). Bricht das erste Laden ab, sind die schon geladenen Orte gespeichert: am nächsten Tag einfach noch einmal starten.

**Bitte schick mir nach dem ersten echten Lauf den Anfang von `alternativ/alternativ_bericht.txt`** (bis zum Lagebild). Dann sehe ich, ob alle Quellen so antworten wie erwartet.

## Was jede Idee kann und was nicht

### 76 Energie (gebaut)

- **76a Öl-Lager-Überraschung (USO):** Sinken Rohöl, Benzin und Diesel zusammen stärker als in dieser Kalenderwoche üblich? Ehrlich: Das ist eine der meistbeobachteten Zahlen der Welt, der Kurs reagiert in Sekunden. Wir handeln erst am nächsten Morgen. Ein Vorteil müsste aus einer langsamen Nachwirkung kommen.
- **76b Öl-Knappheit (USO):** Lager unter dem 5-Jahres-Schnitt der Jahreszeit. Dahinter steckt ein bekannter Forschungsbefund: Niedrige Lager gehen mit „Backwardation" der Terminkurve einher, und davon profitieren Futures-ETFs wie USO.
- **76c Erdgas-Knappheit (UNG):** dasselbe für Erdgas. Achtung: UNG verliert durch das Rollen der Kontrakte über die Jahre stark an Wert.
- Lagebild: Ölnachfrage gegen Vorjahr, Raffinerie-Auslastung.
- Grenze: Die EIA-API liefert nur den **heutigen** Datenstand. Wochenzahlen werden selten revidiert, ein kleiner Rest „heutiges Wissen" bleibt.

### 75 Fracht (gebaut)

- **75a Trockenfracht-Trend (BDRY):** Frachtraten laufen in langen Wellen, wir testen Trendfolge auf dem ETF selbst. BDRY gibt es erst seit 2018, das reicht nur knapp für die Validierung.
- **75b Fracht-Rezession (SPY):** Cass-Sendungen (USA, LKW und Bahn) im Minus gegen Vorjahr, dann Aktien meiden. Mit den Datenständen von damals aus ALFRED. Achtung: 2019 und 2023 gab es Fracht-Rezessionen ohne Aktien-Bärenmarkt.
- Nicht kostenlos: der Baltic Dry Index selbst sowie die täglichen Containerraten (Drewry WCI, Freightos FBX). Die gibt es nur auf Webseiten, deren Bedingungen kein automatisches Auslesen für ein Handelssystem erlauben.

### 78 Wetter (gebaut)

- **78a Kälte-Anomalie (UNG):** Heizgradtage (wie viel kälter als 18,3 °C im Tagesmittel), gewichtet nach Einwohnern von 10 großen US-Ballungsräumen, gegen die 10-Jahres-Norm. Nur November bis März.
- **78b Hitze und Dürre im Maisgürtel (CORN):** Tage über 32 °C und Regen in Iowa, Illinois, Nebraska, Indiana und Minnesota, Juni bis August.
- Der wichtigste Haken: **Der Markt handelt Wetterprognosen, nicht vergangenes Wetter.** Ein Kälteeinbruch war meist Tage vorher angesagt und ist im Preis, bevor wir ihn mit 5 Tagen Verzug messen. Bessere Daten wären archivierte Prognosen. Die reichen kostenlos aber nur bis etwa 2021 zurück und sind damit zu kurz für einen Backtest. Das wäre der nächste Ausbauschritt.

### 79 Google-Suchinteresse (gebaut, du lieferst die Dateien)

1. https://trends.google.com öffnen, Begriff eingeben, Zeitraum wählen („2004 bis heute" gibt Monatswerte, „Letzte 5 Jahre" Wochenwerte).
2. Mit dem Download-Pfeil die CSV speichern.
3. In `alternativ/trends/` ablegen, Name **`TICKER_beschreibung.csv`**, z. B. `NKE_nike_schuhe.csv`. Der Teil vor dem ersten `_` ist der Yahoo-Ticker, der gehandelt wird.

Die Datei bleibt so alt, wie du sie heruntergeladen hast. Ist ihr letzter nutzbarer Wert älter als 14 Tage (Wochenwerte) oder 40 Tage (Monatswerte), gibt die Regel abends keine Stimme mehr ab, bis du die Datei neu herunterlädst. Der Abendlauf sagt das dann. Der Cass-Frachtindex (75b) wird dagegen vom Programm selbst erneuert, sobald er älter als 20 Stunden ist.

Wir rufen Google nicht automatisch ab (das inoffizielle Paket pytrends wird regelmäßig gesperrt und ist in den Bedingungen nicht vorgesehen). Google sagt selbst, dass die Werte normiert, aus Stichproben und teils verrauscht sind. Der Code rechnet deshalb nur mit Verhältnissen innerhalb einer Datei (dann kürzt sich die Normierung heraus) und hat einen Rausch-Test:

```powershell
python -m alternativ.starten --rauschen alternativ\trends\NKE_nike_schuhe.csv C:\pfad\zweiter_download.csv
```

Lade denselben Begriff an zwei verschiedenen Tagen herunter. Liegt die „Signal-Korrelation" unter etwa 0,8, ist das Rauschen zu groß für den Handel. Für die Validierung braucht es mehr als 5 Jahre: nimm Monatswerte („2004 bis heute").

### 77 Stromausfälle (als Ereignisstudie gebaut)

Eine laufende, kostenlose Quelle für Stromausfälle mit Vergangenheit gibt es nicht (poweroutage.us ist kostenpflichtig). Was es gibt: die Liste schwerer Störungen der US-Energiebehörde (DOE, Formular OE-417, jährliche Excel-Dateien). Daraus kannst du selbst eine Ereignisliste machen. Der Code prüft dann, ob eine Aktie **nach** Bekanntwerden anders lief, als der Gesamtmarkt erwarten ließ (Marktmodell, „kumulierte Überrendite").

1. `alternativ/beispiel_ereignisse.csv` als Vorlage nehmen (Spalten `datum`, `bekannt_ab`, `beschreibung`).
2. Als `alternativ/ereignisse/TICKER_name.csv` speichern, z. B. `ereignisse/NRG_stromausfaelle.csv`.
3. `python -m alternativ.starten` wertet jede Datei dort aus.

Unter 10 Ereignissen ist auch ein „auffälliges" Ergebnis kaum belastbar. Das steht dann auch im Bericht. Dasselbe Werkzeug passt für andere Ideen, z. B. Zölle (51) oder Sanktionen (52).

### 73 / 74 Schiffsverkehr (Monitor gebaut, keine Strategie)

- **73 Rohe AIS-Daten:** Historisch weltweit nur teuer (Spire, MarineTraffic, Kpler). Kostenlose Echtzeit-Ströme (z. B. aisstream.io) decken nur Küsten ab und haben **keine Vergangenheit**: Man müsste Monate selbst sammeln, bevor man irgendetwas testen kann. Darum nicht gebaut.
- **Stattdessen IMF PortWatch:** Der Internationale Währungsfonds wertet AIS selbst aus und veröffentlicht kostenlos tägliche Durchfahrten an den wichtigsten Meerengen seit 2019. Der Code zeigt im Lagebild für jede Meerenge den Rückgang gegen das Vorjahr und erkennt Störungen (mehr als 30 % weniger Schiffe).
- **Warum keine Strategie:** Seit 2019 gab es nur eine Handvoll großer Störungen (Rotes Meer ab Dezember 2023, Panama-Dürre 2023). Damit lässt sich nichts statistisch prüfen. Außerdem aktualisiert PortWatch wöchentlich (im Code: 9 Tage Verzug). Nachrichten sind hier schneller als Daten. Die erkannten Störungen laufen als Ereignisstudie für USO und BDRY.
- **74 Hafenstau / Liegezeiten:** PortWatch hat Hafen-Anläufe, aber keine Liegezeiten. Liegezeiten gibt es nur kostenpflichtig.

### 71, 72, 80 (nicht gebaut, mit Begründung)

- **71 Parkplätze per Satellit:** Kostenlose Satellitenbilder (Sentinel-2) haben 10 m pro Bildpunkt. Ein Auto ist etwa 4,5 m lang, also kleiner als ein Bildpunkt: Autos zählen geht damit nicht. Die Studien dazu nutzen gekaufte Bilder mit 30 bis 50 cm Auflösung (z. B. Orbital Insight, RS Metrics), die kosten viel Geld.
- **72 Fabrikbau per Satellit:** Große neue Hallen sind auf Sentinel-2 sichtbar, aber man bräuchte Standorte aller Werke, eine Bildauswertung und Monate wolkenfreier Aufnahmen. Der Aufwand ist hoch und der Nutzen für Tages- und Wochenhandel unklar. Eine machbare kostenlose Alternative für später: Stickstoffdioxid (Sentinel-5P) oder Nachtlicht (NASA VIIRS) als grober Aktivitätsindikator für ganze Regionen, über Google Earth Engine (kostenlos für nicht-kommerzielle Nutzung).
- **80 Preise und Lager von Händlern:** Selbst Webshops auszulesen verstößt oft gegen deren Bedingungen und hat keine Vergangenheit (erst sammeln, dann testen). Zusammengefasste Händlerlager gibt es kostenlos als Monatszahl bei FRED (z. B. `RETAILIRSA`). Das passt besser zu den Makro-Bausteinen.

## Wie lese ich das Ergebnis?

Wie bei den Gold-Signalen: Jede Strategie durchläuft Zukunfts-Test, Walk-Forward (4 Jahre lernen, 1 Jahr testen), doppelte Kosten, Vergleich mit „Ziel halten", Zufalls-Timing-Test und am Ende den Deflated-Sharpe-Test über **alle** Varianten. „Kandidat" heißt nur: lohnt Paper Trading. Die letzten 20 % der Zeit bleiben weggeschlossen. Seit dem 20.11.2026 gibt es dafür nur noch **eine Tür**, und zwar für alle Regeln dieselbe: `python regeln_pruefen.py --holdout "Regelname"`. Sie geht nur für Regeln auf, die alle fünf Prüfungen bestanden haben, und für jede Regel nur einmal (siehe `ANLEITUNG_REGELN.md`, Abschnitt „Die Schlussprüfung“). Der Schalter `--holdout` von `alternativ.starten` läuft deshalb nur noch zusammen mit `--demo` (Funktionstest mit künstlichen Daten).

Mit den künstlichen Daten aus `--demo` darf **kein** Signal ein echter Kandidat sein (sie enthalten keinen Zusammenhang). Ein Test baut absichtlich einen Zusammenhang ein und prüft, dass die Validierung ihn dann findet.

## Rückgängig machen

Alles steckt im Ordner `alternativ/`. Ordner löschen und die eine Zeile in `README.md` entfernen, dann ist der alte Stand wieder da. Mit Git: `git log --oneline` zeigt die Commits dieses Bausteins, `git revert <commit>` nimmt einen davon zurück.
