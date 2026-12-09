# Kursbrücke (Stufe 1)

Chronos und Aegis haben bisher nur mit erfundenen Übungskursen gerechnet. Die Kursbrücke macht aus den
SPY-Kursen, die schon im Archiv auf dem Laptop liegen (`echtdaten/rohdaten/`), saubere **Entwicklungsdaten**
in genau den Formaten, die Chronos und Aegis verlangen. Mehr nicht: Stufe 1 testet keine Handelsregel,
trägt nichts in ein Register ein, lädt nichts herunter und ändert nichts am Abendlauf.

## Die drei Befehle

Im Ordner `trading_ki`, mit aktivierter `.venv`:

```powershell
python -m kursbruecke demo     # gefahrlos: alles mit erfundenen Kursen in einem Wegwerf-Ordner
python -m kursbruecke stand    # welche SPY-Abrufe im Archiv liegen (liest keinen Kurs)
python -m kursbruecke bauen    # die echten Entwicklungsdateien bauen und prüfen
```

Danach der Probelauf mit Chronos. `replay` rechnet nur die Marktphasen und registriert nichts:

```powershell
python -m Chronos replay --dataset kursbruecke\ausgabe\SPY_entwicklung_chronos.json --output kursbruecke\ausgabe\probelauf.json
```

Gelungen ist er, wenn nur zwei, drei Zeilen mit dem Dateipfad erscheinen.

**Nie** `python -m Chronos study` mit diesen Dateien starten: Jeder Lauf mit `study` bleibt für immer im
Register. Das kommt erst mit Stufe 2, mit eigenem Entwurf und deinem Ja.

## Was `bauen` schreibt

In `kursbruecke\ausgabe\` (steht in `.gitignore`, kommt nie ins Repo):

| Datei | Wofür |
|---|---|
| `SPY_entwicklung_chronos.json` | Eingabe für Chronos (PIT-Manifest, nur Partition „development“) |
| `SPY_entwicklung_aegis.csv` | Kurstabelle im Format von Aegis (Formatnachweis, Aegis prüft damit noch nichts) |
| `kalender.csv` | Handelskalender im Format von Aegis |
| `bericht.md` | Zeitraum, Zahlen, Prüfsummen, Annahmen. **Enthält keine Kurse.** Nur diese Datei liest Claude. |

## Wie der Holdout geschützt bleibt

- Feste Grenze im Code: Entwicklungsdaten nur bis 31.12.2021 (`GRENZE` in `lesen.py`, ein Test nagelt sie fest).
  Der früheste Holdout für Tageskurse von ETFs beginnt am 5.7.2022, die Brücke hält ein halbes Jahr Abstand.
- Die Archivdatei wird Zeile für Zeile gelesen. Bei der ersten Zeile ab dem 1.1.2022 wird nur noch das Datum
  gelesen, dann ist Schluss. Alle späteren Bytes laufen nur durch die Prüfsumme (damit eine veränderte Datei
  auffällt), werden aber nie in Zahlen umgewandelt. Ein Test beweist das mit Unsinn nach der Grenze.
- Fester Abruf: der neueste bis zum 21.11.2026 (derselbe Stichtag wie in der Trend-Korb-Studie).
- Der Zeitraum 1.1.2022 bis 4.7.2022 war in Argos schon Entwicklung. Er darf nie Teil eines Aegis-Holdouts werden.

## Was `bauen` prüft (bricht sonst mit einer deutschen Meldung ab)

- Der Abruf stammt von Yahoo (Stooq hat keine Dividenden).
- Prüfsumme der Archivdatei stimmt mit `abrufe.jsonl` überein.
- Die Datei reicht über die Grenze hinaus (sonst wäre der Abruf unvollständig).
- Tage streng aufsteigend; jeder Tag hat positive, in sich stimmige Kurse; kein Aktiensplit.
- Die Handelstage stimmen genau mit dem NYSE-Kalender von Argos überein (`ereignisse/kalender.py`).
- Zum Schluss lesen Chronos und Aegis die Dateien selbst wieder ein. Erst dann gilt der Lauf als gelungen.

Eine Fehlermeldung nennt höchstens Daten (Tage), nie einen Kurs.

## Annahmen (stehen auch im Bericht und in der Chronos-Datei)

- **Wann war ein Kurs bekannt?** Der Börsenschluss 16:00 New York gilt als „damals bekannt“, obwohl wir die
  Kurse erst 2026 abgerufen haben (ausgewiesene Näherung, Awa 9.12.2026: ja). An den 64 verkürzten Tagen seit
  1993 schloss die Börse um 13:00. Dort steht trotzdem 16:00: die vorsichtige Richtung.
- **Dividenden:** Die Brücke bereinigt selbst, nur aus Schlusskursen und Dividenden vor der Grenze.
  Am Ex-Tag mit Dividende D werden alle früheren Kurse mit (1 − D / Schluss am Vortag) multipliziert.
  Yahoos „Adj Close“ wird nicht benutzt, weil darin auch spätere Dividenden stecken.
- **Splits:** SPY hatte keinen. Vor jedem weiteren Markt muss das neu geprüft werden.

## Aufbau

| Datei | Inhalt |
|---|---|
| `lesen.py` | Abruf wählen, bis zur Grenze lesen, Prüfsumme, Plausibilität |
| `bauen.py` | Bereinigung, Kalenderabgleich, Dateien für Chronos und Aegis, Gegenlesen, Bericht |
| `uebung.py` | erfundene Kurse (Name ERFUNDEN, Herkunft „demo“) für Demo und Tests |
| `__main__.py` | die Befehle `demo`, `stand`, `bauen` |
| `test_kursbruecke.py` | Tests: `python -m pytest kursbruecke -q` |

Die Brücke ändert keine Datei von Chronos, Aegis, Mnemosyne oder dem Abendlauf. Sie ruft nur deren Lesefunktionen auf.

## Rückweg

Den Ordner `kursbruecke` samt `ausgabe` löschen. Die Ökosystem-Prüfung zeigt dann nur einen Hinweis.
Es gibt keinen Registereintrag, der bleiben würde.
