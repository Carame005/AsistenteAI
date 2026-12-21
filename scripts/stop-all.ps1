# Cierra las consolas que abrió el lanzador. No toca otros procesos.

[CmdletBinding()]
param(
    [int]$AppPid = 0,
    [int]$WaitSeconds = 12
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$SessionPath = Join-Path $RepoRoot "data\launch_session.json"

function Stop-Tree([int]$ProcessId) {
    if ($ProcessId -le 0) {
        return
    }
    $existing = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if ($null -eq $existing) {
        return
    }
    & taskkill.exe /PID $ProcessId /T /F | Out-Null
}

if (-not (Test-Path -LiteralPath $SessionPath)) {
    exit 0
}

$session = Get-Content -LiteralPath $SessionPath -Raw | ConvertFrom-Json
Stop-Tree ([int]$session.llm_console_pid)

$deadline = (Get-Date).AddSeconds($WaitSeconds)
while ($AppPid -gt 0 -and (Get-Date) -lt $deadline) {
    if ($null -eq (Get-Process -Id $AppPid -ErrorAction SilentlyContinue)) {
        break
    }
    Start-Sleep -Milliseconds 250
}

Stop-Tree ([int]$session.app_console_pid)
if (Test-Path -LiteralPath $SessionPath) {
    Remove-Item -LiteralPath $SessionPath -Force
}
