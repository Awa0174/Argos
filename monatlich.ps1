# Argos: Regeln neu pruefen (einmal im Monat, schreibt regeln_freigabe.json neu)
Set-Location -LiteralPath $PSScriptRoot -ErrorAction Stop
& ".\.venv\Scripts\python.exe" regeln_pruefen.py *>> "laeufe_protokoll.txt"

exit $LASTEXITCODE
