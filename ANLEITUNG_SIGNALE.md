# Gold-Signale 21–30: Anleitung

Drei neue Dateien im Ordner `trading_ki`. Keine vorhandene Datei wurde geändert.

| Datei | Was drin ist |
|---|---|
| `signale.py` | Die Signale selbst (Rechenfunktionen + je eine Test-Strategie) |
| `signale_validieren.py` | Schickt alle Signale durch deine Validierung und schreibt `signale_bericht.txt` |
| `test_signale.py` | 16 automatische Tests, laufen ohne Internet |

## Was gebaut ist und was nicht

Gold wird über den ETF **GLD** gemessen (Yahoo-Tagesdaten, echtes Börsenvolumen).
Dazu als Kontext: Dollar-Index `DX-Y.NYB`, 10-Jahres-Zins `^TNX`, Aktien `SPY`, Angst-Index `^VIX`.

| Nr. | Funktion | Stand | Ehrliche Einschränkung |
|---|---|---|---|
| 21 | Multi-Timeframe | gebaut | Zeitfenster = 20, 100, 250 Tage. Stunden-Charts erst mit MT5 |
| 22 | Gold-Dollar-Divergenz | gebaut | – |
| 23 | Handelszeiten | **teilweise** | Mit Tagesdaten nur „Nacht (Asien+Europa)" gegen „US-Handelszeit". Asien und Europa getrennt geht erst mit Stundendaten aus MT5. Die Funktion dafür (`sitzungs_analyse`) ist fertig und getestet |
| 24 | Ausbruch mit Volumen | gebaut | Volumen von GLD ist echt. Bei MT5 (CFD) gibt es nur „Tick-Volumen", das ist etwas anderes |
| 25 | Mean Reversion | gebaut | Marktphase = Efficiency Ratio (Seitwärts vs. Trend) |
| 26 | Volatilitäts-Kompression | gebaut | – |
| 27 | VWAP-Abstand | **Ersatz** | Echter VWAP braucht Minutendaten. Gebaut ist ein 20-Tage-VWAP aus Tagesdaten. Anderes Werkzeug, gleiche Idee |
| 28 | Order Flow | **nicht gebaut** | Braucht kostenpflichtige CME-Tickdaten. Gratis gibt es nur indirekt etwas (COT-Bericht, wöchentlich) |
| 29 | Spot-Futures-Basis | **nicht gebaut** | Yahoo hat keinen sauberen Spot-Goldpreis, und Futures/GLD schließen zu anderen Uhrzeiten. Der Messfehler wäre größer als die Basis selbst. Mit MT5 eventuell möglich, wenn dein Broker Spot und Future anbietet |
| 30 | Cross-Asset-Bestätigung | gebaut | Zusammenhänge (z. B. Gold–Dollar) ändern sich über die Jahre. Genau das prüft die Validierung |

## Schritt 1: Tests laufen lassen (ohne Internet)

In PowerShell im Ordner `trading_ki`:

```powershell
.\.venv\Scripts\Activate.ps1
python -m unittest test_signale -v
```

Erwartet: am Ende `Ran 16 tests ... OK`. Zur Sicherheit auch die alten Tests:
`python -m unittest test_validierung test_risiko`

## Schritt 2: Probelauf mit künstlichen Kursen

```powershell
python signale_validieren.py --demo
```

Dauert etwa 15–30 Sekunden. Die Zahlen sind bedeutungslos, es geht nur darum, dass alles läuft.

## Schritt 3: Echter Lauf mit Yahoo-Daten

```powershell
python signale_validieren.py
```

Nur das heutige Lagebild (schnell): `python signale_validieren.py --lage`

### So liest du den Bericht

Für jedes Signal kommen dieselben Prüfungen wie bei der SMA-Strategie:
Blick in die Zukunft (11), Walk-Forward (12), doppelte Kosten (14), Vergleich mit „Gold halten" und
„Gold über SMA 200" (15), Zufalls-Timing-Test (19).

Neu sind zwei Dinge:

- **Filter-Vergleich:** Bei 21, 24, 25, 26 und 30 ist das Signal ein Filter. Getestet wird die
  Strategie *mit* gegen *ohne* Filter. Nur wenn p unter 0,05 liegt, bringt der Filter belastbar etwas.
- **Hürde für alle zusammen:** Es werden 7 Signale mit je ca. 6 Varianten getestet, zusammen rund 45 Versuche.
  Wer so oft würfelt, findet zufällig immer etwas, das gut aussieht. Die *Deflated Sharpe* (Spalte
  „DSR p") hebt die Hürde deshalb über alle Versuche an.

„5/5 → Kandidat" heißt nicht „macht Gewinn", sondern „lohnt sich im Paper Trading weiter zu beobachten".
Rechne damit, dass die meisten Signale durchfallen. Das ist normal und genau der Sinn der Prüfung.

### Holdout (erst ganz am Ende!)

Die letzten 20 % der Daten bleiben gesperrt. Seit dem 20.11.2026 gibt es dafür nur noch **eine Tür**, und zwar für alle Regeln dieselbe: `python regeln_pruefen.py --holdout "Regelname"`. Sie geht nur für Regeln auf, die alle fünf Prüfungen bestanden haben, und für jede Regel nur einmal (siehe `ANLEITUNG_REGELN.md`, Abschnitt „Die Schlussprüfung“).

`python signale_validieren.py --holdout "30 Cross-Asset"` bricht deshalb mit echten Kursen sofort ab. Zusammen mit `--demo` läuft der Schalter weiter, aber nur als Funktionstest mit künstlichen Kursen.

## Stundendaten für 23 (später, wenn MT5 läuft)

```python
import MetaTrader5 as mt5, pandas as pd
import signale as s
mt5.initialize()
kerzen = mt5.copy_rates_from_pos("XAUUSD", mt5.TIMEFRAME_H1, 0, 20000)   # Symbolname beim Broker prüfen
df = pd.DataFrame(kerzen)
df.index = pd.to_datetime(df["time"], unit="s")
df = df.rename(columns={"close": "Close"})
print(s.sitzungs_analyse(df, zeitzone="Europe/Athens"))   # Server-Zeitzone deines Brokers!
```

Achtung: MT5 liefert die Zeiten in **Server-Zeit** des Brokers (oft Osteuropa-Zeit). Steht sie falsch,
landen die Stunden in der falschen Sitzung.

## Rückgängig machen

Die drei Dateien `signale.py`, `signale_validieren.py`, `test_signale.py` löschen
(und gegebenenfalls `signale_bericht.txt`). Sonst hängt nichts davon ab.

## Was noch nicht verbunden ist

Die Signale laufen durch die Validierung, aber noch nicht durch die Risiko-Schicht (`risiko.py`)
und nicht ins Paper Trading. Das ist der nächste Schritt, sobald ein Signal die Prüfung besteht.
