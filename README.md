# Airi

Airi es la asistente virtual de LocalCompanion. Vive en el escritorio de Windows 11, conversa por texto y por voz, y muestra un avatar con sus reacciones. El modelo, la memoria y la pantalla se quedan en el equipo.

<p>
  <img src="assets/expressions/happy.png" width="140" alt="Airi contenta">
  <img src="assets/expressions/happy_talking.png" width="140" alt="Airi contenta, hablando">
  <img src="assets/expressions/angry.png" width="140" alt="Airi enfadada">
  <img src="assets/expressions/angry_talking.png" width="140" alt="Airi enfadada, hablando">
</p>
<p>
  <img src="assets/expressions/embarrassed.png" width="140" alt="Airi avergonzada">
  <img src="assets/expressions/embarrassed_talking.png" width="140" alt="Airi avergonzada, hablando">
  <img src="assets/expressions/sad.png" width="140" alt="Airi triste">
  <img src="assets/expressions/sad_talking.png" width="140" alt="Airi triste, hablando">
</p>
<p>
  <img src="assets/expressions/smug.png" width="140" alt="Airi presumida">
  <img src="assets/expressions/smug_talking.png" width="140" alt="Airi presumida, hablando">
  <img src="assets/expressions/mischievous.png" width="140" alt="Airi traviesa">
  <img src="assets/expressions/mischievous_talking.png" width="140" alt="Airi traviesa, hablando">
</p>

Habla en un tono coloquial y juguetón. Puede ser sarcástica, y también curiosa. No insulta. El carácter está en `config/AIRI_SYSTEM_PROMPT.MD`.

## Qué hace

- Chat de texto con el modelo local. Si el servidor no está en marcha, la ventana sigue abierta y marca el LLM como desconectado.
- Avatar PNG encima del escritorio. Cambia de expresión y mueve la boca mientras habla.
- Voz de salida con Piper o tiny-voca-es. Las voces se instalan desde el botón Voz. tiny-voca-es necesita eSpeak NG 1.52.0.
- Micrófono, apagado al principio. Se puede pulsar para hablar o dejar la escucha continua.
- Observación de pantalla e iniciativa, las dos apagadas por defecto. Airi puede comentar lo que hay delante cuando se activan.
- Memoria local. Los recuerdos se ven y se editan en la ventana Memoria.
- Texto en Discord, solo con un bot oficial y solo si ya hay token. El avatar no se muestra en Discord: la API oficial no lo permite. La voz de Discord no está activa.

La guía de uso está en [docs/usuario.md](docs/usuario.md). El consumo medido está en [docs/rendimiento.md](docs/rendimiento.md). El alcance y la arquitectura están en [Plan/LocalCompanion_Plan_Maestro.md](Plan/LocalCompanion_Plan_Maestro.md).

## Requisitos

- Windows 11
- Python 3.12 o superior
- [uv](https://docs.astral.sh/uv/)
- El servidor del modelo, descrito en [server/README.md](server/README.md)

## Modelo

Gemma 4 E4B. Hay tres cuantizaciones. Más calidad usa más memoria:

| Opción | Instalador | Archivo |
|---|---|---|
| Q4_0, por defecto | `server\install-llm.bat` | `models\llm\gemma-4-E4B_q4_0-it.gguf` |
| Q6_K | `server\install-llm-q6.bat` | `models\llm\google_gemma-4-E4B-it-Q6_K.gguf` |
| Q8_0 | `server\install-llm-q8.bat` | `models\llm\gemma-4-E4B-it-Q8_0.gguf` |

En la ventana de chat, el selector Modelo cambia entre las que estén descargadas. La elección se guarda en `data/model_choice.json` y el servidor se reinicia en esa misma sesión. El lanzador usa esa elección, salvo que `LOCALCOMPANION_MODEL` esté definida.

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

`config/settings.yaml` y `config/AIRI_SYSTEM_PROMPT.MD`. El prompt de personalidad es ese archivo. Si falta, se usa `config/personality.yaml`. Si un archivo de configuración falta o una sección no es válida, la aplicación avisa en el log y usa valores por defecto seguros. Un archivo ilegible se aparta como `.bak`. La voz activa, la velocidad, el volumen y el silencio elegidos en la aplicación se guardan en `data/voice_state.json`. La observación y sus exclusiones se guardan en `data/perception_state.json`. La iniciativa elegida en la ventana se guarda en `data/behavior_state.json`. El modelo elegido se guarda en `data/model_choice.json`. Los mensajes y recuerdos viven en `data/localcompanion.sqlite3`. Las copias quedan en `data/backups`.

## Carpeta ejecutable

Solo para uso personal, porque Piper es GPL-3.0-or-later:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build.ps1
```
