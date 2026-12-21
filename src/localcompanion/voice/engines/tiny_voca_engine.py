"""Motor tiny-voca-es: ONNX en CPU y fonemas de eSpeak NG."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np

from localcompanion.voice.engines.base_engine import TTSBackend, TTSUnavailableError
from localcompanion.voice.models.voice_profile import VoiceProfile
from localcompanion.voice.voice_library import VoiceLibrary

logger = logging.getLogger(__name__)

SAMPLE_RATE = 24000
ESPEAK_VERSION = "1.52.0"
SPEED_MIN = 0.5
SPEED_MAX = 2.0
PEAK_LIMIT = 0.99
FRONTEND_FINGERPRINT = "54572700c27c1563f4a58567cd3ec1b8b26e14b77ec670bf912b612b9e7623fa"

SessionFactory = Callable[[Path], Any]


class TinyVocaEngine(TTSBackend):
    """Sintetiza con tiny-voca-es. Una llamada al modelo por frase."""

    def __init__(
        self,
        library: VoiceLibrary,
        *,
        session_factory: SessionFactory | None = None,
        frontend: ModuleType | None = None,
    ) -> None:
        self._library = library
        self._session_factory = session_factory or _cpu_session
        self._frontend = frontend
        self._sessions: dict[Path, Any] = {}
        self._session: Any | None = None
        self._voice_id: str | None = None
        self._speaker = 0
        self._max_tokens = 512
        self._sample_rate = SAMPLE_RATE

    async def list_voices(self) -> list[VoiceProfile]:
        return [voice for voice in self._library.list_voices() if voice.engine == "tiny_voca"]

    async def load_voice(self, voice_id: str) -> None:
        profile = self._library.get(voice_id)
        if profile is None:
            raise FileNotFoundError(f"Voz no instalada: {voice_id}")
        if profile.engine != "tiny_voca":
            raise ValueError(f"La voz {voice_id} no es de tiny-voca")
        if not profile.voice_id:
            raise TTSUnavailableError(f"La voz {voice_id} no indica F2 o M2")
        model = self._library.resolve(profile, profile.model_path)
        config_path = self._library.resolve(profile, profile.config_path)
        config = _read_config(config_path)
        voices = config["voices"]
        if profile.voice_id not in voices:
            raise TTSUnavailableError(
                f"La voz interna {profile.voice_id} no está en {', '.join(voices)}"
            )
        frontend = self._load_frontend()
        self._require_frontend(frontend, config)
        session = self._sessions.get(model)
        if session is None:
            logger.debug("Cargando modelo tiny-voca %s", model.name)
            session = await asyncio.to_thread(self._session_factory, model)
            self._sessions[model] = session
        self._session = session
        self._voice_id = voice_id
        self._speaker = voices.index(profile.voice_id)
        self._max_tokens = int(config["max_tokens"])
        self._sample_rate = int(config["sample_rate"])
        logger.info("Voz tiny-voca cargada: %s (%s)", voice_id, profile.voice_id)

    async def synthesize(
        self,
        text: str,
        voice_id: str,
        *,
        speech_rate: float = 1.0,
    ) -> tuple[np.ndarray, int]:
        if self._session is None or self._voice_id != voice_id:
            await self.load_voice(voice_id)
        session = self._session
        if session is None:
            raise TTSUnavailableError("No hay voz tiny-voca cargada")
        speed = min(max(speech_rate, SPEED_MIN), SPEED_MAX)
        samples = await asyncio.to_thread(
            self._synthesize_sync,
            session,
            text,
            speed,
            self._speaker,
            self._max_tokens,
        )
        return samples, self._sample_rate

    async def unload(self) -> None:
        self._sessions.clear()
        self._session = None
        self._voice_id = None
        logger.debug("Voz tiny-voca descargada")

    async def health_check(self) -> bool:
        try:
            frontend = self._load_frontend()
            version = frontend.espeak_version()
        except Exception:
            logger.debug("tiny-voca no está listo", exc_info=True)
            return False
        return ESPEAK_VERSION in version and frontend.LANGUAGE == "es"

    def _load_frontend(self) -> ModuleType:
        if self._frontend is not None:
            return self._frontend
        try:
            from localcompanion.voice.engines.tiny_voca_frontend import text
        except Exception as exc:
            raise TTSUnavailableError("No se pudo cargar el front end de tiny-voca") from exc
        self._frontend = text
        return text

    def _require_frontend(self, frontend: ModuleType, config: dict[str, Any]) -> None:
        if frontend.LANGUAGE != "es":
            raise TTSUnavailableError("tiny-voca-es necesita el front end en español")
        try:
            frontend.espeak_executable()
            version = frontend.espeak_version()
        except Exception as exc:
            raise TTSUnavailableError(
                "Falta eSpeak NG 1.52.0 en el PATH. Instálalo y comprueba espeak-ng --version."
            ) from exc
        if ESPEAK_VERSION not in version:
            raise TTSUnavailableError(
                f"tiny-voca-es necesita eSpeak NG {ESPEAK_VERSION}. Versión encontrada: {version}"
            )
        fingerprint = frontend.frontend_fingerprint()
        expected = config.get("frontend_fingerprint")
        if fingerprint != FRONTEND_FINGERPRINT or fingerprint != expected:
            raise TTSUnavailableError(
                "El front end de tiny-voca no coincide con el modelo. No se puede sintetizar."
            )

    def _synthesize_sync(
        self,
        session: Any,
        text: str,
        speed: float,
        speaker: int,
        max_tokens: int,
    ) -> np.ndarray:
        frontend = self._load_frontend()
        chunks: list[np.ndarray] = []
        for sentence in _utterances(frontend, text):
            chunks.extend(
                self._speak_piece(session, frontend, sentence, speed, speaker, max_tokens)
            )
        if not chunks:
            return np.zeros(0, dtype=np.int16)
        audio = np.concatenate(chunks)
        return _to_int16(audio)

    def _speak_piece(
        self,
        session: Any,
        frontend: ModuleType,
        text: str,
        speed: float,
        speaker: int,
        max_tokens: int,
    ) -> list[np.ndarray]:
        phrase = frontend.finished(text)
        try:
            phones = frontend.phonemize(phrase)
        except frontend.NothingToPronounce:
            return []
        if len(phones.ids) > max_tokens:
            parts = frontend.shorter(phrase)
            if not parts:
                logger.warning("Frase tiny-voca más larga que %s tokens; se recorta", max_tokens)
                phones = _trim(phones, max_tokens)
            else:
                spoken: list[np.ndarray] = []
                for part in parts:
                    spoken.extend(
                        self._speak_piece(session, frontend, part, speed, speaker, max_tokens)
                    )
                return spoken
        feeds = {
            "tokens": np.asarray([phones.ids], dtype=np.int64),
            "stress": np.asarray([phones.stress], dtype=np.int64),
            "voice": np.asarray([speaker], dtype=np.int64),
            "speed": np.asarray([speed], dtype=np.float32),
            "pitch_shift": np.asarray([0.0], dtype=np.float32),
            "pitch_range": np.asarray([1.0], dtype=np.float32),
        }
        audio, _durations = session.run(None, feeds)
        wave = np.asarray(audio, dtype=np.float32).reshape(-1)
        return [wave]


def _cpu_session(model: Path) -> Any:
    import onnxruntime

    return onnxruntime.InferenceSession(str(model), providers=["CPUExecutionProvider"])


def _read_config(path: Path) -> dict[str, Any]:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TTSUnavailableError("El JSON de tiny-voca no se puede leer") from exc
    if not isinstance(loaded, dict):
        raise TTSUnavailableError("El JSON de tiny-voca no es un objeto")
    voices = loaded.get("voices")
    symbols = loaded.get("symbols")
    if (
        not isinstance(voices, list)
        or not voices
        or not all(isinstance(item, str) for item in voices)
    ):
        raise TTSUnavailableError("El JSON de tiny-voca no describe las voces")
    if not isinstance(symbols, list) or not symbols:
        raise TTSUnavailableError("El JSON de tiny-voca no describe los símbolos")
    if not isinstance(loaded.get("sample_rate"), int) or not isinstance(
        loaded.get("max_tokens"), int
    ):
        raise TTSUnavailableError("El JSON de tiny-voca no indica sample_rate o max_tokens")
    return loaded


def _utterances(frontend: ModuleType, text: str) -> list[str]:
    stripped = text.strip()
    if not stripped:
        return []
    parts = frontend.sentences(stripped)
    return parts or [stripped]


def _trim(phones: Any, max_tokens: int) -> Any:
    ids = tuple(phones.ids[: max_tokens - 1]) + (phones.ids[-1],)
    stress = tuple(phones.stress[: max_tokens - 1]) + (phones.stress[-1],)
    return type(phones)(phones.symbols[:max_tokens], ids, stress, phones.unknown)


def _to_int16(audio: np.ndarray) -> np.ndarray:
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > PEAK_LIMIT:
        audio = audio * (PEAK_LIMIT / peak)
    clipped = np.clip(audio, -1.0, 1.0)
    return np.round(clipped * 32767.0).astype(np.int16)
