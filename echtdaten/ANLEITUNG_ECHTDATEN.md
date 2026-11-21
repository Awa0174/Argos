# Echte Daten für Argos

Bisher liefen fast alle Bausteine nur mit künstlichen Daten. Dieser Ordner holt echte Daten aus kostenlosen
Quellen, legt sie mit Abrufzeit ab und rechnet einen ersten Backtest mit echten Kursen.

## Zwei Befehle (auf dem Laptop, im Ordner `trading_ki`, `.venv` aktiv)

```powershell
cd $HOME\Documents\trading_ki
.\.venv\Scripts\Activate.ps1
python -m echtdaten.starten          # alle Quellen holen, 5 bis 15 Minuten
python -m echtdaten.backtest_echt    # SMA 200 gegen Kaufen und Halten, echte Kurse, nach Kosten
```

Danach liegen die Berichte in `echtdaten\ergebnisse\`. Sie enthalten keine Schlüssel und keine Kontodaten.
Claude kann sie über den Ordnerzugriff lesen und ins Repo legen.

Nur eine Quelle: `python -m echtdaten.starten --nur kurse` (oder `fred`, `eia`, `sec`, `gdelt`, `cftc`).
Ohne Internet ansehen, was geholt würde: `python -m echtdaten.starten --liste`.

## Welche Quelle für welchen Baustein

| Quelle | Kosten | Baustein | Was du brauchst |
|---|---|---|---|
| Yahoo (yfinance) | gratis | Grundregel, Gold, Trend-Korb, Modelle, Ziele der alternativen Daten | nichts |
| Stooq | gratis | Ersatz, wenn Yahoo für einen Wert ausfällt (ohne Dividenden) | nichts |
| FRED/ALFRED | gratis | Makro 31 bis 35, Fracht (Cass) | `FRED_API_KEY` in `schluessel.env` |
| EIA | gratis | Energie 76 (Öl- und Gaslager) | `EIA_API_KEY` in `schluessel.env` |
| SEC EDGAR | gratis | Unternehmen 61 bis 68 | `SEC_USER_AGENT=Argos-Lernprojekt deine@mail` in `schluessel.env` |
| GDELT | gratis | Geopolitik 51 bis 60, Nachrichten 41 bis 50 | nichts |
| CFTC COT | gratis | neu: Positionen großer Spekulanten | nichts |

Fehlt ein Schlüssel, läuft der Rest weiter, und der Bericht sagt, was zu tun ist.

## Warum „mit Abrufzeit“? (Point-in-time)

Viele Quellen ändern ihre Vergangenheit. Yahoo rechnet alte Kurse nach jeder Dividende um, das
Arbeitsministerium korrigiert die Arbeitsmarktzahlen der Vormonate, GDELT zählt nachträglich Artikel dazu.
Rechnet ein Backtest mit dem Stand von heute, weiß er manchmal mehr, als man damals wissen konnte. Das nennt
man **Vorschau-Verzerrung** (look-ahead bias). Sie lässt Strategien besser aussehen, als sie sind.

Deshalb gilt hier:

1. **Nie überschreiben.** Jeder Abruf wird eine neue Datei: `echtdaten\rohdaten\<quelle>\<name>\<Zeit>.csv.gz`.
2. **Alles notieren.** `echtdaten\rohdaten\abrufe.jsonl` hat je Datei Abrufzeit (UTC), Größe und Prüfsumme
   (SHA-256). Eine nachträglich veränderte Datei fällt beim Lesen auf.
3. **Stand eines Tages holen.** `archiv.stand_bis("kurse", "SPY", "2026-11-21")` gibt genau den Abruf, der an
   dem Tag der neueste war.
4. **Wo die Quelle es kann, die alten Stände mitnehmen.** FRED liefert über ALFRED jeden Wert mit dem Tag, ab
   dem er bekannt war. Die SEC nennt zu jeder Zahl das Meldedatum. Bei EIA und Yahoo gibt es das nicht: Dort
   beginnt der Beleg mit dem ersten eigenen Abruf.

Je öfter du `python -m echtdaten.starten` laufen lässt (zum Beispiel einmal pro Woche), desto mehr echte
Point-in-time-Geschichte sammelt Argos.

## Der erste Backtest

`backtest_echt.py` rechnet nur die Standardregel **SMA 200** auf SPY und GLD:

- Entschieden am Abend, gehandelt zur Eröffnung am nächsten Tag.
- Kosten wie in `validierung.KostenModell()` (0,12 % je Kauf oder Verkauf), dazu doppelt und dreifach als Stresstest.
- Benchmark: Kaufen und Halten desselben Werts, gleicher Zeitraum, gleiche Kosten.
- **Holdout bleibt zu:** Die letzten 20 % der Zeit werden weder gerechnet noch gezeigt. Die Grenze ist dieselbe
  wie in der Regel-Zentrale.
- **An nichts drehen.** Jede weitere Variante mit echten Kursen wäre ein zusätzlicher Versuch, und den zählt nur
  `regeln_pruefen.py` mit. Andere Parameter also nur dort ausprobieren.

## Rückgängig machen

Der Ordner `echtdaten\` ändert keine andere Datei. Löschst du ihn, ist alles wie vorher. `rohdaten\` darfst du
löschen, wenn der Platz knapp wird. Dann fehlt nur die gesammelte Geschichte.

## Tests

`python -m unittest echtdaten.test_echtdaten` (ohne Internet, alle Abrufe nachgebaut).
