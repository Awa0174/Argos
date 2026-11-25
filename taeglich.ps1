# Argos: taeglicher Paper-Trading-Lauf (wird von der Windows-Aufgabenplanung gestartet)
# MT5 muss offen und mit dem DEMOkonto eingeloggt sein, "Algo Trading" eingeschaltet.
Set-Location -LiteralPath $PSScriptRoot -ErrorAction Stop
& ".\.venv\Scripts\python.exe" paper_trading_mt5.py --handeln *>> "laeufe_protokoll.txt"

exit $LASTEXITCODE
