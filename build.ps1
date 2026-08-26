# Builds the encrypted payload from src/fivem_prop_tool.py, then packages
# it into dist\FiveMPropPackager.exe via PyInstaller. See README.md.
$ErrorActionPreference = "Stop"

python tools\build_payload.py

$payloadPath = (Resolve-Path "build\payload.bin").Path
$versionInfoPath = (Resolve-Path "tools\version_info.txt").Path

python -m PyInstaller --noconfirm --onefile --windowed --name "FiveMPropPackager" `
  --collect-data ttkbootstrap `
  --hidden-import tkinter `
  --hidden-import ttkbootstrap `
  --hidden-import ttkbootstrap.dialogs `
  --hidden-import tkinterdnd2 `
  --hidden-import pywinauto `
  --add-data "$payloadPath;." `
  --version-file "$versionInfoPath" `
  --distpath ".\dist" --workpath ".\build" --specpath ".\build" `
  src\_launcher.py

Write-Output "Build complete: dist\FiveMPropPackager.exe"
