"""Captura de micrófono a 16 kHz mono."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import numpy as np
import sounddevice as sd

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000


class AudioListener:
    """Abre el micrófono solo si la entrada de voz está activa y no hay pausa."""

    def __init__(
        self,
        *,
        enabled: bool,
        max_record_seconds: float,
        device: int | None = None,
        is_paused: Callable[[], bool] | None = None,
        stream_factory: Callable[..., object] | None = None,
    ) -> None:
        self.enabled = enabled
        self.max_record_seconds = max_record_seconds
        self.device = device
        self._is_paused = is_paused or (lambda: False)
        self._stream_factory = stream_factory or _open_stream
        self._lock = threading.Lock()
        self._chunks: list[np.ndarray] = []
        self._samples = 0
        self._limit = int(max_record_seconds * SAMPLE_RATE)
        self._stream: object | None = None
        self.capturing = False

    def start(self) -> bool:
        if not self.enabled or self._is_paused():
            logger.debug("Captura ignorada: micrófono desactivado o aplicación en pausa")
            return False
        if self.capturing:
            return True
        with self._lock:
            self._chunks = []
            self._samples = 0
        self._stream = self._stream_factory(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            device=self.device,
            callback=self._on_audio,
        )
        start = getattr(self._stream, "start", None)
        if callable(start):
            start()
        self.capturing = True
        logger.debug("Micrófono abierto")
        return True

    def stop(self) -> np.ndarray:
        stream = self._stream
        self._stream = None
        self.capturing = False
        if stream is not None:
            stop = getattr(stream, "stop", None)
            close = getattr(stream, "close", None)
            if callable(stop):
                stop()
            if callable(close):
                close()
        with self._lock:
            if not self._chunks:
                audio = np.zeros(0, dtype=np.float32)
            else:
                audio = np.concatenate(self._chunks)
            self._chunks = []
            self._samples = 0
        logger.debug("Micrófono cerrado; muestras=%s", len(audio))
        return audio

    def keep_tail(self, samples: int) -> None:
        """Tira el audio viejo y deja solo el final, para no llenar el tope en silencio."""
        with self._lock:
            if not self._chunks:
                return
            audio = np.concatenate(self._chunks)
            if len(audio) <= samples:
                return
            tail = audio[-samples:].copy()
            self._chunks = [tail]
            self._samples = len(tail)

    def snapshot(self) -> np.ndarray:
        with self._lock:
            if not self._chunks:
                return np.zeros(0, dtype=np.float32)
            return np.concatenate(self._chunks)

    def _on_audio(self, indata, frames, time_info, status) -> None:  # noqa: ANN001
        if status:
            logger.debug("Estado del stream de audio: %s", status)
        mono = np.asarray(indata, dtype=np.float32).reshape(-1)
        with self._lock:
            remaining = self._limit - self._samples
            if remaining <= 0:
                return
            piece = mono[:remaining]
            self._chunks.append(piece.copy())
            self._samples += len(piece)


def _open_stream(**kwargs):  # noqa: ANN003
    return sd.InputStream(**kwargs)
