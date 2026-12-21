"""Motor de transcripción."""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict

from localcompanion.core.logging_setup import private

logger = logging.getLogger(__name__)


class Transcription(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    language: str | None = None
    duration: float = 0.0


class STTEngine(ABC):
    @abstractmethod
    async def load(self) -> None:
        raise NotImplementedError

    @abstractmethod
    async def transcribe(self, samples: np.ndarray) -> Transcription:
        raise NotImplementedError

    @abstractmethod
    async def unload(self) -> None:
        raise NotImplementedError


class FasterWhisperEngine(STTEngine):
    """faster-whisper en CPU int8. La carga es diferida y no usa la GPU."""

    def __init__(
        self,
        *,
        model: str,
        device: str,
        compute_type: str,
        language: str,
        models_dir: Path,
    ) -> None:
        self._model_name = model
        if device != "cpu":
            logger.warning("STT solo se ejecuta en CPU; se ignora device=%s", device)
        self._device = "cpu"
        self._compute_type = compute_type
        self._language = language
        self._models_dir = Path(models_dir)
        self._model = None
        self._lock = asyncio.Lock()

    async def load(self) -> None:
        async with self._lock:
            if self._model is not None:
                return
            self._models_dir.mkdir(parents=True, exist_ok=True)
            logger.info("Cargando STT %s en %s", self._model_name, self._device)
            self._model = await asyncio.to_thread(self._load_sync)

    async def transcribe(self, samples: np.ndarray) -> Transcription:
        await self.load()
        model = self._model
        if model is None:
            raise RuntimeError("El modelo STT no está cargado")
        audio = np.asarray(samples, dtype=np.float32).reshape(-1)
        result = await asyncio.to_thread(self._transcribe_sync, model, audio)
        logger.debug("Transcripción texto=%s", private(result.text))
        return result

    async def unload(self) -> None:
        self._model = None
        logger.debug("STT descargado")

    def _load_sync(self):
        from faster_whisper import WhisperModel

        return WhisperModel(
            self._model_name,
            device=self._device,
            compute_type=self._compute_type,
            download_root=str(self._models_dir),
        )

    def _transcribe_sync(self, model, audio: np.ndarray) -> Transcription:  # noqa: ANN001
        segments, info = model.transcribe(audio, language=self._language)
        text = "".join(segment.text for segment in segments).strip()
        duration = float(getattr(info, "duration", 0.0) or 0.0)
        language = getattr(info, "language", self._language)
        return Transcription(text=text, language=language, duration=duration)
