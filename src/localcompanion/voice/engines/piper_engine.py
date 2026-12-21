"""Adaptador de Piper en CPU."""

from __future__ import annotations

import asyncio
import logging

import numpy as np
from piper_tts import PiperVoice
from piper_tts.config import SynthesisConfig

from localcompanion.voice.engines.base_engine import TTSBackend
from localcompanion.voice.models.voice_profile import VoiceProfile
from localcompanion.voice.voice_library import VoiceLibrary

logger = logging.getLogger(__name__)


class PiperEngine(TTSBackend):
    """Carga una voz ONNX y sintetiza en un hilo. No usa la GPU."""

    def __init__(self, library: VoiceLibrary) -> None:
        self._library = library
        self._voice: PiperVoice | None = None
        self._voice_id: str | None = None

    async def list_voices(self) -> list[VoiceProfile]:
        return self._library.list_voices()

    async def load_voice(self, voice_id: str) -> None:
        profile = self._library.get(voice_id)
        if profile is None:
            raise FileNotFoundError(f"Voz no instalada: {voice_id}")
        if profile.engine != "piper":
            raise ValueError(f"La voz {voice_id} no es de Piper")
        model = self._library.resolve(profile, profile.model_path)
        config = self._library.resolve(profile, profile.config_path)
        logger.debug("Cargando voz Piper %s", voice_id)
        voice = await asyncio.to_thread(
            PiperVoice.load,
            model,
            config,
            False,
        )
        self._voice = voice
        self._voice_id = voice_id
        logger.info("Voz Piper cargada: %s", voice_id)

    async def synthesize(
        self,
        text: str,
        voice_id: str,
        *,
        speech_rate: float = 1.0,
    ) -> tuple[np.ndarray, int]:
        if self._voice is None or self._voice_id != voice_id:
            await self.load_voice(voice_id)
        voice = self._voice
        if voice is None:
            raise RuntimeError("No hay voz Piper cargada")
        return await asyncio.to_thread(self._synthesize_sync, voice, text, speech_rate)

    async def unload(self) -> None:
        self._voice = None
        self._voice_id = None
        logger.debug("Voz Piper descargada")

    async def health_check(self) -> bool:
        return True

    def _synthesize_sync(
        self,
        voice: PiperVoice,
        text: str,
        speech_rate: float,
    ) -> tuple[np.ndarray, int]:
        rate = max(speech_rate, 0.1)
        length_scale = voice.config.length_scale / rate
        syn_config = SynthesisConfig(length_scale=length_scale, volume=1.0)
        chunks: list[np.ndarray] = []
        sample_rate = voice.config.sample_rate
        for chunk in voice.synthesize(text, syn_config=syn_config):
            chunks.append(np.asarray(chunk.audio_int16_array, dtype=np.int16))
            sample_rate = chunk.sample_rate
        if not chunks:
            return np.zeros(0, dtype=np.int16), sample_rate
        return np.concatenate(chunks), sample_rate
