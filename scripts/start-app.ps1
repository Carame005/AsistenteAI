# Abre LocalCompanion en esta consola. El lanzador la cierra con Apagar todo.

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot
$Host.UI.RawUI.WindowTitle = "LocalCompanion app"

uv run python main.py
$code = $LASTEXITCODE
if ($code -ne 0) {
    Write-Host "La aplicación terminó con código $code."
    Read-Host "Pulsa Enter para cerrar"
}
exit $code
