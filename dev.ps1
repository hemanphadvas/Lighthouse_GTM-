$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python dev.py
exit $LASTEXITCODE
