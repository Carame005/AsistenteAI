# Servidor LLM de LocalCompanion

Instancia propia de `llama-server`, separada de AIChat: puerto `8090`, host `127.0.0.1`, logs en `logs/llm/` y API key propia.

Los binarios de llama.cpp se leen desde `D:\ProyectosPersonales\AIChat\server` (o `LOCALCOMPANION_LLAMA_DIR`). El script no escribe en esa carpeta ni detiene otros procesos.

## Modelo

El modelo de chat es Gemma 4 E4B instruction-tuned, en el GGUF oficial de Google con QAT Q4_0:

- Repositorio: https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf
- Archivo: `gemma-4-E4B_q4_0-it.gguf` (5.15 GB)
- Licencia de la ficha: Apache 2.0. Texto de Gemma 4: https://ai.google.dev/gemma/docs/gemma_4_license

El repositorio base https://huggingface.co/google/gemma-4-E4B es safetensors y no lo carga `llama-server`. El mismo repositorio del GGUF incluye el proyector de visión `gemma-4-E4B-it-mmproj.gguf` (991 MB).

Desde la raíz del repositorio, la descarga solo ocurre al ejecutar:

```bat
server\install-llm.bat
```

El archivo queda en `models\llm\gemma-4-E4B_q4_0-it.gguf`, y el proyector en `models\llm\gemma-4-E4B-it-mmproj.gguf`. Esa carpeta no entra en Git. El `.bat` no arranca el servidor. Si el proyector no está, `start-llm.ps1` arranca sin visión. `LOCALCOMPANION_MMPROJ` puede apuntar a otro archivo.

```powershell
$env:LOCALCOMPANION_MODEL = "D:\ProyectosPersonales\AsistenteAI\models\llm\gemma-4-E4B_q4_0-it.gguf"
$env:LOCALCOMPANION_LLM_API_KEY = "elige-una-clave-local"
```

La misma clave debe estar disponible para la aplicación en `LOCALCOMPANION_LLM_API_KEY`. No la guardes en `config/settings.yaml`.

## Arrancar

Para abrir el servidor y la aplicación juntos, usa `LocalCompanion-Arrancar.exe` (se genera con `scripts/build-launcher.ps1`). «Apagar todo» en la aplicación cierra las dos terminales.

Solo el servidor, desde la raíz del repositorio:

```powershell
powershell -ExecutionPolicy Bypass -File server\start-llm.ps1
```

El servidor arranca con `--reasoning off`, para que Gemma no gaste la respuesta en razonamiento oculto. Si el servidor ya estaba en marcha, reinícialo para aplicar el cambio.

Comprobación:

```powershell
curl http://127.0.0.1:8090/health
```

Si AIChat está en el puerto 8081, el script avisa: con 12 GB de VRAM no caben dos modelos de 12B a la vez. No lo detiene.

Variables opcionales: `LOCALCOMPANION_LLAMA_DIR`, `LOCALCOMPANION_LLM_HOST`, `LOCALCOMPANION_LLM_PORT`.
