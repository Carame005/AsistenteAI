"""Motor de transcripción."""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
import re
import subprocess
import time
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
_STT_VRAM_MB = 1600
_CUDA_PACKAGES = ("nvidia.cublas", "nvidia.cudnn", "nvidia.cuda_runtime")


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


def register_cuda_dlls() -> None:
    """Añade al proceso las DLL de CUDA instaladas con el extra gpu."""
    add_directory = getattr(os, "add_dll_directory", None)
    if add_directory is None:
        return
    for name in _CUDA_PACKAGES:
        spec = importlib.util.find_spec(name)
        if spec is None or not spec.submodule_search_locations:
            continue
        root = Path(next(iter(spec.submodule_search_locations)))
        for candidate in (root / "bin", root / "lib", root):
            if candidate.is_dir():
                add_directory(str(candidate))
                logger.debug("DLL CUDA registradas en %s", candidate)
                break


def read_vram_mb() -> tuple[int, int] | None:
    """Devuelve (usada, total) en MiB, o None si nvidia-smi no responde."""
    try:
        completed = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        logger.warning("No se pudo consultar la VRAM con nvidia-smi")
        return None
    if completed.returncode != 0 or not completed.stdout.strip():
        logger.warning("nvidia-smi no devolvió el uso de VRAM")
        return None
    first = completed.stdout.strip().splitlines()[0]
    parts = [part.strip() for part in first.split(",")]
    if len(parts) < 2:
        return None
    try:
        return int(float(parts[0])), int(float(parts[1]))
    except ValueError:
        return None


class FasterWhisperEngine(STTEngine):
    """faster-whisper. Por defecto CPU int8; CUDA float16 es opcional."""

    def __init__(
        self,
        *,
        model: str,
        device: str,
        compute_type: str,
        language: str,
        models_dir: Path,
        initial_prompt: str = DEFAULT_INITIAL_PROMPT,
        vram_budget_mb: int = 10500,
    ) -> None:
        self._model_name = model
        self._requested_device = device
        self._device = "cpu"
        self._compute_type = compute_type
        self._language = language
        self._models_dir = Path(models_dir)
        self._initial_prompt = initial_prompt
        self._vram_budget_mb = vram_budget_mb
        self._model = None
        self._lock = asyncio.Lock()
        self.notice: str | None = None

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
        started = time.perf_counter()
        result = await asyncio.to_thread(self._transcribe_sync, model, audio)
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.info("STT transcripción latencia_ms=%.1f", elapsed_ms)
        logger.debug("Transcripción texto=%s", private(result.text))
        return result

    async def unload(self) -> None:
        self._model = None
        logger.debug("STT descargado")

    def _load_sync(self):
        from faster_whisper import WhisperModel

        device, compute_type = self._resolve_device()
        self._device = device
        self._compute_type = compute_type
        try:
            return WhisperModel(
                self._model_name,
                device=device,
                compute_type=compute_type,
                download_root=str(self._models_dir),
            )
        except Exception:
            if device != "cuda":
                raise
            logger.warning("No se pudo cargar el STT en GPU; se usa CPU", exc_info=True)
            self.notice = "El micrófono no pudo usar la GPU y sigue en CPU."
            self._device = "cpu"
            self._compute_type = "int8"
            return WhisperModel(
                self._model_name,
                device="cpu",
                compute_type="int8",
                download_root=str(self._models_dir),
            )

    def _resolve_device(self) -> tuple[str, str]:
        if self._requested_device != "cuda":
            if self._requested_device != "cpu":
                logger.warning("Dispositivo STT no válido %s; se usa CPU", self._requested_device)
            return "cpu", self._compute_type or "int8"
        register_cuda_dlls()
        usage = read_vram_mb()
        if usage is None:
            logger.warning("Sin lectura de VRAM; el STT se queda en CPU")
            self.notice = "No se pudo medir la VRAM. El micrófono sigue en CPU."
            return "cpu", "int8"
        used, _total = usage
        predicted = used + _STT_VRAM_MB
        if predicted > self._vram_budget_mb:
            logger.warning(
                "VRAM prevista %s MiB supera el presupuesto %s MiB; STT en CPU",
                predicted,
                self._vram_budget_mb,
            )
            self.notice = "La GPU no tiene margen para el micrófono. El STT sigue en CPU."
            return "cpu", "int8"
        logger.info("STT en GPU float16; VRAM usada=%s MiB prevista=%s MiB", used, predicted)
        return "cuda", "float16"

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
