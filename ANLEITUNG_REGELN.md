# Regel-Zentrale: alle Regeln anschließen, nur geprüfte handeln

## Was ist neu?

Bisher hat das Paper Trading nur mit einer Regel gehandelt: SMA 200. Alle anderen Bausteine liefen für sich und schrieben nur Berichte.

Jetzt gibt es eine **Regel-Zentrale** (`regeln.py`). Sie sammelt alle Regeln, die Kauf- oder Verkaufssignale geben, in einer Liste:

| Bereich | Regeln | Braucht |
|---|---|---|
| Grundregel | SMA 200 für Gold und US-Aktien | nur Internet (Yahoo) |
| Gold-Signale | 21, 22, 24, 25, 26, 27, 30 | nur Internet (Yahoo) |
| Makro | 31-35 als Makro-Score für Gold | `FRED_API_KEY` |
| Geopolitik | 56 Konflikt-Index für Gold | `geopolitik_daten/gdelt_tage.csv` |
| Alternative Daten | 75, 76, 78, 79 | `EIA_API_KEY`, `FRED_API_KEY`, eigene Trends-Dateien |

**Nicht angeschlossen:** Nachrichten (41-50), Geopolitik-Lageberichte (51-55, 57-60) und Firmenanalyse (61-68) geben keine Kauf- oder Verkaufssignale. Sie sind Werkzeuge und Berichte. Die Prognosemodelle (81-90) werden in einem eigenen nächsten Schritt angeschlossen.

## Der Ablauf

1. **Prüfen** (etwa einmal im Monat):
   `python regeln_pruefen.py`
   Jede Regel muss fünf Prüfungen bestehen: Walk-Forward, doppelte Kosten, besser als Halten, Timing besser als Zufall, Deflated Sharpe. Das Ergebnis steht in `regeln_freigabe.json` und `regeln_bericht.txt`.
2. **Handeln** (jeden Abend):
   `python paper_trading_mt5.py` (Trockenlauf) oder `python paper_trading_mt5.py --handeln`.
   - Nur **freigegebene** Regeln stimmen ab. Sagt die Mehrheit „investiert“, wird gekauft oder gehalten.
   - Gibt es für ein Symbol keine freigegebene Regel, wird dort nichts gekauft und eine eigene offene Position geschlossen.
   - Fehlen aktuelle Daten, passiert lieber nichts: kein Kauf, kein Verkauf, der Stop bleibt.
   - Alle anderen Regeln rechnen trotzdem mit und landen in `regeln_stimmen.csv` (Schattenbetrieb). So siehst du später, ob eine Regel gut gelegen hätte.

Gehandelt werden kann nur, was ein MT5-Symbol hat: Gold-Regeln (GLD) als `XAUUSD`, US-Aktien-Regeln (SPY) als `US500`. Regeln für Öl, Erdgas, Mais oder Fracht werden geprüft, aber noch nicht gehandelt. Neue Zuordnungen kommen in `MT5_SYMBOL` in `regeln.py`.

## Wichtig

- „Freigegeben“ heißt **nicht** „macht Gewinn“. Es heißt nur: Die Regel hat die Prüfung bestanden und darf mit Spielgeld zeigen, was sie kann.
- Wenn keine Regel besteht, handelt das Paper Trading nichts. Das ist ein ehrliches Ergebnis und kein Fehler.
- `python regeln_pruefen.py --demo` prüft mit künstlichen Kursen, nur als Funktionstest. Diese Freigaben zählen nie.
- Nur einzelne Bereiche prüfen: `python regeln_pruefen.py --nur Grundregel Gold-Signale`

## Rückgängig machen

Die alte Version liegt als `paper_trading_mt5_vorher.py` im Ordner. Umbenennen genügt, um wieder nur mit SMA 200 zu handeln.

## Tests

`python -m unittest test_regeln.py test_paper_trading.py -v`

## Schlüssel

Die Schlüssel stehen in `schluessel.env` im Ordner `trading_ki` (eine Zeile je Schlüssel, z. B. `FRED_API_KEY=...`). `schluessel.py` liest die Datei automatisch. Durch `*.env` in `.gitignore` kommt sie nie ins Repo. Ein mit `setx` gesetzter Schlüssel hat Vorrang. Neuen Schlüssel bekommen: einfach die Zeile in der Datei ersetzen.

## Übungsregel

Weil am 19.11.2026 keine Regel bestanden hat, handelt **SMA 200 (SPY) auf US500 als Übung** mit Spielgeld. Das ist keine Gewinnerwartung, sondern dient dazu, Orders, Spreads, Stops und die Risiko-Schicht echt kennenzulernen. In der Statuszeile steht dann `[UEBUNG: ...]`. Abschalten: in `regeln.py` die Zeile `UEBUNGSREGELN = {"SMA 200 (SPY)"}` durch `UEBUNGSREGELN = set()` ersetzen.
