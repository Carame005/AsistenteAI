"""Cola de frases, síntesis y reproducción de las respuestas."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    AIResponseCompleted,
    AIResponseDelta,
    AIResponseStarted,
    BaseEvent,
    ErrorOccurred,
    EventType,
    SpeechMouthChanged,
    TTSCompleted,
    TTSSentenceStarted,
    TTSStarted,
)
from localcompanion.core.logging_setup import private
from localcompanion.core.state_manager import AppState, StateManager
from localcompanion.personality.emotion import DEFAULT_EMOTION
from localcompanion.voice.engines.base_engine import TTSBackend
from localcompanion.voice.playback.audio_player import AudioPlayer
from localcompanion.voice.sentence_splitter import SentenceSplitter

logger = logging.getLogger(__name__)

QUEUE_SIZE = 16
AUDIO_QUEUE_SIZE = 2


@dataclass(frozen=True)
class _SpokenSentence:
    text: str
    emotion: str


@dataclass(frozen=True)
class _ReadyAudio:
    samples: np.ndarray
    sample_rate: int
    emotion: str
    generation: int


@dataclass(frozen=True)
class _SpeechEnd:
    generation: int


class MouthGate:
    """Abre la boca por encima del umbral y la cierra tras un silencio corto."""

    def __init__(self, threshold: float, close_ms: int) -> None:
        self.threshold = threshold
        self.close_ms = close_ms
        self.open = False
        self._below_since: float | None = None

    def reset(self) -> bool:
        changed = self.open
        self.open = False
        self._below_since = None
        return changed

    def update(self, rms: float, now: float) -> bool | None:
        if rms >= self.threshold:
            self._below_since = None
            if self.open:
                return None
            self.open = True
            return True
        if not self.open:
            return None
        if self._below_since is None:
            self._below_since = now
            return None
        if (now - self._below_since) * 1000 < self.close_ms:
            return None
        self.open = False
        self._below_since = None
        return False


class VoiceManager:
    """Habla la respuesta por frases y se recupera si el motor falla."""

    def __init__(
        self,
        bus: EventBus,
        state: StateManager,
        engine: TTSBackend,
        player: AudioPlayer,
        *,
        enabled: bool,
        active_voice_id: str | None,
        speech_rate: float,
        muted: bool = False,
        is_paused: Callable[[], bool] | None = None,
        mouth_open_threshold: float = 0.02,
        mouth_close_ms: int = 80,
        playback_allowed: Callable[[], bool] | None = None,
    ) -> None:
        self._bus = bus
        self._state = state
        self._engine = engine
        self._player = player
        self.enabled = enabled
        self.active_voice_id = active_voice_id
        self.speech_rate = speech_rate
        self.muted = muted
        self._is_paused = is_paused or (lambda: False)
        self._splitter = SentenceSplitter()
        self._emotion = DEFAULT_EMOTION.value
        self._text_queue: asyncio.Queue[_SpokenSentence | None] = asyncio.Queue(maxsize=QUEUE_SIZE)
        self._audio_queue: asyncio.Queue[_ReadyAudio | _SpeechEnd] = asyncio.Queue(
            maxsize=AUDIO_QUEUE_SIZE
        )
        self._synth_task: asyncio.Task[None] | None = None
        self._play_task: asyncio.Task[None] | None = None
        self._request_id: str | None = None
        self._generation = 0
        self._speaking = False
        self._llm_active = False
        self._queued = False
        self._reported: set[str] = set()
        self._closed = False
        self._mouth = MouthGate(mouth_open_threshold, mouth_close_ms)
        self._playback_allowed = playback_allowed or (lambda: True)

    @property
    def can_speak(self) -> bool:
        return self.enabled and not self.muted and bool(self.active_voice_id)

    def start(self) -> None:
        self._bus.subscribe(EventType.AI_RESPONSE_STARTED, self._on_started)
        self._bus.subscribe(EventType.AI_RESPONSE_DELTA, self._on_delta)
        self._bus.subscribe(EventType.AI_RESPONSE_COMPLETED, self._on_completed)
        self._synth_task = asyncio.create_task(self._synth_loop(), name="voice-synth")
        self._play_task = asyncio.create_task(self._play_loop(), name="voice-play")
        logger.debug("VoiceManager suscrito")

    async def close(self) -> None:
        self._closed = True
        self._bus.unsubscribe(EventType.AI_RESPONSE_STARTED, self._on_started)
        self._bus.unsubscribe(EventType.AI_RESPONSE_DELTA, self._on_delta)
        self._bus.unsubscribe(EventType.AI_RESPONSE_COMPLETED, self._on_completed)
        await self.cancel(reason="shutdown")
        for task in (self._synth_task, self._play_task):
            if task is None:
                continue
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._synth_task = None
        self._play_task = None
        await self._engine.unload()
        logger.debug("VoiceManager cerrado")

    async def cancel(self, reason: str = "cancel") -> None:
        self._generation += 1
        self._queued = False
        self._splitter.reset()
        self._drain(self._text_queue)
        self._drain(self._audio_queue)
        self._player.cancel()
        await self._close_mouth()
        if self._speaking and self._request_id is not None:
            request_id = self._request_id
            self._speaking = False
            self._request_id = None
            await self._bus.publish(
                TTSCompleted(source="voice_manager", request_id=request_id, cancelled=True)
            )
            await self._leave_speaking()
        logger.debug("TTS cancelado reason=%s", reason)

    async def _on_started(self, event: BaseEvent) -> None:
        if not isinstance(event, AIResponseStarted) or event.platform != "desktop":
            return
        self._llm_active = True
        if (
            self._speaking
            or self._queued
            or not self._text_queue.empty()
            or not self._audio_queue.empty()
        ):
            await self.cancel(reason="new_response")
        self._request_id = event.request_id
        self._splitter.reset()
        self._emotion = DEFAULT_EMOTION.value
        self._queued = False

    async def _on_delta(self, event: BaseEvent) -> None:
        if (
            not isinstance(event, AIResponseDelta)
            or event.platform != "desktop"
            or not self.can_speak
        ):
            return
        if self._is_paused():
            return
        if event.emotion:
            self._emotion = event.emotion
        for sentence in self._splitter.feed(event.text):
            self._enqueue(_SpokenSentence(sentence, self._emotion))

    async def _on_completed(self, event: BaseEvent) -> None:
        if not isinstance(event, AIResponseCompleted) or event.platform != "desktop":
            return
        self._llm_active = False
        if event.cancelled or not self.can_speak or self._is_paused():
            self._splitter.reset()
            if (
                self._speaking
                or self._queued
                or not self._text_queue.empty()
                or not self._audio_queue.empty()
            ):
                await self.cancel(reason="response_cancelled")
            elif not self._llm_active and self._state.state is AppState.SPEAKING:
                await self._leave_speaking()
            return
        sentences = self._splitter.flush()
        if not sentences and not self._queued and event.text.strip():
            sentences = [event.text.strip()]
        for sentence in sentences:
            self._enqueue(_SpokenSentence(sentence, self._emotion))
        self._enqueue(None)

    def _enqueue(self, item: _SpokenSentence | None) -> None:
        try:
            self._text_queue.put_nowait(item)
        except asyncio.QueueFull:
            logger.warning("Cola de voz llena; se omite una frase")
            return
        if item is not None:
            self._queued = True

    def _drain(self, queue: asyncio.Queue) -> None:  # noqa: ANN001
        while True:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                return

    async def _synth_loop(self) -> None:
        try:
            while not self._closed:
                item = await self._text_queue.get()
                generation = self._generation
                if item is None:
                    await self._put_audio(_SpeechEnd(generation), generation)
                    continue
                await self._synthesize(item, generation)
        except asyncio.CancelledError:
            logger.debug("Síntesis de VoiceManager detenida")
            raise

    async def _play_loop(self) -> None:
        try:
            while not self._closed:
                item = await self._audio_queue.get()
                if isinstance(item, _SpeechEnd):
                    await self._finish_if_current(item.generation)
                    continue
                await self._play_sentence(item)
        except asyncio.CancelledError:
            logger.debug("Reproducción de VoiceManager detenida")
            raise

    async def _synthesize(self, sentence: _SpokenSentence, generation: int) -> None:
        voice_id = self.active_voice_id
        if voice_id is None or generation != self._generation:
            return
        try:
            logger.debug("Sintetizando frase texto=%s", private(sentence.text))
            started = time.perf_counter()
            samples, sample_rate = await self._engine.synthesize(
                sentence.text,
                voice_id,
                speech_rate=self.speech_rate,
            )
            logger.info("TTS síntesis latencia_ms=%.1f", (time.perf_counter() - started) * 1000)
            if generation != self._generation:
                return
            await self._put_audio(
                _ReadyAudio(samples, sample_rate, sentence.emotion, generation),
                generation,
            )
        except Exception as exc:
            logger.exception("Fallo del motor de voz")
            await self._report(exc)
            await self.cancel(reason="engine_error")

    async def _put_audio(self, item: _ReadyAudio | _SpeechEnd, generation: int) -> None:
        while generation == self._generation and not self._closed:
            try:
                self._audio_queue.put_nowait(item)
                return
            except asyncio.QueueFull:
                await asyncio.sleep(0.01)

    async def _play_sentence(self, item: _ReadyAudio) -> None:
        if item.generation != self._generation:
            return
        if not self._speaking and not await self._wait_until_playback_allowed(item.generation):
            return
        if item.generation != self._generation:
            return
        request_id = self._request_id or "voice"
        try:
            if not self._speaking:
                self._speaking = True
                await self._enter_speaking()
                await self._bus.publish(TTSStarted(source="voice_manager", request_id=request_id))
            await self._bus.publish(
                TTSSentenceStarted(
                    source="voice_manager",
                    request_id=request_id,
                    emotion=item.emotion,
                )
            )
            await self._player.play(item.samples, item.sample_rate, on_level=self._on_level)
            await self._close_mouth()
        except Exception as exc:
            logger.exception("Fallo al reproducir la voz")
            await self._report(exc)
            await self.cancel(reason="engine_error")

    async def _wait_until_playback_allowed(self, generation: int) -> bool:
        """Espera a poder empezar. Un comentario ya empezado no se corta aquí."""
        warned = False
        while generation == self._generation and not self._closed:
            if self._playback_allowed():
                return True
            if not warned:
                logger.info("La voz espera: la ventana activa cambió durante el comentario")
                warned = True
            await asyncio.sleep(0.05)
        return False

    def _on_level(self, rms: float) -> None:
        changed = self._mouth.update(rms, time.monotonic())
        if changed is None:
            return
        asyncio.create_task(self._publish_mouth(changed), name="voice-mouth")

    async def _publish_mouth(self, open_: bool) -> None:
        await self._bus.publish(SpeechMouthChanged(source="voice_manager", open=open_))

    async def _close_mouth(self) -> None:
        if self._mouth.reset():
            await self._publish_mouth(False)

    async def _finish_if_current(self, generation: int) -> None:
        if generation != self._generation or not self._speaking:
            if (
                not self._speaking
                and self._state.state is AppState.SPEAKING
                and not self._llm_active
            ):
                await self._leave_speaking()
            return
        request_id = self._request_id or "voice"
        self._speaking = False
        self._request_id = None
        await self._close_mouth()
        await self._bus.publish(
            TTSCompleted(source="voice_manager", request_id=request_id, cancelled=False)
        )
        await self._leave_speaking()

    async def _enter_speaking(self) -> None:
        if self._state.state in {AppState.IDLE, AppState.THINKING}:
            await self._state.set_state(AppState.SPEAKING, reason="tts")

    async def _leave_speaking(self) -> None:
        if self._state.state is not AppState.SPEAKING:
            return
        target = AppState.THINKING if self._llm_active else AppState.IDLE
        await self._state.set_state(target, reason="tts_done")

    async def _report(self, exc: Exception) -> None:
        cause = type(exc).__name__
        if cause in self._reported:
            return
        self._reported.add(cause)
        await self._bus.publish(
            ErrorOccurred(
                source="voice_manager",
                message="La voz no está disponible; el chat de texto sigue activo",
                error_type=cause,
                origin="tts",
            )
        )
