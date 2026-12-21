"""Elige el motor TTS según el perfil de la voz."""

from __future__ import annotations

import logging

import numpy as np

from localcompanion.voice.engines.base_engine import TTSBackend, TTSUnavailableError
from localcompanion.voice.engines.piper_engine import PiperEngine
from localcompanion.voice.engines.tiny_voca_engine import TinyVocaEngine
from localcompanion.voice.models.voice_profile import VoiceProfile
from localcompanion.voice.voice_library import VoiceLibrary

logger = logging.getLogger(__name__)


class EngineRouter(TTSBackend):
    """Un solo TTSBackend que delega en Piper o en tiny-voca."""

    def __init__(self, library: VoiceLibrary, engines: dict[str, TTSBackend]) -> None:
        self._library = library
        self._engines = engines
        self._active: str | None = None

    async def list_voices(self) -> list[VoiceProfile]:
        return self._library.list_voices()

    async def load_voice(self, voice_id: str) -> None:
        engine = await self._engine_for(voice_id)
        await engine.load_voice(voice_id)

    async def synthesize(
        self,
        text: str,
        voice_id: str,
        *,
        speech_rate: float = 1.0,
    ) -> tuple[np.ndarray, int]:
        engine = await self._engine_for(voice_id)
        return await engine.synthesize(text, voice_id, speech_rate=speech_rate)

    async def unload(self) -> None:
        for engine in self._engines.values():
            await engine.unload()
        self._active = None

    async def health_check(self) -> bool:
        # Un motor caído no invalida al otro: Piper no necesita eSpeak.
        for engine in self._engines.values():
            if await engine.health_check():
                return True
        return False

    async def _engine_for(self, voice_id: str) -> TTSBackend:
        profile = self._library.get(voice_id)
        if profile is None:
            raise FileNotFoundError(f"Voz no instalada: {voice_id}")
        engine = self._engines.get(profile.engine)
        if engine is None:
            raise TTSUnavailableError(f"No hay motor para {profile.engine}")
        if self._active is not None and self._active != profile.engine:
            previous = self._engines.get(self._active)
            if previous is not None:
                await previous.unload()
                logger.debug("Motor %s descargado al cambiar a %s", self._active, profile.engine)
        self._active = profile.engine
        return engine


def create_tts_backend(library: VoiceLibrary) -> TTSBackend:
    """Construye Piper y tiny-voca detrás de un único TTSBackend."""
    return EngineRouter(
        library,
        {
            "piper": PiperEngine(library),
            "tiny_voca": TinyVocaEngine(library),
        },
    )
