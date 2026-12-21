@echo off
setlocal EnableExtensions
chcp 65001 >nul

rem Descarga el GGUF de chat solo cuando el usuario ejecuta este archivo.
rem No arranca llama-server y no detiene otros procesos.

set "REPO_ROOT=%~dp0.."
for %%I in ("%REPO_ROOT%") do set "REPO_ROOT=%%~fI"
set "DEST_DIR=%REPO_ROOT%\models\llm"
set "DEST_FILE=%DEST_DIR%\gemma-4-E4B_q4_0-it.gguf"
set "PART_FILE=%DEST_FILE%.part"
set "MODEL_URL=https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf/resolve/main/gemma-4-E4B_q4_0-it.gguf"

echo LocalCompanion - instalacion del modelo
echo.
echo Modelo: Gemma 4 E4B instruction-tuned, GGUF QAT Q4_0
echo Origen: https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf
echo Archivo: gemma-4-E4B_q4_0-it.gguf ^(5.15 GB^)
echo Licencia de la ficha: Apache 2.0
echo Licencia de Gemma 4: https://ai.google.dev/gemma/docs/gemma_4_license
echo No se descarga el proyector multimodal.
echo.

if exist "%DEST_FILE%" (
    for %%I in ("%DEST_FILE%") do set "EXISTING_SIZE=%%~zI"
    if not "%EXISTING_SIZE%"=="0" (
        echo El modelo ya esta descargado.
        goto :done
    )
)

where curl.exe >nul 2>&1
if errorlevel 1 (
    echo No se encontro curl.exe. Windows 11 lo incluye; no se puede descargar.
    exit /b 1
)

if not exist "%DEST_DIR%" mkdir "%DEST_DIR%"
if exist "%PART_FILE%" del /f /q "%PART_FILE%"

echo Descargando a:
echo   %PART_FILE%
echo.

curl.exe -L --fail --retry 3 --retry-delay 2 -o "%PART_FILE%" "%MODEL_URL%"
if errorlevel 1 (
    echo.
    echo La descarga fallo. No se dejo un GGUF incompleto como modelo.
    if exist "%PART_FILE%" del /f /q "%PART_FILE%"
    exit /b 1
)

if not exist "%PART_FILE%" (
    echo La descarga no creo el archivo temporal.
    exit /b 1
)

for %%I in ("%PART_FILE%") do set "PART_SIZE=%%~zI"
if "%PART_SIZE%"=="0" (
    echo La descarga quedo vacia.
    del /f /q "%PART_FILE%"
    exit /b 1
)

rem Un GGUF real empieza por los bytes GGUF. Una pagina de error no.
set "MAGIC="
for /f "usebackq delims=" %%I in (`powershell -NoProfile -Command "$fs = [System.IO.File]::OpenRead($env:PART_FILE); $b = New-Object byte[] 4; [void]$fs.Read($b, 0, 4); $fs.Dispose(); [System.Text.Encoding]::ASCII.GetString($b)"`) do set "MAGIC=%%I"
if /i not "%MAGIC%"=="GGUF" (
    echo El archivo descargado no es un GGUF. Se descarta.
    del /f /q "%PART_FILE%"
    exit /b 1
)

move /y "%PART_FILE%" "%DEST_FILE%" >nul
if errorlevel 1 (
    echo No se pudo guardar el modelo en %DEST_FILE%
    exit /b 1
)

:done
echo.
echo Modelo listo:
echo   %DEST_FILE%
echo.
echo Antes de arrancar el servidor, en la misma consola:
echo   set LOCALCOMPANION_MODEL=%DEST_FILE%
echo   set LOCALCOMPANION_LLM_API_KEY=elige-una-clave-local
echo.
echo La clave no se guarda en el repositorio. Usa la misma en la aplicacion.
echo Luego:
echo   powershell -ExecutionPolicy Bypass -File server\start-llm.ps1
echo.
exit /b 0
