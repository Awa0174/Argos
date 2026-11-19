# Nachrichtenmotor: Anleitung (Kategorie E, Ideen 41 bis 50)

Ziel: Nachrichten so aufbereiten, dass ein Handelssystem sie **ehrlich** nutzen kann. Das heißt: wissen, *wann* eine Meldung wirklich verfügbar war, Kopien nicht mehrfach zählen, echte Neuigkeiten von Wiederholungen trennen und Behauptungen gegen Originalquellen prüfen.

Alles liegt im eigenen Ordner `nachrichten/`. Bestehende Dateien wurden nicht verändert (nur eine Zeile in `README.md` und eine in `.gitignore`). Es werden **keine neuen Pakete** gebraucht: nur Python, `pandas` und `numpy`, die du schon hast.

## Was ist neu?

| Datei | Idee | Wofür |
|---|---|---|
| `meldung.py` | **45** | Eine Meldung mit drei Zeitpunkten (veröffentlicht, erfasst, aktualisiert), `verfuegbar_ab()`, Warnungen zu verdächtigen Zeitstempeln, Zuordnung zu Handelstagen, Zukunfts-Test, Archiv |
| `sammler.py` | **41** | GDELT-Abfrage, RSS/Atom-Feeds (Fed, EZB, SEC), Sperrliste für Bezahlseiten (WSJ u. a.) |
| `dubletten.py` | **43** | Fast gleiche Meldungen erkennen (Zeichen-Bausteine, Zahlen-Veto, MinHash/LSH für große Mengen) |
| `klassifikation.py` | **42** | Kategorie je Meldung (Zinspolitik, Übernahme, Insolvenz, Konflikt ...) per Regeln, dazu ein lernendes Naive-Bayes-Modell und `bewerte()` |
| `unabhaengigkeit.py` | **44** | Geschichten bilden; je Meldung: Kopie, Agentur, eigene Belege oder Nacherzählung; Zahl unabhängiger Belegketten |
| `neuigkeit.py` | **48** | Neuigkeitswert 0 bis 1 im Vergleich zu den letzten 7 Tagen |
| `primaerquellen.py` | **46** | Verzeichnis amtlicher Quellen, Abgleich der Zahlen (auch „25 Basispunkte“ = „1/4 Prozentpunkt“) |
| `marktreaktion.py` | **47** | Passte die Kursreaktion zur Nachricht? bestätigt / Widerspruch / eingepreist, mit Unsicherheitsbereich |
| `stimmung.py` | **49** | Stimmung je Meldung (Wörterbuch DE/EN mit Verneinung), Tagesverlauf, Stimmungswandel als z-Wert |
| `sprachen.py` | **50** | Meldungen in DE/EN/FR/ES/IT demselben Ereignis zuordnen, Vorsprung nicht-englischer Quellen messen |
| `motor.py` | alle | Alles zusammen: `analysiere()`, `tagesmerkmale()` für Strategien, `pruefe_motor_lookahead()` |
| `demo.py` | | Künstliche Nachrichtenwelt mit allen Sonderfällen, ohne Internet |
| `starten.py` | | Startskript mit Bericht |
| `textwerkzeuge.py` | | Gemeinsame Helfer (Umlaute, Zahlen auf Deutsch und Englisch, Ähnlichkeitsmaße) |
| `test_*.py` | | 79 automatische Tests |

## Schritt 1: Testen ohne Internet (PowerShell, im Ordner `trading_ki`)

Wichtig: Immer aus dem **Hauptordner** starten (dort, wo `README.md` liegt), nicht aus `nachrichten\`. Deshalb heißt es `python -m nachrichten.starten` mit Punkt statt `python nachrichten\starten.py`.

```powershell
.\.venv\Scripts\Activate.ps1
python -m unittest discover -s nachrichten -t . -v    # erwartet: 79 Tests, am Ende "OK"
python -m nachrichten.starten --demo                  # künstliche Daten, wenige Sekunden
```

Der Bericht steht danach in `nachrichten_bericht.txt`. Achte auf die Zeile **„Prüfung 'kein Blick in die Zukunft': BESTANDEN“**.

## Schritt 2: Echte Meldungen von GDELT holen

```powershell
python -m nachrichten.starten --gdelt "gold" --zeitraum 3d
python -m nachrichten.starten --gdelt "\"federal reserve\" OR ECB" --zeitraum 24h
python -m nachrichten.starten --gdelt "Goldpreis" --sprache german --zeitraum 7d
python -m nachrichten.starten --rss                   # amtliche Feeds als Primärquellen
python -m nachrichten.starten --archiv --kurs GLD     # Archiv auswerten + Marktreaktion gegen GLD
```

Jeder Abruf landet in `nachrichten_archiv.jsonl` (bleibt lokal, kommt nicht ins Repo). Das Archiv ist dein **ehrliches Gedächtnis**: Für jede Meldung bleibt der *früheste* Zeitpunkt gespeichert, zu dem du sie gesehen hast. Wenn du regelmäßig abrufst (z. B. stündlich), entsteht mit der Zeit ein Verlauf, den du für Backtests ohne Schönfärberei nutzen kannst.

Gut zu wissen über GDELT:
- Höchstens 250 Treffer pro Abfrage, ungefähr 3 Monate zurück. Bitte nicht öfter als alle 5 Sekunden abfragen (das Skript wartet automatisch).
- GDELT liefert **nur Titel, Link, Sprache, Land und Zeit**, keine Artikeltexte. Darum finden die Bausteine 44 und 46 bei GDELT-Meldungen wenig Zahlen und Zitate. Sie sind dann eher vorsichtig (lieber „nacherzählt“ als „unabhängig“).
- Als Verfügbarkeit wird `seendate` (wann GDELT den Artikel gesehen hat) plus 15 Minuten genommen.

## Lizenz: warum kein Wall Street Journal

Wir laden nie Artikelseiten herunter, nur Metadaten. Seiten mit Bezahlschranke und Nutzungsbedingungen gegen automatisches Auslesen (WSJ, Barron's, FT, Bloomberg u. a.) werden in `sammler.GESPERRTE_DOMAINS` sogar ganz aussortiert. Die Liste ist ein Startpunkt, keine Rechtsberatung. Vor jeder neuen Quelle die Nutzungsbedingungen lesen.

## So nutzt du das in einer Strategie

```python
from nachrichten import motor
tabelle = motor.analysiere(meldungen)                     # eine Zeile je Meldung
merkmale = motor.tagesmerkmale(tabelle, handelstage)      # eine Zeile je Handelstag
# z. B. merkmale["ereignisse_zinspolitik"], merkmale["stimmung"]
print(motor.pruefe_motor_lookahead(meldungen, handelstage))   # muss [] ergeben
```

Gezählt wird eine Meldung nur, wenn sie **keine Kopie**, **eine eigene Belegkette**, **wirklich neu** (Neuigkeit ≥ 0,5) und **nicht im Widerspruch zu einer Primärquelle** ist. Ein Ereignis zählt einmal, am ersten Handelstag, an dessen Schlusskurs (16:00 New York) es bekannt war. Danach gehört jede Idee durch die Validierung (`validierung.py`), wie alle anderen Signale.

**Nie** in eine Strategie: `marktreaktion.py` (schaut absichtlich auf spätere Kurse) und `pruefe_meldungen(..., nur_vergangenheit=False)`.

## Ehrlich: was getestet ist und was nicht

- **Alle 79 Tests laufen mit künstlichen Daten** (selbst geschriebene Schlagzeilen, erfundene Kurse). Sie beweisen, dass der Code tut, was er soll. Sie beweisen **nicht**, dass Nachrichten Kurse vorhersagen.
- **GDELT und die RSS-Feeds konnte ich nicht live testen**: Aus meiner Cloud-Umgebung sind diese Seiten gesperrt. Das Einlesen ist mit nachgebauten Antworten im echten Format getestet. Bitte Schritt 2 einmal auf deinem Laptop ausführen und mir sagen, ob Fehler kommen.
- Die Regel-Klassifikation trifft 42 von 43 selbst geschriebenen Beispiel-Schlagzeilen. Wie gut sie bei echten GDELT-Titeln ist, weißt du erst, wenn du 100 bis 200 echte Titel von Hand einordnest und `klassifikation.bewerte()` laufen lässt.
- Stimmung per Wörterbuch ist grob (keine Ironie, kein Zusammenhang). „Zinssenkung“ ist für Aktien eher gut, für den Dollar eher schlecht. Das Wörterbuch weiß das nicht.
- Sprachvergleich versteht nur DE/EN/FR/ES/IT und nur die Begriffe in `sprachen.KONZEPTE`. Erweitere die Liste für deine Themen.
- Bei sehr großen Mengen (über 400 Meldungen) nutzt die Dublettensuche ein Näherungsverfahren. Extrem häufige Standardfloskeln werden dabei übersprungen, das kann in seltenen Fällen eine Kopie übersehen.

## Rückgängig machen

Alles ist in eigenen kleinen Commits. Den ganzen Ordner wieder loswerden:

```powershell
git log --oneline -- nachrichten          # Commits ansehen
git revert <commit-nummer>                # einen Commit rückgängig machen (Verlauf bleibt erhalten)
```

Oder einfach den Ordner `nachrichten\` löschen: Kein anderer Teil von Argos hängt davon ab. Das Archiv `nachrichten_archiv.jsonl` und `nachrichten_bericht.txt` kannst du jederzeit löschen.

## Nächste sinnvolle Schritte

1. Eine Woche lang stündlich `--gdelt` für deine Themen abrufen (Windows-Aufgabenplanung), damit das Archiv wächst.
2. 100 echte Titel von Hand einordnen und die Klassifikation messen.
3. `tagesmerkmale()` als Zusatzsignal in eine Gold-Strategie geben und durch `validierung.py` schicken.
