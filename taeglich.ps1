# Argos: taeglicher Paper-Trading-Lauf (wird von der Windows-Aufgabenplanung gestartet)
# MT5 muss offen und mit dem DEMOkonto eingeloggt sein, "Algo Trading" eingeschaltet.
Set-Location -LiteralPath $PSScriptRoot -ErrorAction Stop
& ".\.venv\Scripts\python.exe" paper_trading_mt5.py --handeln *>> "laeufe_protokoll.txt"
$code = $LASTEXITCODE

# Danach die Daten fuer die Oberflaeche (127.0.0.1:8050) sammeln. Nur lesen, kein Handel.
# Ein Fehler hier aendert den Rueckgabewert des Laufs nicht.
& ".\.venv\Scripts\python.exe" oberflaeche_daten.py *>> "laeufe_protokoll.txt"

exit $code
