"""Motor de transcripción."""

from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
from abc import ABC, abstractmethod
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict

from localcompanion.core.logging_setup import private

logger = logging.getLogger(__name__)

DEFAULT_INITIAL_PROMPT = (
    "Conversación coloquial en español de España mientras juega a videojuegos, "
    "con tacos y expresiones."
)

_HALLUCINATIONS = frozenset(
    {
        "suscribete",
        "gracias a todos",
        "gracias por ver",
        "subtitulos",
        "amara org",
        "ahem",
    }
)
_SHORT_GREETINGS = frozenset({"buenas", "hola"})
_SHORT_GREETING_SECONDS = 1.5
_NO_SPEECH = 0.6
_LOG_PROB = -1.0
_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)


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


def normalize_transcript(text: str) -> str:
    """Quita tildes y signos para comparar frases."""
    decomposed = unicodedata.normalize("NFD", text.casefold())
    stripped = "".join(char for char in decomposed if unicodedata.category(char) != "Mn")
    return " ".join(part for part in _NON_WORD.split(stripped) if part)


def is_hallucination(text: str, duration: float) -> bool:
    """True si el texto es una alucinación típica de Whisper o un saludo muy corto."""
    normalized = normalize_transcript(text)
    if not normalized:
        return False
    padded = f" {normalized} "
    if any(f" {phrase} " in padded for phrase in _HALLUCINATIONS):
        return True
    return duration < _SHORT_GREETING_SECONDS and normalized in _SHORT_GREETINGS


def _keep_segment(segment: object) -> bool:
    no_speech = getattr(segment, "no_speech_prob", 0.0) or 0.0
    avg_logprob = getattr(segment, "avg_logprob", 0.0)
    if avg_logprob is None:
        avg_logprob = 0.0
    return float(no_speech) <= _NO_SPEECH and float(avg_logprob) >= _LOG_PROB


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
        initial_prompt: str = DEFAULT_INITIAL_PROMPT,
    ) -> None:
        self._model_name = model
        if device != "cpu":
            logger.warning("STT solo se ejecuta en CPU; se ignora device=%s", device)
        self._device = "cpu"
        self._compute_type = compute_type
        self._language = language
        self._models_dir = Path(models_dir)
        self._initial_prompt = initial_prompt
        self._model = None
        self._lock = asyncio.Lock()

    async def load(self) -> None:
        async with self._lock:
            if self._model is not None:
                return
            self._models_dir.mkdir(parents=True, exist_ok=True)
            logger.info("Cargando STT %s en %s", self._model_name, self._device)
            self._model = await asyncio.to_thread(self._load_sync)
            logger.info("STT listo %s", self._model_name)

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
        prompt = self._initial_prompt.strip() or None
        segments, info = model.transcribe(
            audio,
            language=self._language,
            beam_size=5,
            temperature=0.0,
            condition_on_previous_text=False,
            no_speech_threshold=_NO_SPEECH,
            log_prob_threshold=_LOG_PROB,
            initial_prompt=prompt,
        )
        kept: list[str] = []
        for segment in segments:
            if not _keep_segment(segment):
                logger.debug("STT descartado motivo=segmento")
                continue
            kept.append(getattr(segment, "text", "") or "")
        text = "".join(kept).strip()
        duration = float(getattr(info, "duration", 0.0) or 0.0)
        language = getattr(info, "language", self._language)
        if text and is_hallucination(text, duration):
            greeting = normalize_transcript(text) in _SHORT_GREETINGS
            logger.debug("STT descartado motivo=%s", "saludo" if greeting else "alucinacion")
            text = ""
        return Transcription(text=text, language=language, duration=duration)
