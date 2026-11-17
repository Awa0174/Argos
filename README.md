# Argos

Lernprojekt fuer eine Trading-KI: vom ersten Backtest ueber Risiko-Schicht und
Validierung bis zum Paper Trading auf einem MetaTrader-5-Demokonto.

## Was liegt wo

| Baustein | Dateien | Anleitung |
|---|---|---|
| Einrichtung | `setup.ps1`, `requirements.txt`, `DATENQUELLEN.md` | Kopf von `setup.ps1` |
| Erster Backtest | `erster_backtest.py` | - |
| Risiko-Schicht | `risiko.py`, `backtest_mit_risiko.py`, `termine.csv`, `test_risiko.py` | `ANLEITUNG_RISIKO.md` |
| Validierung | `validierung.py`, `validierung_starten.py`, `vorhersagen.py`, `test_validierung.py` | `ANLEITUNG_VALIDIERUNG.md` |
| Paper Trading (MT5) | `paper_trading_mt5.py`, `test_paper_trading.py` | `ANLEITUNG_PAPER_TRADING.md` |
| Gold-Signale | `signale.py`, `signale_validieren.py`, `test_signale.py` | `ANLEITUNG_SIGNALE.md` |

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest
```

Laeufe erzeugen lokale Dateien (Protokolle, Berichte, `holdout_tresor.json`,
`NOTAUS.txt` ...). Die stehen in `.gitignore` und kommen nicht ins Repo.
Zugangsdaten (MT5-Login, API-Schluessel) gehoeren nie in eine Datei hier.
