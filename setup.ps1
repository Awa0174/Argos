# Einrichtung der Trading-KI-Umgebung (Windows, PowerShell)
# Start im Ordner trading_ki:  powershell -ExecutionPolicy Bypass -File .\setup.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# 1) Python pruefen, sonst per winget installieren
$py = Get-Command py -ErrorAction SilentlyContinue
if (-not $py) {
    Write-Host "Python fehlt - installiere Python 3.13 ueber winget ..."
    winget install -e --id Python.Python.3.13 --accept-source-agreements --accept-package-agreements
    Write-Host "Bitte PowerShell neu oeffnen und setup.ps1 noch einmal starten."
    exit 0
}
py -3 --version

# 2) Virtuelle Umgebung (.venv) anlegen
if (-not (Test-Path ".venv")) { py -3 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3) VS-Code-Erweiterungen
if (Get-Command code -ErrorAction SilentlyContinue) {
    code --install-extension ms-python.python
    code --install-extension ms-toolsai.jupyter
}

# 4) Test mit echten Daten
.\.venv\Scripts\python.exe erster_backtest.py
