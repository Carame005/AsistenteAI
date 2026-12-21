# Genera LocalCompanion-Arrancar.exe en la raíz del repositorio.
# El exe solo abre las dos terminales. No incluye el modelo ni la clave.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

uv run pyinstaller --noconfirm --distpath $root --workpath build/launcher packaging/launcher.spec

Write-Host "Lanzador listo en $(Join-Path $root 'LocalCompanion-Arrancar.exe')"
