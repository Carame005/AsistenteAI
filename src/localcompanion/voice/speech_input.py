"""Turno de entrada de voz: pulsar para hablar y modo continuo opcional."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

import numpy as np

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import UserMessage, UserSpeechDetected, UserSpeechTranscribed
from localcompanion.core.logging_setup import private
from localcompanion.core.state_manager import AppState, StateManager
from localcompanion.perception.audio_listener import AudioListener
from localcompanion.voice.stt.stt_engine import STTEngine
from localcompanion.voice.stt.vad_engine import VADEngine
from localcompanion.voice.voice_manager import VoiceManager

logger = logging.getLogger(__name__)

ReviewCallback = Callable[[str], None]


class SpeechInputManager:
    """Orquesta la captura, el VAD y la transcripción."""

    def __init__(
        self,
        bus: EventBus,
        state: StateManager,
        listener: AudioListener,
        vad: VADEngine,
        stt: STTEngine,
        *,
        voice: VoiceManager | None,
        review_before_send: bool,
        interrupt_tts: bool,
        listen_mode: str,
        silence_seconds: float = 1.5,
        min_speech_seconds: float = 0.5,
        headphones_mode: bool = False,
        barge_in_min_speech_ms: int = 300,
        on_review: ReviewCallback | None = None,
        cancel_response: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._bus = bus
        self._state = state
        self._listener = listener
        self._vad = vad
        self._stt = stt
        self._voice = voice
        self.review_before_send = review_before_send
        self.interrupt_tts = interrupt_tts
        self.listen_mode = listen_mode
        self.silence_seconds = silence_seconds
        self.min_speech_seconds = min_speech_seconds
        self.headphones_mode = headphones_mode
        self.barge_in_min_speech_ms = barge_in_min_speech_ms
        self._on_review = on_review
        self._cancel_response = cancel_response
        self._continuous_task: asyncio.Task[None] | None = None
        self._closed = False
        self._barge_in = False

    @property
    def capturing(self) -> bool:
        return self._listener.capturing

    @property
    def input_device(self) -> int | None:
        return self._listener.device

    def set_input_device(self, device: int | None) -> None:
        if self._listener.capturing:
            self._listener.stop()
        self._listener.device = device

    async def set_enabled(self, enabled: bool) -> None:
        self._listener.enabled = enabled
        if not enabled:
            await self.stop_continuous()
            if self._listener.capturing:
                self._listener.stop()
                await self._return_idle("mic_disabled")
        elif self.listen_mode == "continuous":
            await self.start_continuous()

    async def prepare_model(self) -> None:
        await self._stt.load()

    @property
    def stt_notice(self) -> str | None:
        notice = getattr(self._stt, "notice", None)
        return notice if isinstance(notice, str) else None

    async def press(self) -> None:
        if self.listen_mode != "push_to_talk":
            return
        if not self._listener.start():
            return
        if self.interrupt_tts and self._voice is not None:
            await self._voice.cancel(reason="push_to_talk")
        if self._state.state is AppState.THINKING and self._cancel_response is not None:
            await self._cancel_response()
        if self._state.state in {AppState.IDLE, AppState.THINKING, AppState.SPEAKING}:
            await self._state.set_state(AppState.LISTENING, reason="push_to_talk")
        await self._bus.publish(UserSpeechDetected(source="speech_input"))
        logger.debug("Pulsar para hablar: escucha iniciada")

    async def release(self) -> None:
        if not self._listener.capturing or self.listen_mode != "push_to_talk":
            return
        audio = self._listener.stop()
        await self._handle_audio(audio)

    def set_headphones_mode(self, enabled: bool) -> None:
        self.headphones_mode = enabled
        logger.info("Modo auriculares enabled=%s", enabled)

    async def set_listen_mode(self, mode: str) -> None:
        if mode not in {"push_to_talk", "continuous"}:
            logger.warning("Modo de escucha no válido: %s", mode)
            return
        self.listen_mode = mode
        logger.info("Modo de escucha %s", mode)
        if mode == "continuous" and self._listener.enabled:
            await self.start_continuous()
            return
        await self.stop_continuous()

    async def start_continuous(self) -> None:
        if self._continuous_task is not None and not self._continuous_task.done():
            return
        if not self._listener.enabled:
            return
        self._continuous_task = asyncio.create_task(
            self._continuous_loop(), name="speech-continuous"
        )

    async def stop_continuous(self) -> None:
        task = self._continuous_task
        self._continuous_task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        if self._listener.capturing:
            self._listener.stop()

    async def close(self) -> None:
        self._closed = True
        await self.stop_continuous()
        if self._listener.capturing:
            self._listener.stop()
        await self._stt.unload()

    async def _continuous_loop(self) -> None:
        try:
            while not self._closed and self._listener.enabled:
                busy = self._state.state in {AppState.SPEAKING, AppState.THINKING}
                if busy and not self.headphones_mode:
                    if self._listener.capturing:
                        self._listener.stop()
                    await asyncio.sleep(0.2)
                    continue
                if not self._listener.capturing and not self._listener.start():
                    await asyncio.sleep(0.2)
                    continue
                await asyncio.sleep(0.3)
                audio = self._listener.snapshot()
                if busy and self.headphones_mode and not self._barge_in:
                    if self._vad.speech_started(
                        audio,
                        min_speech_ms=self.barge_in_min_speech_ms,
                    ):
                        await self._interrupt_for_speech()
                    elif self._vad.trim(audio) is None and len(audio) > 16000:
                        self._listener.keep_tail(6400)
                    continue
                spoken = self._vad.utterance_complete(
                    audio,
                    silence_ms=int(self.silence_seconds * 1000),
                )
                if spoken is None:
                    if self._vad.trim(audio) is None and len(audio) > 16000:
                        self._listener.keep_tail(6400)
                    continue
                self._listener.stop()
                self._barge_in = False
                if len(spoken) / 16000 < self.min_speech_seconds:
                    logger.debug("Voz demasiado corta; se descarta")
                    continue
                await self._handle_audio(spoken, already_trimmed=True, send=True)
        except asyncio.CancelledError:
            logger.debug("Escucha continua detenida")
            raise

    async def _interrupt_for_speech(self) -> None:
        logger.info("Interrupción por voz")
        if self._voice is not None:
            await self._voice.cancel(reason="barge_in")
        if self._cancel_response is not None:
            await self._cancel_response()
        await self._bus.publish(UserSpeechDetected(source="speech_input"))
        if self._state.state in {AppState.IDLE, AppState.THINKING, AppState.SPEAKING}:
            await self._state.set_state(AppState.LISTENING, reason="barge_in")
        self._barge_in = True

    async def _handle_audio(
        self,
        audio: np.ndarray,
        *,
        already_trimmed: bool = False,
        send: bool = False,
    ) -> None:
        try:
            speech = audio if already_trimmed else self._vad.trim(audio)
            if speech is None or len(speech) == 0:
                logger.debug("Audio sin voz descartado")
                await self._return_idle("no_speech")
                return
            if send:
                await self._bus.publish(UserSpeechDetected(source="speech_input"))
            result = await self._stt.transcribe(speech)
            text = result.text.strip()
            if not text:
                logger.debug("Transcripción vacía; se descarta")
                await self._return_idle("empty_transcript")
                return
            logger.debug("Voz transcrita texto=%s", private(text))
            await self._bus.publish(
                UserSpeechTranscribed(
                    source="speech_input",
                    text=text,
                    language=result.language,
                    duration=result.duration,
                )
            )
            if self.review_before_send and not send:
                if self._on_review is not None:
                    self._on_review(text)
                await self._return_idle("review")
                return
            await self._return_idle("send")
            await self._bus.publish(
                UserMessage(
                    source="speech_input",
                    text=text,
                    platform="desktop",
                    user_id="local",
                    channel_id="desktop",
                    message_type="voice",
                )
            )
        except Exception:
            logger.exception("Fallo de la entrada de voz")
            await self._return_idle("speech_error")

    async def _return_idle(self, reason: str) -> None:
        if self._state.state is AppState.LISTENING:
            await self._state.set_state(AppState.IDLE, reason=reason)
