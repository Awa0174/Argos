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

## Umzug auf einen neuen Rechner: das Gedächtnis mitnehmen

Das Programm merkt sich einiges in Dateien, die **nicht** auf GitHub liegen. Wer auf einem neuen Rechner nur das Repo von GitHub holt, fängt deshalb mit leerem Gedächtnis an. Dann sind alle Sperren aus der Schlussprüfung vergessen, und eine durchgefallene Regel könnte wieder freigegeben werden. Auch die gezählten Versuche wären weg, und Prüfung 5 wäre zu leicht.

**Am einfachsten:** Kopiere den ganzen Ordner `trading_ki` vom alten Rechner, zum Beispiel mit einem USB-Stick. Den Unterordner `.venv` kannst du weglassen, der wird neu angelegt. Dann ist alles dabei.

Wenn du nur einzelne Dateien mitnimmst, dann **vor dem ersten Lauf** mindestens diese:

| Datei | Was darin steht |
|---|---|
| `holdout_tresor.json` | jeder Blick in den Holdout (die Sperre „nur einmal“) |
| `regeln_freigabe.json` | welche Regeln handeln dürfen und welche gesperrt sind |
| `versuchsbuch.json` und `versuchsbuch_sicherung.json` | jede Variante, die je getestet wurde (daraus entsteht die Hürde von Prüfung 5) |
| `pruefung5_stand.json` | wie hoch die Hürde von Prüfung 5 schon einmal war |

Für das Paper Trading kommen dazu: `paper_zustand.json`, `paper_protokoll.csv`, `paper_konto.csv`, `regeln_stimmen.csv`, `vorhersagen.csv`, `paper_auftraege.jsonl` und `abendberichte.jsonl`. Ohne sie fehlt nur der bisherige Verlauf.

Wer alte Prüfläufe später nachrechnen will, nimmt `laufzettel.jsonl` und den Ordner `kurse_archiv` mit. Ohne sie geht nichts kaputt, nur lassen sich die Läufe vom alten Rechner nicht mehr genau nachrechnen. Dasselbe gilt für die Studien mit `laufzettel_studien.jsonl`. Diese Datei zählt außerdem die Versuche einer Studie. Fehlt sie, findet die Trend-Korb-Studie ihren ersten Lauf nur noch über seine Zahlen in `referenz/ergebnisse/` (sie liegen im Repo).

**Wichtig, falls es sie gibt:** `NOTAUS.txt` und `KAUFSPERRE.txt`. `NOTAUS.txt` ist der Notaus: Solange sie im Ordner liegt, sendet das Paper Trading nichts an den Broker, kein Kauf, kein Verkauf, kein Stop. Diese Datei legst nur du selbst an. `KAUFSPERRE.txt` sperrt nur neue Käufe. Das Programm legt sie seit dem 22.11.2026 selbst an, nach drei technischen Fehlern in Folge oder nach einem Alarm des Verfalls-Checks. Eine Serie von Orderfehlern sperrt ebenfalls nur neue Käufe und steht in `paper_zustand.json`. Bleibt eine der Dateien auf dem alten Rechner zurück, ist die Sperre auf dem neuen Rechner aufgehoben, ohne dass du das entschieden hast. Nimm sie also mit und lösche sie erst, wenn du den Grund kennst.

Deine Schlüssel stehen in `schluessel.env`. Diese Datei bitte nur mit dem USB-Stick übertragen, nie per E-Mail oder Chat.

Nicht jede Datei gibt es schon. Was auf dem alten Rechner fehlt, musst du nicht mitnehmen.

**Das Programm warnt dich:** Solange im Ordner die Freigabe-Liste `regeln_freigabe.json` fehlt, gab es dort noch keinen Gesamt-Lauf. Dann steht bei `python regeln_pruefen.py` am Anfang und am Ende des Berichts eine Warnung mit „ACHTUNG“. Sie nennt auch, welche der anderen Dateien fehlen. Beim allerersten Gesamt-Lauf überhaupt ist das normal. Nach einem Umzug heißt es: erst die Dateien kopieren, dann noch einmal starten.

Die Warnung bleibt, bis der erste Gesamt-Lauf die Liste geschrieben hat. Ein Teil-Lauf mit `--nur` schreibt keine Liste, die Warnung steht also auch in jedem Teil-Lauf davor. Ein Teil-Lauf legt aber schon ein neues Versuchsbuch an. Das ersetzt das Buch vom alten Rechner nicht.

Ehrlich dazu: Liegt die Freigabe-Liste da, kommt diese Warnung nicht mehr, auch wenn eine andere Datei fehlt. Das merkt das Programm an anderer Stelle:

- Fehlt nur das Versuchsbuch samt seiner Sicherung, sperrt das alle Freigaben, bis die fehlenden Varianten wieder da sind.
- Fehlt der Tresor, steht eine Sperre aus der Schlussprüfung noch in der Freigabe-Liste. Der Holdout bleibt dann für alle anderen Regeln zu, bis der Gesamt-Lauf den Eintrag nachgebaut hat.
- Fehlen Versuchsbuch und `pruefung5_stand.json` beide, steht im Bericht nur ein Hinweis, und nichts wird gesperrt. Die Zählung für Prüfung 5 beginnt dann neu. Erhalten bleibt nur der bisherige Höchstwert der Hürde, weil er auch in der Freigabe-Liste steht.

## Rückgängig machen

- MetaTrader5-Paket entfernen: `pip uninstall MetaTrader5`
- FRED-Schlüssel entfernen: `[Environment]::SetEnvironmentVariable("FRED_API_KEY", $null, "User")`
- MT5-Programm: Windows-Einstellungen → Apps → deinstallieren
