# LocalCompanion

Compañero virtual de escritorio local-first para Windows 11. El alcance y la arquitectura están en [Plan/LocalCompanion_Plan_Maestro.md](Plan/LocalCompanion_Plan_Maestro.md).

Estado: chat de texto, personalidad, avatar PNG, voz, observación de pantalla, memoria e iniciativa. La observación y la iniciativa vienen desactivadas. La conversación real requiere el servidor descrito en [server/README.md](server/README.md). El modelo se descarga con `server\install-llm.bat`. Si el servidor no está en marcha, la ventana muestra el LLM como desconectado y la aplicación sigue abierta. Las voces se instalan desde el diálogo "Voz". tiny-voca-es, además, necesita eSpeak NG 1.52.0 en el PATH. El micrófono viene desactivado; al activarlo por primera vez se descarga el modelo de transcripción a `models/stt`.

La guía de uso está en [docs/usuario.md](docs/usuario.md). El consumo medido está en [docs/rendimiento.md](docs/rendimiento.md).

## Requisitos

- Windows 11
- Python 3.12 o superior
- [uv](https://docs.astral.sh/uv/)

## Instalar

```powershell
uv sync
```

## Ejecutar

Desde la raíz del repositorio:

```powershell
$env:LOCALCOMPANION_LLM_API_KEY = "la-misma-clave-del-servidor"
uv run python main.py
```

También puedes generar el lanzador y abrirlo con doble clic. Abre una terminal para el modelo y otra para la aplicación:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build-launcher.ps1
```

La primera vez pide la clave y la guarda en `data/llm_api_key.txt`, que no entra en Git. «Apagar todo» en la ventana cierra la aplicación y esas dos terminales. Cerrar solo la ventana de chat detiene la aplicación y deja el servidor en marcha.

Los mensajes de nivel INFO o superior salen por consola. El registro de depuración completo se escribe en `logs/localcompanion.log`.

## Probar y revisar

```powershell
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

## Configuración

`config/settings.yaml` y `config/AIRI_SYSTEM_PROMPT.MD`. El prompt de personalidad es ese archivo. Si falta, se usa `config/personality.yaml`. Si un archivo de configuración falta o una sección no es válida, la aplicación avisa en el log y usa valores por defecto seguros. Un archivo ilegible se aparta como `.bak`. La voz activa, la velocidad, el volumen y el silencio elegidos en la aplicación se guardan en `data/voice_state.json`. La observación y sus exclusiones se guardan en `data/perception_state.json`. La iniciativa elegida en la ventana se guarda en `data/behavior_state.json`. Los mensajes y recuerdos viven en `data/localcompanion.sqlite3`. Las copias quedan en `data/backups`.

## Carpeta ejecutable

Solo para uso personal, porque Piper es GPL-3.0-or-later:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build.ps1
```
