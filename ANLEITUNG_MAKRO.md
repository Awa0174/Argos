# Makro und Zentralbanken: Anleitung (Kategorie D, Punkte 31 bis 35)

Ziel: Konjunkturdaten und Zentralbank-Texte als Signale nutzen, besonders für Gold, und zwar **zeitlich sauber**. Jede Zahl zählt erst ab dem Tag, an dem sie wirklich veröffentlicht war, und zwar in der Fassung von damals, nicht in der heute revidierten.

## Was ist neu?

Alle Dateien sind neu. Bestehende Dateien wurden **nicht** verändert.

| Datei | Wofür |
|---|---|
| `makro_daten.py` | Grundlage und **32**: Datenstände von FRED/ALFRED laden, Veröffentlichungszeiten, Zukunfts-Test für Makrodaten |
| `makro_signale.py` | **34** Revisionen am Arbeitsmarkt, **33** Inflation nach Bestandteilen mit Energie-Nowcast, **31** Überraschungen und Surprise-Index |
| `zentralbank_sprache.py` | **35** Haltung (falkenhaft/taubenhaft) und Änderungen in Fed- und EZB-Texten |
| `makro_strategie.py` | Fügt alle Signale zusammen und baut eine Beispiel-Strategie für Gold im Format von `validierung.py` |
| `makro_starten.py` | Führt alles nacheinander aus, inklusive Validierung, und schreibt `makro_bericht.txt` |
| `makro_demo.py` | Künstliche Makrodaten zum Ausprobieren ohne Internet |
| `test_makro.py` | 31 automatische Tests |
| `konsens_beispiel.csv` | Vorlage für deine eigenen Konsenswerte (Punkt 31) |

Beim Ausführen entstehen außerdem `makro_cache/` (heruntergeladene FRED-Daten), `zentralbank_texte/` (Fed-Statements) und `makro_bericht.txt`.

## Schritt 1: Testen ohne Internet (PowerShell, im Ordner `trading_ki`)

```powershell
.\.venv\Scripts\Activate.ps1
python -m unittest test_makro.py -v        # erwartet: 31 Tests, am Ende "OK"
python -m unittest test_validierung.py     # muss weiter "OK" zeigen
python makro_starten.py --demo             # künstliche Daten, dauert ca. 30 Sekunden
```

Es werden keine neuen Pakete gebraucht. Alles läuft mit dem, was schon in `requirements.txt` steht.

## Schritt 2: FRED-API-Schlüssel anlegen (kostenlos)

1. Konto anlegen und Schlüssel holen: https://fred.stlouisfed.org/docs/api/api_key.html
2. In PowerShell **dauerhaft** speichern (danach ein **neues** PowerShell-Fenster öffnen):
   ```powershell
   setx FRED_API_KEY "dein_schluessel"
   ```
   Nur für das aktuelle Fenster geht auch: `$env:FRED_API_KEY = "dein_schluessel"`
3. Prüfen: `echo $env:FRED_API_KEY` zeigt den Schlüssel.

**Den Schlüssel nie in eine `.py`-Datei schreiben und niemandem schicken, auch mir nicht.** Der Code liest ihn nur aus der Umgebungsvariable.

## Schritt 3: Echte Daten

```powershell
python makro_starten.py --texte-laden     # beim ersten Mal: holt die Fed-Statements (dauert einige Minuten)
python makro_starten.py                   # danach: nutzt makro_cache/, geht schnell
python makro_starten.py --neu-laden       # neueste FRED-Daten holen
python makro_starten.py --termine         # schreibt termine_makro.csv mit CPI- und Arbeitsmarkt-Terminen
```

**Wie alt dürfen die Daten sein?** `python makro_starten.py` allein nimmt immer die Dateien aus `makro_cache/`, egal wie alt sie sind. Das ist gut zum Nachrechnen, aber nicht zum Handeln. Deshalb erneuern der Abendlauf (`paper_trading_mt5.py`) und der Gesamt-Lauf (`regeln_pruefen.py`) die FRED-Daten seit dem 20.11.2026 selbst, sobald sie älter als 20 Stunden sind. Klappt das fünf Tage lang nicht (kein Internet, FRED gestört), stimmt die Makro-Regel abends nicht mehr mit, bis wieder frische Daten da sind. Die Fed-Texte holst du weiter von Hand mit `--texte-laden`, am besten nach jeder Fed-Sitzung. Sind sie älter als 70 Tage, stimmt die Makro-Regel ebenfalls nicht mit. Die ganze Tabelle steht in `ANLEITUNG_REGELN.md` im Abschnitt „Zusatzdaten müssen frisch sein“.

Ehrlicher Hinweis: Das Laden von FRED und von federalreserve.gov konnte ich nicht live testen, weil beide aus meiner Cloud-Umgebung nicht erreichbar sind. Getestet ist das Verarbeiten der Antworten mit nachgebauten Daten. Wenn beim ersten echten Lauf eine Fehlermeldung kommt, schick mir den Text der Meldung.

## Was die einzelnen Punkte tun

**32 Release Timestamp Synchronizer.** FRED speichert die Januar-Inflation unter dem 1. Januar, veröffentlicht wird sie aber erst Mitte Februar. ALFRED speichert zu jedem Wert, ab wann er so bekannt war. `VintageReihe.stand_am(tag)` liefert genau den Datenstand dieses Tages. Dazu kommt die Uhrzeit: US-Daten erscheinen um 08:30 New York, also vor Börsenschluss (16:00), und zählen deshalb schon für die Entscheidung am selben Abend. Bei unbekannter Uhrzeit wird vorsichtig erst der nächste Handelstag genommen. Die Tabelle steht oben in `makro_daten.py` (`VEROEFFENTLICHUNG`). Der Bericht zeigt außerdem, wie stark die **naive** Rechnung (heutige Daten ab Monatsbeginn) von der ehrlichen abweicht. `pruefe_makro_lookahead()` baut jedes Merkmal einmal mit dem ganzen Archiv und einmal mit dem Archiv von damals. Weichen die beiden ab, bricht das Programm ab.

**34 Employment Revision Tracker.** Für jeden Monat werden die 1., 2. und 3. Meldung der neuen Stellen (PAYEMS) mit dem heutigen Wert verglichen. Daraus ergibt sich, wie verlässlich die erste Meldung ist. Das Signal `arbeitsmarkt_revision` ist die Korrektur der beiden Vormonate, die am Tag des Arbeitsmarktberichts mitgeliefert wird. Auch die war an diesem Tag schon bekannt, deshalb ist das Signal sauber.

**33 Inflation Component Nowcaster.** Die Inflation wird in Energie, Nahrung, Kernwaren und Kerndienstleistungen zerlegt. Für jeden Bestandteil gibt es die Rate des letzten Monats, die der letzten 3 Monate (aufs Jahr hochgerechnet) und die zum Vorjahr. Ist die 3-Monats-Rate höher als die Jahresrate, beschleunigt sich die Inflation gerade. Der **Energie-Nowcast** schätzt die Energie-Inflation aus den wöchentlichen Benzinpreisen, Wochen bevor das Statistikamt sie meldet. Der Zusammenhang wird an jedem Tag nur aus damals bekannten Monaten geschätzt. Die Anteile am Warenkorb (`CPI_GEWICHTE`) sind gerundete Näherungen.

**31 Economic Surprise Detector.** Überraschung = gemeldeter Wert minus Erwartung. Die Erwartung kommt aus dieser Reihenfolge:
1. dein Konsenswert aus `konsens.csv`, falls für diesen Tag eingetragen,
2. sonst das Modell: beim CPI die Benzin-Schätzung plus der Trend der übrigen Bestandteile,
3. sonst der Durchschnitt der letzten 3 Monate.

Die Überraschung wird durch die typische Größe **früherer** Überraschungen geteilt (z-Wert). Der Surprise-Index addiert alle Überraschungen, und jede verblasst mit einer Halbwertszeit von 30 Tagen. Es gibt zwei getrennte Indizes, einen für Wachstum und einen für Inflation, weil beide für Gold in verschiedene Richtungen wirken können.

**Eigene Konsenswerte eintragen:** `konsens_beispiel.csv` nach `konsens.csv` kopieren. Die zwei Beispielzeilen sind Platzhalter (Indikator `BEISPIEL_...`, sie werden nie benutzt). Ersetze sie durch echte Zeilen mit `PAYEMS` oder `CPIAUCSL`. `datum` ist der Tag der **Veröffentlichung**. Die Einheit ist dieselbe wie im Bericht: PAYEMS in Tausend neuen Stellen, CPI in % zum Vormonat. Konsenswerte findest du in Wirtschaftskalendern, zum Beispiel bei deinem Broker. Bei FRED gibt es sie nicht.

**35 Central Bank Language Analyzer.** Ein Wörterbuch mit falkenhaften Formulierungen (zum Beispiel „inflation remains elevated“ oder „raise the target range“) und taubenhaften (zum Beispiel „lower the target range“ oder „downside risks“). Der Wert `haltung` liegt zwischen -1 (sehr taubenhaft) und +1 (sehr falkenhaft). Wichtiger als der Wert selbst ist oft die **Änderung**: Der Bericht zeigt, welche Sätze im neuesten Statement neu sind und welche fehlen. Die Wörterbücher stehen oben in `zentralbank_sprache.py` und können von dir erweitert werden.

*Fed:* `--texte-laden` holt die Statements ab 2006 von federalreserve.gov.
*EZB:* Die Texte musst du selbst ablegen, weil die EZB-Adressen kein festes Muster haben. Dafür die Seite mit der geldpolitischen Erklärung öffnen, den Text kopieren und als `zentralbank_texte\EZB\2025-01-30.txt` speichern. Der Dateiname ist der **Tag der Veröffentlichung**. Bei Protokollen (Minutes) heißt das: Erscheinungstag, nicht Sitzungstag. Sonst schaut der Backtest drei Wochen in die Zukunft.

## Beispiel-Strategie und Validierung

`makro_strategie.py` macht aus den Signalen einen Gold-Score. Die Richtung jedes Signals ist eine **Hypothese** (siehe `GOLD_VORZEICHEN`): Eine taubenhafte Fed, schwache Konjunktur-Überraschungen und eine anziehende Inflation gelten als gut für Gold. Liegt der Score über 0, wird GLD gehalten, sonst Cash. Getestet werden 4 Varianten (alle Signale, nur Inflation, nur Wachstum, nur Fed). Die Strategie läuft durch dieselbe Validierung wie in Kategorie B: Replay-Check, Holdout, Walk-Forward, Kosten-Stresstest, Benchmarks, Deflated Sharpe und Zufalls-Timing.

In der Demo bestehen 5 von 7 Prüfungen. Das ist Absicht und lehrreich. Weil Gold in den künstlichen Daten im Schnitt steigt, sieht der Sharpe gut aus. Die zwei entscheidenden Prüfungen fallen aber durch: „Timing besser als Zufall“ und „besser als einfach halten“. Es gibt in den Demo-Daten keinen echten Zusammenhang, und genau das erkennen diese zwei Prüfungen. Ein Test (`test_kein_lookahead_und_echter_vorteil_wird_erkannt`) zeigt umgekehrt: Ist ein Zusammenhang wirklich da, findet die Strategie ihn.

Den Holdout prüfst du erst am Schluss und nur **einmal**. Seit dem 20.11.2026 gibt es dafür nur noch **eine Tür**, und zwar für alle Regeln dieselbe: `python regeln_pruefen.py --holdout "Regelname"`. Sie geht nur für Regeln auf, die alle fünf Prüfungen bestanden haben, und für jede Regel nur einmal (siehe `ANLEITUNG_REGELN.md`, Abschnitt „Die Schlussprüfung“). Der Schalter `--holdout` von `makro_starten.py` läuft deshalb nur noch zusammen mit `--demo` (Funktionstest mit künstlichen Daten).

## Rückgängig machen

Da keine bestehende Datei geändert wurde, löschst du zum Entfernen einfach die neuen Dateien:

```powershell
Remove-Item makro_daten.py, makro_signale.py, makro_strategie.py, makro_starten.py, makro_demo.py, zentralbank_sprache.py, test_makro.py, ANLEITUNG_MAKRO.md, konsens_beispiel.csv
Remove-Item -Recurse makro_cache, zentralbank_texte, termine_makro.csv, konsens.csv, makro_bericht.txt -ErrorAction SilentlyContinue
```

`termine_makro.csv` ist ebenfalls neu. Die Event-Sperre in `risiko.py` nutzt sie nur, wenn du sie ausdrücklich mitlädst:
`termine = lade_termine("termine.csv") + lade_termine("termine_makro.csv")`.
Das ist bewusst nicht eingeschaltet. CPI und Arbeitsmarktbericht kommen jeden Monat, und die Sperre würde dann viel öfter greifen.

## Ehrliche Grenzen

- **ALFRED beginnt nicht überall bei Null.** Für manche Reihen gibt es alte Datenstände erst ab einem bestimmten Jahr. Davor liefert der Code `NaN` statt zu raten. Das Signal startet dann eben später.
- **Tagesdaten sind zu langsam für Überraschungen.** Der Markt verarbeitet eine CPI-Überraschung in Minuten. Mit Tagesdaten kaufen wir frühestens am nächsten Morgen. Deshalb sind die Signale hier als **Grundstimmung über Wochen** gedacht, nicht für den schnellen Handel am Veröffentlichungstag.
- **Das Wörterbuch versteht keine Verneinung.** „No further tightening“ zählt trotzdem als falkenhaft. Achte deshalb vor allem auf die Änderungen zwischen zwei Texten.
- **Spätere Ausbaustufe für 35:** ein kleines, auf Finanztexte trainiertes Sprachmodell, das auch auf der CPU läuft (zum Beispiel ein FinBERT-ähnliches Modell, ca. 0,5 GB). Das lohnt sich erst, wenn das Wörterbuch auf echten Daten überhaupt einen Hinweis auf einen Vorteil zeigt.
- **Mehr Signale bedeuten mehr Versuche.** Jede neue Variante erhöht die Hürde beim Deflated Sharpe. Probiere also nicht wild herum, sondern formuliere vorher eine Hypothese.

## Selbst ausprobieren

- In `makro_strategie.py` bei `GOLD_VORZEICHEN` das Vorzeichen von `fed_haltung` umdrehen. Was passiert im Walk-Forward?
- In `makro_signale.surprise_index` die `halbwertszeit_tage` auf 10 oder 90 setzen.
- Eigene Formulierungen in `FALKE` oder `TAUBE` ergänzen und mit `python -c "import zentralbank_sprache as z; print(z.haltung('dein Satz'))"` prüfen.
