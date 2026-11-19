# Trading-KI auf dem Laptop fertig einrichten

Stand 18.11.2026. Geprüft im Ordner `C:\Users\HP\Documents\trading_ki`:

| Teil | Status |
|---|---|
| Alle Python-Dateien und Anleitungen (Backtest, Risiko, Validierung, Signale, Paper Trading, Makro) | ✅ schon da, identisch mit dem Projektordner |
| Python 3.13 und `.venv` mit pandas, numpy, yfinance, scikit-learn, jupyter | ✅ schon da |
| Python-Paket `MetaTrader5` | ❌ fehlt (Schritt 2) |
| MetaTrader-5-Programm | ❌ unter `C:\Program Files` nicht gefunden (Schritt 3) |
| FRED-Schlüssel | ❓ konnte ich nicht prüfen (Schritt 4) |

Alle Befehle kommen in **PowerShell**. So öffnest du sie im richtigen Ordner:
Explorer → `Dokumente\trading_ki` öffnen → oben in die Adresszeile `powershell` tippen → Enter.

## Schritt 1: Umgebung aktivieren und kurz testen

```powershell
.\.venv\Scripts\Activate.ps1
python --version                 # erwartet: Python 3.13.x
python erster_backtest.py        # lädt echte Kurse und zeigt Kennzahlen
python -m unittest test_risiko.py test_signale.py test_validierung.py
```

Am Ende der Tests muss `OK` stehen. Vor der Zeile steht jetzt `(.venv)`, das heißt: die richtige Umgebung ist aktiv.
Falls `Activate.ps1` mit „Ausführung von Skripts ist deaktiviert“ abbricht, einmal ausführen:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` und mit `J` bestätigen.

## Schritt 2: MetaTrader5-Paket installieren

```powershell
pip install MetaTrader5
python -c "import MetaTrader5 as mt5; print(mt5.__version__)"
```

Test: Es erscheint eine Versionsnummer. Bei einer roten Fehlermeldung schick mir den Text.

## Schritt 3: MetaTrader 5 von Vantage installieren und anmelden

1. Im **Vantage-Kundenportal** einloggen und dort den Download „MetaTrader 5 für Windows“ nehmen. Dann ist der Vantage-Server schon eingetragen.
2. Installieren und starten.
3. **Datei → Bei Handelskonto anmelden**: Login, Passwort und Server deines **Demokontos** eintragen (stehen im Kundenportal), Haken bei „Passwort speichern“.
   Diese Daten gibst du nur in MT5 ein, niemals in den Code oder den Chat.
4. Unten rechts darf nicht „Keine Verbindung“ stehen, im Navigator muss beim Konto „Demo“ stehen.
5. **Extras → Optionen → Expert Advisors** → Haken bei „Algorithmischen Handel erlauben“. Oben den Knopf **Algo Trading** grün schalten.

Test (MT5 muss offen sein):

```powershell
python paper_trading_mt5.py --symbole 500     # sucht Symbole mit "500", z. B. US500
python paper_trading_mt5.py                   # Trockenlauf, es wird nichts gesendet
```

Den Trockenlauf bitte an Claude schicken, bevor du `--handeln` benutzt. Wie es weitergeht, steht in `ANLEITUNG_PAPER_TRADING.md`.

## Schritt 4: FRED-Schlüssel setzen (für die Makro-Daten)

1. Kostenlos anlegen auf fred.stlouisfed.org → Konto → „API Keys“.
2. In PowerShell (Schlüssel einsetzen):

```powershell
setx FRED_API_KEY "dein_schluessel"
```

3. PowerShell **schließen und neu öffnen** (setx wirkt erst in neuen Fenstern), dann testen:

```powershell
echo $env:FRED_API_KEY          # zeigt den Schlüssel
.\.venv\Scripts\Activate.ps1
python -m unittest test_makro.py
python makro_starten.py
```

## Rückgängig machen

- MetaTrader5-Paket entfernen: `pip uninstall MetaTrader5`
- FRED-Schlüssel entfernen: `[Environment]::SetEnvironmentVariable("FRED_API_KEY", $null, "User")`
- MT5-Programm: Windows-Einstellungen → Apps → deinstallieren
