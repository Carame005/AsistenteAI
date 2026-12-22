"""VAD Silero incluido en faster-whisper."""

from __future__ import annotations

import logging

import numpy as np

logger = logging.getLogger(__name__)


class VADEngine:
    """Recorta silencio y descarta audio sin voz."""

    def trim(self, samples: np.ndarray, sample_rate: int = 16000) -> np.ndarray | None:
        audio = np.asarray(samples, dtype=np.float32).reshape(-1)
        if audio.size == 0:
            return None
        stamps = self._timestamps(audio, sample_rate)
        if not stamps:
            logger.debug("VAD: grabación sin voz")
            return None
        start = int(stamps[0]["start"])
        end = int(stamps[-1]["end"])
        return audio[start:end]

    def speech_started(
        self,
        samples: np.ndarray,
        sample_rate: int = 16000,
        *,
        min_speech_ms: int = 300,
    ) -> bool:
        """True si en el último segundo hay voz sostenida."""
        audio = np.asarray(samples, dtype=np.float32).reshape(-1)
        if audio.size == 0:
            return False
        window = audio[-sample_rate:]
        stamps = self._timestamps(window, sample_rate)
        needed = int(sample_rate * min_speech_ms / 1000)
        return any(int(stamp["end"]) - int(stamp["start"]) >= needed for stamp in stamps)

    def utterance_complete(
        self,
        samples: np.ndarray,
        sample_rate: int = 16000,
        *,
        silence_ms: int = 600,
    ) -> np.ndarray | None:
        """En modo continuo, devuelve la frase cuando ya hay silencio al final."""
        audio = np.asarray(samples, dtype=np.float32).reshape(-1)
        stamps = self._timestamps(audio, sample_rate)
        if not stamps:
            return None
        end = int(stamps[-1]["end"])
        tail = audio.size - end
        if tail < int(sample_rate * silence_ms / 1000):
            return None
        start = int(stamps[0]["start"])
        return audio[start:end]

    def _timestamps(self, audio: np.ndarray, sample_rate: int) -> list[dict]:
        from faster_whisper.vad import get_speech_timestamps

        return get_speech_timestamps(audio, sampling_rate=sample_rate)
