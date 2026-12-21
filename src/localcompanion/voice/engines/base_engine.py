"""Interfaz de un motor de síntesis."""

from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np

from localcompanion.voice.models.voice_profile import VoiceProfile


class TTSUnavailableError(RuntimeError):
    """El motor no puede sintetizar. El fallo es recuperable: el chat sigue."""


class TTSBackend(ABC):
    """Motor de síntesis sustituible."""

    @abstractmethod
    async def list_voices(self) -> list[VoiceProfile]:
        raise NotImplementedError

    @abstractmethod
    async def load_voice(self, voice_id: str) -> None:
        raise NotImplementedError

    @abstractmethod
    async def synthesize(
        self,
        text: str,
        voice_id: str,
        *,
        speech_rate: float = 1.0,
    ) -> tuple[np.ndarray, int]:
        """Devuelve muestras int16 y la frecuencia de muestreo."""
        raise NotImplementedError

    @abstractmethod
    async def unload(self) -> None:
        raise NotImplementedError

    @abstractmethod
    async def health_check(self) -> bool:
        raise NotImplementedError
