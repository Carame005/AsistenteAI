# Arranca una instancia propia de llama-server para LocalCompanion.
# Reutiliza en solo lectura los binarios y el GGUF indicados; no escribe en AIChat
# ni detiene procesos ajenos.

[CmdletBinding()]
param(
    [string]$LlamaDir = $(if ($env:LOCALCOMPANION_LLAMA_DIR) { $env:LOCALCOMPANION_LLAMA_DIR } else { "D:\ProyectosPersonales\AIChat\server" }),
    [string]$ModelPath = $env:LOCALCOMPANION_MODEL,
    [string]$ListenHost = $(if ($env:LOCALCOMPANION_LLM_HOST) { $env:LOCALCOMPANION_LLM_HOST } else { "127.0.0.1" }),
    [int]$Port = $(if ($env:LOCALCOMPANION_LLM_PORT) { [int]$env:LOCALCOMPANION_LLM_PORT } else { 8090 }),
    [int]$ContextSize = 8192,
    [int]$Parallel = 1,
    [string]$GpuLayers = $(if ($env:LOCALCOMPANION_GPU_LAYERS) { $env:LOCALCOMPANION_GPU_LAYERS } else { "auto" }),
    [string]$ApiKey = $env:LOCALCOMPANION_LLM_API_KEY,
    [string]$MmprojPath = $env:LOCALCOMPANION_MMPROJ
)

$ErrorActionPreference = "Stop"
$Host.UI.RawUI.WindowTitle = "LocalCompanion LLM"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$ServerExe = Join-Path $LlamaDir "llama-server.exe"
$LogDir = Join-Path $RepoRoot "logs\llm"
$LogFile = Join-Path $LogDir "llama-server.log"

function Test-PortListening([int]$CheckPort) {
    $match = netstat -ano | Select-String -Pattern (":$CheckPort\s+.*LISTENING")
    return [bool]$match
}

if (-not (Test-Path -LiteralPath $ServerExe)) {
    Write-Error "No se encontro llama-server.exe en: $ServerExe"
    exit 1
}

if ([string]::IsNullOrWhiteSpace($ModelPath)) {
    Write-Error "Falta el modelo. Define LOCALCOMPANION_MODEL con la ruta al archivo GGUF."
    exit 1
}

if (-not (Test-Path -LiteralPath $ModelPath)) {
    Write-Error "No existe el modelo: $ModelPath"
    exit 1
}

if ([string]::IsNullOrWhiteSpace($ApiKey)) {
    Write-Error "Falta LOCALCOMPANION_LLM_API_KEY. La clave no se guarda en el repositorio."
    exit 1
}

if (Test-PortListening $Port) {
    Write-Error "El puerto $Port ya esta en uso. LocalCompanion no detiene procesos ajenos."
    exit 1
}

if (Test-PortListening 8081) {
    Write-Warning "AIChat parece estar escuchando en el puerto 8081. Con 12 GB de VRAM no caben dos modelos de 12B a la vez."
}

if ([string]::IsNullOrWhiteSpace($MmprojPath)) {
    $MmprojPath = Join-Path (Split-Path -Parent $ModelPath) "gemma-4-E4B-it-mmproj.gguf"
}
$VisionReady = Test-Path -LiteralPath $MmprojPath
if (-not $VisionReady) {
    Write-Warning "No se encontro el proyector de vision en $MmprojPath. El servidor arranca sin vision."
}

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

Write-Host "LocalCompanion llama-server"
Write-Host "  Binarios (solo lectura): $LlamaDir"
Write-Host "  Modelo: $ModelPath"
if ($VisionReady) {
    Write-Host "  Vision: activa ($MmprojPath)"
} else {
    Write-Host "  Vision: desactivada"
}
Write-Host "  Escucha: http://${ListenHost}:$Port"
Write-Host "  Log: $LogFile"

$arguments = @(
    "-m", $ModelPath,
    "--host", $ListenHost,
    "--port", "$Port",
    "-c", "$ContextSize",
    "-np", "$Parallel",
    "-ngl", $GpuLayers,
    "--jinja",
    "--reasoning", "off",
    "--cache-type-k", "q8_0",
    "--cache-type-v", "q8_0",
    "-fa", "on",
    "--api-key", $ApiKey,
    "--log-file", $LogFile,
    "--log-timestamps"
)
if ($VisionReady) {
    $arguments += @("--mmproj", $MmprojPath)
    if ($GpuLayers -eq "0") {
        $arguments += "--no-mmproj-offload"
    }
}

Push-Location $LlamaDir
try {
    & $ServerExe @arguments
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
