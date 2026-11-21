# Build reset-ld.exe (single-file, windowed) from the committed spec.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { Write-Error "pip install failed"; exit $LASTEXITCODE }
python -m PyInstaller --noconfirm --clean reset-ld.spec
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller build failed"; exit $LASTEXITCODE }
Write-Host "Built dist/reset-ld.exe"
