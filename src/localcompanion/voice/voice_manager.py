"""Cola de frases, síntesis y reproducción de las respuestas."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    AIResponseCompleted,
    AIResponseDelta,
    AIResponseStarted,
    BaseEvent,
    ErrorOccurred,
    EventType,
    TTSCompleted,
    TTSStarted,
)
from localcompanion.core.logging_setup import private
from localcompanion.core.state_manager import AppState, StateManager
from localcompanion.voice.engines.base_engine import TTSBackend
from localcompanion.voice.playback.audio_player import AudioPlayer
from localcompanion.voice.sentence_splitter import SentenceSplitter

logger = logging.getLogger(__name__)

QUEUE_SIZE = 16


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
        self._queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=QUEUE_SIZE)
        self._worker: asyncio.Task[None] | None = None
        self._request_id: str | None = None
        self._generation = 0
        self._speaking = False
        self._llm_active = False
        self._queued = False
        self._reported: set[str] = set()
        self._closed = False

    @property
    def can_speak(self) -> bool:
        return self.enabled and not self.muted and bool(self.active_voice_id)

    def start(self) -> None:
        self._bus.subscribe(EventType.AI_RESPONSE_STARTED, self._on_started)
        self._bus.subscribe(EventType.AI_RESPONSE_DELTA, self._on_delta)
        self._bus.subscribe(EventType.AI_RESPONSE_COMPLETED, self._on_completed)
        self._worker = asyncio.create_task(self._run(), name="voice-manager")
        logger.debug("VoiceManager suscrito")

    async def close(self) -> None:
        self._closed = True
        self._bus.unsubscribe(EventType.AI_RESPONSE_STARTED, self._on_started)
        self._bus.unsubscribe(EventType.AI_RESPONSE_DELTA, self._on_delta)
        self._bus.unsubscribe(EventType.AI_RESPONSE_COMPLETED, self._on_completed)
        await self.cancel(reason="shutdown")
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass
        await self._engine.unload()
        logger.debug("VoiceManager cerrado")

    async def cancel(self, reason: str = "cancel") -> None:
        self._generation += 1
        self._splitter.reset()
        self._drain_queue()
        self._player.cancel()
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
        if not isinstance(event, AIResponseStarted):
            return
        self._llm_active = True
        if self._speaking or not self._queue.empty():
            await self.cancel(reason="new_response")
        self._request_id = event.request_id
        self._splitter.reset()
        self._queued = False

    async def _on_delta(self, event: BaseEvent) -> None:
        if not isinstance(event, AIResponseDelta) or not self.can_speak:
            return
        if self._is_paused():
            return
        for sentence in self._splitter.feed(event.text):
            self._enqueue(sentence)

    async def _on_completed(self, event: BaseEvent) -> None:
        if not isinstance(event, AIResponseCompleted):
            return
        self._llm_active = False
        if event.cancelled or not self.can_speak or self._is_paused():
            self._splitter.reset()
            if self._speaking:
                await self.cancel(reason="response_cancelled")
            elif not self._llm_active and self._state.state is AppState.SPEAKING:
                await self._leave_speaking()
            return
        sentences = self._splitter.flush()
        if not sentences and not self._queued and event.text.strip():
            sentences = [event.text.strip()]
        for sentence in sentences:
            self._enqueue(sentence)
        self._enqueue(None)

    def _enqueue(self, item: str | None) -> None:
        try:
            self._queue.put_nowait(item)
        except asyncio.QueueFull:
            logger.warning("Cola de voz llena; se omite una frase")
            return
        if item:
            self._queued = True

    def _drain_queue(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                return

    async def _run(self) -> None:
        try:
            while not self._closed:
                item = await self._queue.get()
                generation = self._generation
                if item is None:
                    await self._finish_if_current(generation)
                    continue
                await self._speak_sentence(item, generation)
        except asyncio.CancelledError:
            logger.debug("Bucle de VoiceManager detenido")
            raise

    async def _speak_sentence(self, sentence: str, generation: int) -> None:
        voice_id = self.active_voice_id
        if voice_id is None or generation != self._generation:
            return
        request_id = self._request_id or "voice"
        try:
            if not self._speaking:
                self._speaking = True
                await self._enter_speaking()
                await self._bus.publish(TTSStarted(source="voice_manager", request_id=request_id))
            logger.debug("Sintetizando frase texto=%s", private(sentence))
            samples, sample_rate = await self._engine.synthesize(
                sentence,
                voice_id,
                speech_rate=self.speech_rate,
            )
            if generation != self._generation:
                return
            await self._player.play(samples, sample_rate)
        except Exception as exc:
            logger.exception("Fallo del motor de voz")
            await self._report(exc)
            await self.cancel(reason="engine_error")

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
