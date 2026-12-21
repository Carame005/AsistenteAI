# Genera una carpeta ejecutable para uso personal.
# Piper (piper-tts) es GPL-3.0-or-later. No redistribuir este paquete.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

uv run pyinstaller --noconfirm --distpath dist --workpath build packaging/localcompanion.spec

$target = Join-Path $root "dist\LocalCompanion"
foreach ($name in @("config", "assets")) {
    $source = Join-Path $root $name
    $destination = Join-Path $target $name
    if (Test-Path $destination) {
        Remove-Item -Recurse -Force $destination
    }
    Copy-Item -Recurse $source $destination
}
foreach ($name in @("data", "voices", "models", "logs")) {
    New-Item -ItemType Directory -Force -Path (Join-Path $target $name) | Out-Null
}

Write-Host "Paquete listo en $target"
Write-Host "Uso personal. Piper es GPL-3.0-or-later; no redistribuir."
