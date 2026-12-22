"""Reproducción cancelable con sounddevice."""

from __future__ import annotations

import asyncio
import logging
import threading
import wave
from collections.abc import Callable
from pathlib import Path

import numpy as np
import sounddevice as sd

logger = logging.getLogger(__name__)

_BLOCK = 1024


class AudioPlayer:
    """Reproduce muestras sin bloquear el bucle de asyncio."""

    def __init__(self, *, volume: float = 1.0, device: int | None = None) -> None:
        self.volume = volume
        self.device = device
        self._cancel = threading.Event()
        self._playing = False

    @property
    def playing(self) -> bool:
        return self._playing

    async def play(
        self,
        samples: np.ndarray,
        sample_rate: int,
        on_level: Callable[[float], None] | None = None,
    ) -> None:
        self._cancel.clear()
        self._playing = True
        loop = asyncio.get_running_loop()

        def report(level: float) -> None:
            if on_level is None:
                return
            loop.call_soon_threadsafe(on_level, level)

        try:
            await asyncio.to_thread(self._play_blocking, samples, sample_rate, report)
        finally:
            self._playing = False

    async def play_wav(self, path: Path) -> None:
        samples, sample_rate = await asyncio.to_thread(_read_wav, path)
        await self.play(samples, sample_rate)

    def cancel(self) -> None:
        self._cancel.set()
        logger.debug("Reproducción cancelada")

    def _play_blocking(
        self,
        samples: np.ndarray,
        sample_rate: int,
        on_level: Callable[[float], None] | None = None,
    ) -> None:
        audio = np.asarray(samples)
        if audio.dtype == np.int16:
            audio = audio.astype(np.float32) / 32768.0
        else:
            audio = audio.astype(np.float32)
        audio = np.clip(audio * float(self.volume), -1.0, 1.0)
        if audio.ndim == 1:
            audio = audio.reshape(-1, 1)
        logger.debug("Reproduciendo %s muestras a %s Hz", len(audio), sample_rate)
        with sd.OutputStream(
            samplerate=sample_rate,
            channels=1,
            dtype="float32",
            device=self.device,
        ) as stream:
            offset = 0
            while offset < len(audio):
                if self._cancel.is_set():
                    logger.debug("Salida de audio detenida por cancelación")
                    return
                block = audio[offset : offset + _BLOCK]
                if on_level is not None and len(block):
                    rms = float(np.sqrt(np.mean(np.square(block))))
                    on_level(rms)
                stream.write(block)
                offset += _BLOCK


def list_output_devices() -> list[tuple[int, str]]:
    try:
        devices = sd.query_devices()
    except Exception:
        logger.exception("No se pudieron listar los dispositivos de salida")
        return []
    found: list[tuple[int, str]] = []
    for index, device in enumerate(devices):
        if int(device.get("max_output_channels", 0)) > 0:
            found.append((index, str(device.get("name", index))))
    return found


def list_input_devices() -> list[tuple[int, str]]:
    try:
        devices = sd.query_devices()
    except Exception:
        logger.exception("No se pudieron listar los dispositivos de entrada")
        return []
    found: list[tuple[int, str]] = []
    for index, device in enumerate(devices):
        if int(device.get("max_input_channels", 0)) > 0:
            found.append((index, str(device.get("name", index))))
    return found


def _read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as handle:
        if handle.getsampwidth() != 2:
            raise ValueError("Solo se admiten WAV PCM de 16 bits")
        frames = handle.readframes(handle.getnframes())
        samples = np.frombuffer(frames, dtype=np.int16)
        if handle.getnchannels() > 1:
            samples = samples.reshape(-1, handle.getnchannels())[:, 0]
        return samples.copy(), handle.getframerate()
