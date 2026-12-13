$ErrorActionPreference = "Stop"
$toolsDir = $PSScriptRoot
python -m pip install -r (Join-Path $toolsDir "requirements.txt") pyinstaller
Push-Location $toolsDir
try {
    python -m PyInstaller --noconfirm --clean --onefile --windowed --name FairFPSCheatSimulatorProxyV2-CursorFix cheat_simulator.py
}
finally {
    Pop-Location
}
Write-Host "Executable created at: $(Join-Path $toolsDir 'dist\FairFPSCheatSimulatorProxyV2-CursorFix.exe')"
