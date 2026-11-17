# Risiko-Schicht: Anleitung

## Was ist neu?

| Datei | Wofür |
|---|---|
| `risiko.py` | Die Risiko-Schicht. Alle zehn Schutzfunktionen und alle Grenzwerte (Klasse `RisikoEinstellungen` ganz oben). |
| `backtest_mit_risiko.py` | Neuer Backtest: SMA-200-Regel für SPY, QQQ, GLD und TLT, jede Order läuft durch `risiko.py`. |
| `test_risiko.py` | Automatische Tests, mindestens einer pro Schutzfunktion. |
| `termine.csv` | Termine für die Event-Sperre (FOMC-Zinsentscheide 2025 bis 2027 von federalreserve.gov, Stand 17.11.2026; 2027 vorläufig). |

`erster_backtest.py` wurde **nicht** verändert. Der neue Backtest leiht sich daraus nur die Funktion `kennzahlen()`.

## Das Prinzip

Die Strategie macht nur einen **Vorschlag** (eine `Order`). Der `RisikoManager` entscheidet:
ablehnen, kürzen oder freigeben. Später sitzt genau diese Prüfung vor dem Broker.
Positionen schließen ist immer erlaubt, nur neues Risiko wird gebremst. Ausnahme: der Notaus stoppt alles.

Reihenfolge in `pruefe_order()`:
1. Notaus aktiv? (10) → alles ablehnen
2. Schließt die Order nur? → erlauben
3. Kein Stop angegeben? → ablehnen
4. Event-Sperre (8), Tagesverlust-Sperre (2), Drawdown-Sperre (4), Spread zu hoch (6) → ablehnen
5. Größe berechnen (1), bei Drawdown über 10 % halbieren (4)
6. Durch Exposure-Budgets kürzen (9), dann durch Klumpenrisiko (5)
7. Ausführung als Limit-Order (7); Stop nach Volatilität (3)

## Die zehn Bausteine kurz erklärt

| Nr | Name | Was passiert | Standardwert |
|---|---|---|---|
| 1 | Dynamic Position Sizing | Menge = (1 % vom Konto) / Abstand zum Stop. Weiter Stop → kleinere Position. Deckel: max. 30 % des Kontos pro Position. | `risiko_pro_trade = 0.01` |
| 2 | Daily Loss Circuit Breaker | Mehr als 3 % Verlust an einem Tag → einen Kalendertag keine neuen Trades. | `max_tagesverlust = 0.03` |
| 3 | Volatility-Aware Stops | Stop = Einstieg − 3 × ATR (durchschnittliche Tagesschwankung). Er wird nachgezogen, aber nie zurück. | `stop_atr_faktor = 3.0` |
| 4 | Maximum Drawdown Guardian | Ab 10 % unter dem Höchststand: halbe Größe. Ab 20 %: Sperre, bis du `drawdown_entsperren()` aufrufst. | `dd_warnung`, `dd_sperre` |
| 5 | Correlation Risk Manager | Werte mit Korrelation ≥ 0,7 zählen als ein Klumpen. Ihr gemeinsames Stop-Risiko ist auf 2 % begrenzt. | `max_klumpenrisiko = 0.02` |
| 6 | Spread Protection | Spread über 0,5 % oder mehr als 3× normal → nicht handeln. | `max_spread`, `max_spread_faktor` |
| 7 | Slippage Protection | Kauf nur bis 1 % über dem erwarteten Kurs (Limit-Order). Schlechtere Ausführung zählt als technischer Fehler. | `max_slippage = 0.01` |
| 8 | Event Risk Lock | Am Tag vor einem Termin aus `termine.csv` und am Termintag selbst: keine neuen Trades. | `event_tage_vorher = 1` |
| 9 | Exposure Budgeting | Alle Positionen zusammen max. 100 % des Kontos, pro Markt 60 %, pro Strategie 100 %, alle Stop-Risiken zusammen max. 5 %. | `max_exposure_*`, `max_offenes_risiko` |
| 10 | Emergency Kill Switch | 3 technische Fehler in Folge (kaputte Kurse, Kurssprung über 25 %, Broker-Fehler) → Notaus. Mit Datei: Liegt `NOTAUS.txt` im Ordner, ist alles gestoppt. Du kannst sie auch selbst anlegen. | `max_fehler_in_folge = 3` |

## Testen (im Ordner `trading_ki`, PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
python -m unittest test_risiko.py -v     # erwartet: 13 Tests, am Ende "OK"
python backtest_mit_risiko.py --demo     # ohne Internet, mit künstlichen Kursen
python backtest_mit_risiko.py            # mit echten Kursen von Yahoo, zeigt danach ein Diagramm
```

Nach dem Lauf steht in `risiko_protokoll.txt` jede einzelne Entscheidung der Risiko-Schicht
(z. B. „SPY: abgelehnt - Event-Sperre: FOMC …“).

**Hinweis zum Demo-Lauf:** Die künstlichen Kurse sind Zufall. Die Rendite dort sagt nichts über die Strategie aus.
Sie zeigen nur, dass die Schutzfunktionen greifen.

**Was der Backtest nicht echt prüfen kann:** Mit Tagesdaten gibt es keine echten Spreads. Deshalb wird ein fester
Spread angenommen, und die Spread-Sperre greift im Backtest nie. Sie ist über die Tests geprüft und wird erst mit
Live-Kursen vom Broker wirklich wichtig.

## Selbst ausprobieren

- In `risiko.py` in `RisikoEinstellungen` einen Wert ändern, z. B. `risiko_pro_trade = 0.005`, und den Backtest neu starten. Was passiert mit Drawdown und Rendite?
- In `termine.csv` eine Zeile mit einem Datum hinzufügen, z. B. CPI-Termine (US-Inflationsdaten, siehe bls.gov). Format: `2026-12-10;CPI USA;hoch`
- Notaus testen: eine Datei `NOTAUS.txt` anlegen. Der `RisikoManager` muss dafür mit `notaus_datei="NOTAUS.txt"` erstellt werden (im Backtest absichtlich aus).

## Rückgängig machen

Alle Änderungen sind **neue Dateien**. Zum Rückgängigmachen löschst du einfach
`risiko.py`, `backtest_mit_risiko.py`, `test_risiko.py`, `termine.csv`, `ANLEITUNG_RISIKO.md`
(und ggf. `risiko_protokoll.txt`). `erster_backtest.py` funktioniert danach wie vorher.

Tipp für später: Mit Git (`git init`, dann `git add .` und `git commit -m "..."`) kannst du jeden Stand sichern
und mit einem Befehl zurückspringen.
