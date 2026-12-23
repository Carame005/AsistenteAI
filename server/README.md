# Servidor LLM de LocalCompanion

Instancia propia de `llama-server`, separada de AIChat: puerto `8090`, host `127.0.0.1`, logs en `logs/llm/` y API key propia.

Los binarios de llama.cpp se leen desde `D:\ProyectosPersonales\AIChat\server` (o `LOCALCOMPANION_LLAMA_DIR`). El script no escribe en esa carpeta ni detiene otros procesos.

## Modelo

Hay tres instaladores para Gemma 4 E4B instruction-tuned (Q4_0, Q6_K y Q8_0). La descarga solo ocurre al ejecutar uno de ellos desde la raíz del repositorio; ninguno arranca el servidor ni detiene otros procesos.

### Opción Q4_0 (por defecto)

GGUF oficial de Google con QAT Q4_0:

- Repositorio: https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf
- Archivo: `gemma-4-E4B_q4_0-it.gguf` (5.15 GB)
- Licencia de la ficha: Apache 2.0. Texto de Gemma 4: https://ai.google.dev/gemma/docs/gemma_4_license

```bat
server\install-llm.bat
```

Deja el modelo en `models\llm\gemma-4-E4B_q4_0-it.gguf` y el proyector de visión `gemma-4-E4B-it-mmproj.gguf` (991 MB) del mismo repositorio.

### Opción Q6_K

Cuantización intermedia de `bartowski`, más calidad que Q4_0 con menos consumo que Q8_0 (~6,33 GB para el modelo + caché KV):

- Repositorio: https://huggingface.co/bartowski/google_gemma-4-E4B-it-GGUF
- Archivo: `google_gemma-4-E4B-it-Q6_K.gguf` (6.33 GB)
- Proyector de visión: si falta, se descarga `mmproj-gemma-4-E4B-it-BF16.gguf` (991 MB) y se guarda como `gemma-4-E4B-it-mmproj.gguf`
- Licencia: Apache 2.0. Texto de Gemma 4: https://ai.google.dev/gemma/docs/gemma_4_license

```bat
server\install-llm-q6.bat
```

Deja el modelo en `models\llm\google_gemma-4-E4B-it-Q6_K.gguf` y reutiliza `models\llm\gemma-4-E4B-it-mmproj.gguf` si ya existe.

### Opción Q8_0

Conversión GGUF de `ggml-org`, de mayor calidad y mayor consumo de VRAM/RAM (~8 GB para el modelo + caché KV):

- Repositorio: https://huggingface.co/ggml-org/gemma-4-E4B-it-GGUF
- Archivo: `gemma-4-E4B-it-Q8_0.gguf` (8.03 GB)
- Proyector de visión: `mmproj-gemma-4-E4B-it-BF16.gguf` (991 MB), guardado como `gemma-4-E4B-it-mmproj.gguf`
- Licencia: Apache 2.0. Texto de Gemma 4: https://ai.google.dev/gemma/docs/gemma_4_license

```bat
server\install-llm-q8.bat
```

Deja el modelo en `models\llm\gemma-4-E4B-it-Q8_0.gguf` y reutiliza `models\llm\gemma-4-E4B-it-mmproj.gguf` si ya existe.

El repositorio base https://huggingface.co/google/gemma-4-E4B es safetensors y no lo carga `llama-server`. `models\llm` no entra en Git. Si el proyector no está, `start-llm.ps1` arranca sin visión. `LOCALCOMPANION_MMPROJ` puede apuntar a otro archivo.

Si solo hay un modelo descargado, el lanzador (`LocalCompanion-Arrancar.exe`) lo elige automáticamente. Si hay varios, usa la elección guardada en `data/model_choice.json`. Esa elección se cambia en la ventana de chat, con el selector Modelo, y el servidor se reinicia. Si no hay elección guardada, usa Q4_0. `LOCALCOMPANION_MODEL` sigue mandando si está definida:

```powershell
$env:LOCALCOMPANION_MODEL = "D:\ProyectosPersonales\AsistenteAI\models\llm\gemma-4-E4B-it-Q8_0.gguf"
$env:LOCALCOMPANION_LLM_API_KEY = "elige-una-clave-local"
```

Sustituye la ruta por `models\llm\google_gemma-4-E4B-it-Q6_K.gguf` para Q6_K o por `models\llm\gemma-4-E4B_q4_0-it.gguf` para Q4_0.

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

Variables opcionales: `LOCALCOMPANION_LLAMA_DIR`, `LOCALCOMPANION_LLM_HOST`, `LOCALCOMPANION_LLM_PORT`, `LOCALCOMPANION_GPU_LAYERS` (`auto` por defecto; `0` deja el modelo y el proyector de visión en CPU).
