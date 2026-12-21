"""Mide CPU, RAM, VRAM y latencias. Usa motores reales solo si ya están disponibles."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))


def _process_sample() -> dict[str, float]:
    import psutil

    process = psutil.Process()
    process.cpu_percent(interval=None)
    time.sleep(0.4)
    memory = process.memory_info()
    return {
        "cpu_percent": float(process.cpu_percent(interval=0.4)),
        "rss_mb": round(memory.rss / (1024 * 1024), 1),
    }


def _vram() -> dict[str, object]:
    executable = shutil.which("nvidia-smi")
    if executable is None:
        return {"available": False, "detail": "nvidia-smi no está en el PATH"}
    try:
        completed = subprocess.run(
            [
                executable,
                "--query-gpu=memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": False, "detail": str(exc)}
    line = completed.stdout.strip().splitlines()[0]
    used, total = [part.strip() for part in line.split(",")]
    return {"available": True, "used_mb": float(used), "total_mb": float(total)}


async def _llm_first_token() -> dict[str, object]:
    from localcompanion.ai.llamacpp_client import LlamaCppClient
    from localcompanion.ai.llm_client import ChatMessage, GenerationParams
    from localcompanion.core.config import load_settings

    settings = load_settings(ROOT / "config" / "settings.yaml")
    client = LlamaCppClient(settings.llm)
    try:
        health = await client.health_check()
        if not health.available:
            return {"available": False, "detail": health.detail}
        started = time.perf_counter()
        first_ms: float | None = None
        params = GenerationParams(model=settings.llm.model, temperature=0.2, max_tokens=16)
        messages = [ChatMessage(role="user", content="Di solo: hola")]
        async for _chunk in client.stream(messages, params):
            if first_ms is None:
                first_ms = (time.perf_counter() - started) * 1000
                break
        return {
            "available": True,
            "first_token_ms": None if first_ms is None else round(first_ms, 1),
        }
    except Exception as exc:
        return {"available": False, "detail": str(exc)}
    finally:
        await client.aclose()


async def _tts_latency() -> dict[str, object]:
    from localcompanion.core.config import load_settings
    from localcompanion.voice.engines.piper_engine import PiperEngine
    from localcompanion.voice.voice_library import VoiceLibrary

    settings = load_settings(ROOT / "config" / "settings.yaml")
    library = VoiceLibrary(ROOT / settings.voice.voices_dir)
    voices = library.scan()
    if not voices:
        return {"available": False, "detail": "no hay voces instaladas"}
    voice_id = voices[0].id
    engine = PiperEngine(library)
    started = time.perf_counter()
    try:
        await engine.load_voice(voice_id)
        await engine.synthesize("Hola, esto es una prueba.", voice_id)
    except Exception as exc:
        return {"available": False, "detail": str(exc)}
    finally:
        await engine.unload()
    return {
        "available": True,
        "voice_id": voice_id,
        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
    }


async def _stt_latency() -> dict[str, object]:
    import numpy as np

    from localcompanion.core.config import load_settings
    from localcompanion.voice.stt.stt_engine import FasterWhisperEngine

    settings = load_settings(ROOT / "config" / "settings.yaml")
    models_dir = ROOT / settings.stt.models_dir
    if not models_dir.exists() or not any(models_dir.rglob("*")):
        return {"available": False, "detail": "el modelo STT no está descargado"}
    engine = FasterWhisperEngine(
        model=settings.stt.model,
        device="cpu",
        compute_type=settings.stt.compute_type,
        language=settings.stt.language,
        models_dir=models_dir,
        initial_prompt=settings.stt.initial_prompt,
    )
    audio = np.zeros(16000, dtype=np.float32)
    started = time.perf_counter()
    try:
        await engine.transcribe(audio)
    except Exception as exc:
        return {"available": False, "detail": str(exc)}
    finally:
        await engine.unload()
    return {"available": True, "latency_ms": round((time.perf_counter() - started) * 1000, 1)}


async def _ocr_latency() -> dict[str, object]:
    import numpy as np

    from localcompanion.perception.ocr.windows_ocr import WindowsOcrEngine

    engine = WindowsOcrEngine("es")
    image = np.full((120, 320, 4), 255, dtype=np.uint8)
    started = time.perf_counter()
    try:
        available = await engine.health_check()
        if not available:
            return {"available": False, "detail": "OCR de Windows no disponible"}
        await engine.recognize(image)
    except Exception as exc:
        return {"available": False, "detail": str(exc)}
    return {"available": True, "latency_ms": round((time.perf_counter() - started) * 1000, 1)}


async def _application_idle() -> dict[str, object]:
    """Arranca la aplicación sin interfaz y mide el proceso en reposo."""
    import tempfile

    from localcompanion.core.application import Application

    with tempfile.TemporaryDirectory() as folder:
        config = Path(folder) / "settings.yaml"
        config.write_text(
            "\n".join(
                [
                    "logging:",
                    "  console_level: CRITICAL",
                    f"  file_path: {(Path(folder) / 'profile.log').as_posix()}",
                    "memory:",
                    f"  database_path: {(Path(folder) / 'memory.sqlite3').as_posix()}",
                    "perception:",
                    "  screen_observation_enabled: false",
                    "stt:",
                    "  enabled: false",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        app = Application(config)
        await app.start()
        try:
            await asyncio.sleep(1.0)
            sample = _process_sample()
            sample["state"] = app.state.state.value if app.state is not None else "unknown"
            return sample
        finally:
            await app.shutdown()


async def main() -> None:
    report = {
        "profiler_process": _process_sample(),
        "application_idle": await _application_idle(),
        "vram": _vram(),
        "llm": await _llm_first_token(),
        "tts": await _tts_latency(),
        "stt": await _stt_latency(),
        "ocr": await _ocr_latency(),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
