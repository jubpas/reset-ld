# Build reset-ld.exe (single-file, windowed) from the committed spec.
$ErrorActionPreference = "Stop"
python -m pip install -r requirements-dev.txt
python -m PyInstaller --noconfirm --clean reset-ld.spec
Write-Host "Built dist/reset-ld.exe"
