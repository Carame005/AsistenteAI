@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul

rem Descarga el GGUF Q6_K de chat solo cuando el usuario ejecuta este archivo.
rem No arranca llama-server y no detiene otros procesos.

set "REPO_ROOT=%~dp0.."
for %%I in ("%REPO_ROOT%") do set "REPO_ROOT=%%~fI"
set "DEST_DIR=%REPO_ROOT%\models\llm"
set "DEST_FILE=%DEST_DIR%\google_gemma-4-E4B-it-Q6_K.gguf"
set "PART_FILE=%DEST_FILE%.part"
set "MODEL_URL=https://huggingface.co/bartowski/google_gemma-4-E4B-it-GGUF/resolve/main/google_gemma-4-E4B-it-Q6_K.gguf"
set "MMPROJ_FILE=%DEST_DIR%\gemma-4-E4B-it-mmproj.gguf"
set "MMPROJ_PART=%MMPROJ_FILE%.part"
set "MMPROJ_URL=https://huggingface.co/ggml-org/gemma-4-E4B-it-GGUF/resolve/main/mmproj-gemma-4-E4B-it-BF16.gguf"

echo LocalCompanion - instalacion del modelo (Q6_K)
echo.
echo Modelo: Gemma 4 E4B instruction-tuned, GGUF Q6_K
echo Origen: https://huggingface.co/bartowski/google_gemma-4-E4B-it-GGUF
echo Archivo: google_gemma-4-E4B-it-Q6_K.gguf ^(6.33 GB^)
echo Proyector de vision: mmproj-gemma-4-E4B-it-BF16.gguf ^(991 MB, se guarda como gemma-4-E4B-it-mmproj.gguf^)
echo Licencia: Apache 2.0
echo Licencia de Gemma 4: https://ai.google.dev/gemma/docs/gemma_4_license
echo.

if exist "%DEST_FILE%" (
    for %%I in ("%DEST_FILE%") do set "EXISTING_SIZE=%%~zI"
    if not "!EXISTING_SIZE!"=="0" (
        echo El modelo Q6_K ya esta descargado.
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
where curl.exe >nul 2>&1
if errorlevel 1 (
    echo No se encontro curl.exe. Windows 11 lo incluye; no se puede descargar.
    exit /b 1
)
if not exist "%DEST_DIR%" mkdir "%DEST_DIR%"

if exist "%MMPROJ_FILE%" (
    for %%I in ("%MMPROJ_FILE%") do set "MMPROJ_SIZE=%%~zI"
    if not "!MMPROJ_SIZE!"=="0" (
        echo El proyector de vision ya esta descargado.
        goto :mmproj_done
    )
)

if exist "%MMPROJ_PART%" del /f /q "%MMPROJ_PART%"

echo Descargando el proyector de vision a:
echo   %MMPROJ_PART%
echo.

curl.exe -L --fail --retry 3 --retry-delay 2 -o "%MMPROJ_PART%" "%MMPROJ_URL%"
if errorlevel 1 (
    echo.
    echo La descarga del proyector fallo. El modelo de chat sigue disponible sin vision.
    if exist "%MMPROJ_PART%" del /f /q "%MMPROJ_PART%"
    exit /b 1
)

set "MMPROJ_MAGIC="
for /f "usebackq delims=" %%I in (`powershell -NoProfile -Command "$fs = [System.IO.File]::OpenRead($env:MMPROJ_PART); $b = New-Object byte[] 4; [void]$fs.Read($b, 0, 4); $fs.Dispose(); [System.Text.Encoding]::ASCII.GetString($b)"`) do set "MMPROJ_MAGIC=%%I"
if /i not "%MMPROJ_MAGIC%"=="GGUF" (
    echo El proyector descargado no es un GGUF. Se descarta.
    del /f /q "%MMPROJ_PART%"
    exit /b 1
)

move /y "%MMPROJ_PART%" "%MMPROJ_FILE%" >nul
if errorlevel 1 (
    echo No se pudo guardar el proyector en %MMPROJ_FILE%
    exit /b 1
)

:mmproj_done
echo.
echo Modelo listo:
echo   %DEST_FILE%
echo   %MMPROJ_FILE%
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
