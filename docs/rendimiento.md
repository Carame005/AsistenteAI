# Rendimiento

Medición del 2026-12-21 con `uv run python scripts/profile_resources.py`.

El script mide el proceso actual con `psutil`. La VRAM sale de `nvidia-smi` si está disponible. Las latencias usan motores reales solo cuando el recurso ya está en el equipo. No descarga modelos.

## Resultado de esta ejecución

| Medida | Valor |
|---|---|
| Proceso del script, CPU | 0,0 % |
| Proceso del script, RAM | 25,3 MB |
| Aplicación en reposo, sin ventanas Qt, CPU | 0,0 % |
| Aplicación en reposo, sin ventanas Qt, RAM | 81,9 MB |
| Estado al medir | IDLE |
| VRAM usada / total (`nvidia-smi`) | 88 MB / 4096 MB |
| Primer token del LLM | No medido: el servidor local no respondía |
| TTS | No medido: no había voces instaladas |
| STT | No medido: el modelo no estaba descargado |
| OCR de Windows | 20,2 ms |

La aplicación en reposo no incluye la ventana de chat ni el avatar. Esas ventanas añaden el coste de Qt.

El hardware de referencia del plan es una RTX 3060 de 12 GB. En esta ejecución `nvidia-smi` informó 4096 MB de VRAM total. El dato medido es el de la tabla.

## Cómo repetirla

Desde la raíz del repositorio:

```powershell
uv run python scripts/profile_resources.py
```

Para medir el LLM, el TTS o el STT, el servidor, una voz y el modelo de transcripción tienen que estar ya disponibles. El script no los descarga.
