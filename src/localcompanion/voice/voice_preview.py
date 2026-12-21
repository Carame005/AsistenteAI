"""Vista previa de una voz instalada."""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from localcompanion.voice.engines.base_engine import TTSBackend
from localcompanion.voice.playback.audio_player import AudioPlayer
from localcompanion.voice.voice_library import VoiceLibrary

logger = logging.getLogger(__name__)

DEFAULT_PREVIEW = "Hola, esta es una prueba de voz."


class VoicePreview:
    """Reproduce una muestra WAV o sintetiza una frase. Se puede cancelar."""

    def __init__(
        self,
        library: VoiceLibrary,
        engine: TTSBackend,
        player: AudioPlayer,
    ) -> None:
        self._library = library
        self._engine = engine
        self._player = player

    async def play_sample(self, voice_id: str) -> None:
        profile = self._library.get(voice_id)
        if profile is None:
            raise FileNotFoundError(f"Voz no instalada: {voice_id}")
        if profile.preview_path:
            path = self._library.resolve(profile, profile.preview_path)
            if path.suffix.lower() == ".wav":
                logger.debug("Vista previa desde %s", path.name)
                await self._player.play_wav(path)
                return
        await self.play_text(voice_id, DEFAULT_PREVIEW)

    async def play_text(self, voice_id: str, text: str, *, speech_rate: float = 1.0) -> None:
        phrase = text.strip() or DEFAULT_PREVIEW
        samples, sample_rate = await self._engine.synthesize(
            phrase,
            voice_id,
            speech_rate=speech_rate,
        )
        if len(samples) == 0:
            logger.debug("La vista previa no produjo audio")
            return
        await self._player.play(np.asarray(samples), sample_rate)

    def cancel(self) -> None:
        self._player.cancel()

    def sample_path(self, voice_id: str) -> Path | None:
        profile = self._library.get(voice_id)
        if profile is None or not profile.preview_path:
            return None
        return self._library.resolve(profile, profile.preview_path)
