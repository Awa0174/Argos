# Argos

Lernprojekt fuer eine Trading-KI: vom ersten Backtest ueber Risiko-Schicht und
Validierung bis zum Paper Trading auf einem MetaTrader-5-Demokonto.

## Hinweis

Argos ist ein privates Lernprojekt. Es ist keine Anlageberatung und keine Empfehlung, irgendetwas zu kaufen oder zu verkaufen. Mit diesem Code wurde nie echtes Geld gehandelt, nur ein Demokonto. Wer ihn verwendet, tut das auf eigene Verantwortung. Kurse und andere Daten liegen nicht im Repo; jede Quelle hat eigene Nutzungsbedingungen (`DATENQUELLEN.md`).

Der Code steht unter der MIT-Lizenz (`LICENSE`).

## Stand: was herauskam

Stand 09.12.2026. Das Ziel war, mit frei verfügbaren Daten einen messbaren Vorteil nach Kosten gegenüber einer einfachen Benchmark zu finden. **Das ist nicht gelungen.** Keine der geprüften Ideen hat einen belegten Vorteil gezeigt. Das Repo ist deshalb vor allem zweierlei: ein Werkzeugkasten, um Handelsideen ehrlich zu prüfen, und ein Protokoll von Ideen, die der Prüfung nicht standgehalten haben.

So wurde geprüft: Jede Idee steht mit Regel, Hauptzahl, Bedingungen und Erwartung in `HYPOTHESEN.md`, bevor sie echte Kurse sieht. Es zählt der erste vollständige Lauf. Nachbessern nach dem Ergebnis gibt es nicht. Ein letzter Zeitraum (Holdout) bleibt verschlossen und wird nur geöffnet, wenn die Idee vorher bestanden hat. Gerechnet wird nach Kosten.

| Studie | Vergleich | Sharpe-Unterschied nach Kosten | Urteil |
|---|---|---|---|
| Öl-Angebotsschocks (Ereignisstudie, XLE) | kein Ereignis | -1,26 % je Ereignis, p 0,34 | widerlegt |
| Trend-Korb, zehn Märkte | gehaltener Korb | +0,13, p 0,22 | widerlegt (nicht belegt) |
| Branchen: Momentum plus Trendfilter, ab 1926 | Halten | +0,17, p 0,021 (Schwelle 0,01) | widerlegt |
| Dieselbe Regel auf Ländern | Halten | +0,09, p 0,29 | offen |
| Trendfilter allein, Branchen ab 2006 | Halten | +0,12, p 0,25 | offen |
| Gehäufte Insiderkäufe, kleine Firmen | IWM | +0,10, p 0,71 | offen |
| Gewinnüberraschungen, kleine Firmen | IWM | -0,38, p 0,95 | nicht bestätigt |
| Abschläge bei geschlossenen Fonds | alle Fonds | +0,60, mit festem Kapital -0,21 | kein Beleg (Rechenartefakt) |
| Argos v1: Lernmodell auf 28 ETFs | gleichgewichteter Korb | +0,01, p 0,64 | offen |
| Argos v2: Meta-Labeling auf dem Trendfilter | Trendfilter allein | -0,35, p 0,97 | nicht bestätigt |

„Offen“ heißt: Der Unterschied war zu klein oder zu unsicher, um ihn von Zufall zu trennen. Alle Einzelheiten, auch die Zahlen je Jahr, stehen in `HYPOTHESEN.md` und in den Berichten unter `*/ergebnisse/`.

Was sich daraus lernen lässt:

- Der einfache Trendfilter (Kurs über dem Durchschnitt der letzten 200 Tage) hat den Ertrag nicht erhöht, aber die größten Rückgänge etwa halbiert. Das war das einzige Muster, das sich mehrfach gezeigt hat.
- Lernmodelle auf Tageskursen großer ETFs haben nichts gefunden, was über diesen Trendfilter hinausgeht (v1 und v2).
- Die Art der Depotrechnung kann ein Ergebnis erfinden. Die Fonds-Studie sah mit „Mittel aller Positionen“ hervorragend aus und war mit festem Kapital negativ. Seitdem wird nur noch mit festem Kapital gerechnet.
- Ohne vorab festgelegte Regeln wäre aus mehreren dieser Studien durch Nachbessern ein scheinbarer Erfolg geworden.

## Was liegt wo

| Baustein | Dateien | Anleitung |
|---|---|---|
| Einrichtung | `setup.ps1`, `requirements.txt`, `DATENQUELLEN.md` | `LAPTOP_EINRICHTEN.md` |
| Erster Backtest | `erster_backtest.py` | - |
| Risiko-Schicht | `risiko.py`, `backtest_mit_risiko.py`, `risiko_diagnose.py` (was kostet welcher Baustein?), `termine.csv`, `test_risiko.py`, `test_risiko_diagnose.py` | `ANLEITUNG_RISIKO.md` |
| Validierung | `validierung.py`, `validierung_starten.py`, `vorhersagen.py`, `test_validierung.py` | `ANLEITUNG_VALIDIERUNG.md` |
| Paper Trading (MT5) | `paper_trading_mt5.py`, `auftragsbuch.py` (Absicht, Antwort und Abgleich je Order), `abendbericht.py` (Bericht je Lauf, Vorfuehrung mit `--demo`), `abendbericht_demo.py`, `mt5_attrappe.py` (nachgebauter Broker fuer die Tests), `test_paper_trading.py`, `test_auftragsbuch.py`, `test_abendbericht.py` | `ANLEITUNG_PAPER_TRADING.md` |
| Fahrplan in Etappen (was umgesetzt, getestet und offen ist) | `status/ETAPPEN.md` | - |
| Gold-Signale | `signale.py`, `signale_validieren.py`, `test_signale.py` | `ANLEITUNG_SIGNALE.md` |
| Regel-Zentrale (alle Regeln, fuenf Pruefungen, Freigabe, Schatten-Auswertung) | `regeln.py`, `regeln_pruefen.py`, `laufzettel.py` (womit ein Prueflauf gerechnet hat, eingefrorene Kurse), `test_laufzettel.py`, `HYPOTHESEN.md`, `trendkorb.py`, `kombination.py`, `schatten_auswerten.py`, `test_regeln.py`, `test_trendkorb.py`, `test_kombination.py`, `test_schatten.py` | `ANLEITUNG_REGELN.md` |
| Oberflaeche (alles grafisch im Browser) | `oberflaeche_starten.py`, `oberflaeche_daten.py`, Ordner `oberflaeche/` | `ANLEITUNG_OBERFLAECHE.md` |
| Makro (FRED/ALFRED, Punkte 31-35) | `makro_daten.py`, `makro_signale.py`, `makro_strategie.py`, `makro_starten.py`, `makro_demo.py`, `zentralbank_sprache.py`, `konsens_beispiel.csv`, `test_makro.py` | `ANLEITUNG_MAKRO.md` |
| Nachrichtenmotor (GDELT, Punkte 41-50) | Ordner `nachrichten/` | `nachrichten/ANLEITUNG_NACHRICHTEN.md` |
| Geopolitik (Punkte 51-60) | Ordner `geopolitik/` (Start: `python -m geopolitik.geopolitik_starten --demo`) | `geopolitik/ANLEITUNG_GEOPOLITIK.md` |
| Alternative Daten (Punkte 71-80) | Ordner `alternativ/`, Start: `python -m alternativ.starten --demo` | `alternativ/ANLEITUNG_ALTERNATIV.md` |
| Prognosemodelle (81-90) | Ordner `modelle/` (Start: `python -m modelle.starten --demo`) | `ANLEITUNG_MODELLE.md` |
| Unternehmensanalyse (SEC EDGAR, Ideen 61-68) | Ordner `unternehmen/`, Start: `python -m unternehmen.analyse --demo` | `unternehmen/ANLEITUNG_UNTERNEHMEN.md` |

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest
```

Laeufe erzeugen lokale Dateien (Protokolle, Berichte, `holdout_tresor.json`,
`NOTAUS.txt` ...). Die stehen in `.gitignore` und kommen nicht ins Repo.
Das MT5-Login gehoert nie in eine Datei hier: Angemeldet wird nur im MetaTrader selbst.
API-Schluessel (FRED, EIA) stehen in `schluessel.env` im Ordner. Die Datei kommt durch `*.env`
in `.gitignore` nie ins Repo. Eine Umgebungsvariable wie `FRED_API_KEY` geht auch und hat Vorrang.

## Forschung und Betriebsberichte

Mnemosyne speichert vorab registrierte Forschungspläne, Argos-Läufe, Artefakte und Reproduktionsbelege in einem lokalen Register. Der synthetische SMA-Pilot startet mit `python regeln_pruefen.py --demo --mnemosyne`. Ein gespeicherter Lauf wird nie überschrieben: Nach einer Änderung am Code legt derselbe Befehl einen neuen Pilotlauf daneben.

## Das Ökosystem: wer baut auf wem auf

| Modul | Aufgabe | Stand |
|---|---|---|
| Mnemosyne | Gedächtnis: ein gemeinsames Register für Pläne, Läufe und Belege aller Module | läuft, Übungsdaten und Altimport |
| Aegis | Prüfer: schickt eine Regel durch feste Stufen und urteilt über Käufe | läuft, im Abendlauf nur beobachtend (`AEGIS_MODUS`) |
| Chronos | Marktphasen-Forschung, registriert seine Studien in Mnemosyne und lässt sie von Aegis prüfen | läuft mit Übungsdaten |
| Oracle | Wirtschaftsdaten und Fed-Meldungen mit Zeitstempel | eigenständig, braucht MySQL 8.4 |
| Prometheus | Auswertung von Fachliteratur | Stufe 1: Literaturkartei im gemeinsamen Register (`python -m Prometheus demo`), Anleitung in `Prometheus/README.md` |

Mnemosyne ist die Mitte: Chronos schreibt seine Studien dorthin, `python -m Mnemosyne aegis-mirror` übernimmt die Belege von Aegis ins Forschungsregister. Ob alles zusammen funktioniert, zeigt ein Befehl:

```powershell
python oekosystem_pruefen.py
```

Er prüft den Bestand (Abendlauf, Register, Spiegel) und fährt die ganze Kette einmal mit Übungsdaten in einem Wegwerf-Ordner. Er sendet keine Order und verändert keinen Eintrag in einem vorhandenen Register. [Mnemosyne-Anleitung](Mnemosyne/README.md)

Der Start mit `python oberflaeche_starten.py` verwendet gespeicherte Analysen und lädt die lokalen Paper- und Studienberichte. `--neu` berechnet die Analysen erneut. Archivierte Nachrichten lassen sich mit `python -m nachrichten.starten --archiv --stand 2020-01-01T12:00:00Z` zum damaligen Kenntnisstand lesen.

Die Zuliefererstudie läuft mit `python -m unternehmen.zulieferer_studie`. `--abrufen` lädt fehlende SEC-Daten über den konfigurierten SEC-Zugang. `--ausgabe unternehmen/zulieferer_pilot.json` speichert Quellprüfsummen, Meldungskennungen und die einzelnen Fälle. Die drei Lieferbeziehungen und das Entwicklungsfenster sind in der Studie festgelegt. Pro Branche gibt es ein Firmenpaar. Die wirtschaftliche Zielgröße ist das folgende Umsatzwachstum.

Optionale Python-Pakete sind `MetaTrader5` für das Windows-Demokonto und `anthropic` für KI-Textanalysen. Die Kernpakete in `requirements.txt` tragen die lokal verwendeten Versionen.
