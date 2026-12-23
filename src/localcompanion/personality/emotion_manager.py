"""Estado emocional simulado y transitorio."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    AIResponseCompleted,
    AIResponseDelta,
    AvatarExpressionChanged,
    BaseEvent,
    EventType,
    SpeechMouthChanged,
    TTSCompleted,
    TTSSentenceStarted,
    TTSStarted,
)
from localcompanion.personality.emotion import DEFAULT_EMOTION, Emotion

logger = logging.getLogger(__name__)


class EmotionManager:
    """Mantiene la emoción actual. El avatar solo la representa."""

    def __init__(
        self,
        bus: EventBus,
        *,
        decay_seconds: float,
        talking_hold_ms: int,
        voice_drives_talking: Callable[[], bool] | None = None,
    ) -> None:
        self._bus = bus
        self._decay_seconds = decay_seconds
        self._talking_hold_ms = talking_hold_ms
        self._voice_drives_talking = voice_drives_talking or (lambda: False)
        self.emotion = DEFAULT_EMOTION
        self.talking = False
        self.mouth = False
        self.speaking = False
        self._decay_task: asyncio.Task[None] | None = None
        self._hold_task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._bus.subscribe(EventType.AI_RESPONSE_STARTED, self._on_started)
        self._bus.subscribe(EventType.AI_RESPONSE_DELTA, self._on_delta)
        self._bus.subscribe(EventType.AI_RESPONSE_COMPLETED, self._on_completed)
        self._bus.subscribe(EventType.TTS_STARTED, self._on_tts_started)
        self._bus.subscribe(EventType.TTS_SENTENCE_STARTED, self._on_sentence)
        self._bus.subscribe(EventType.SPEECH_MOUTH_CHANGED, self._on_mouth)
        self._bus.subscribe(EventType.TTS_COMPLETED, self._on_tts_completed)
        logger.debug("EmotionManager suscrito")

    async def close(self) -> None:
        self._bus.unsubscribe(EventType.AI_RESPONSE_STARTED, self._on_started)
        self._bus.unsubscribe(EventType.AI_RESPONSE_DELTA, self._on_delta)
        self._bus.unsubscribe(EventType.AI_RESPONSE_COMPLETED, self._on_completed)
        self._bus.unsubscribe(EventType.TTS_STARTED, self._on_tts_started)
        self._bus.unsubscribe(EventType.TTS_SENTENCE_STARTED, self._on_sentence)
        self._bus.unsubscribe(EventType.SPEECH_MOUTH_CHANGED, self._on_mouth)
        self._bus.unsubscribe(EventType.TTS_COMPLETED, self._on_tts_completed)
        await self._cancel_task("_decay_task")
        await self._cancel_task("_hold_task")
        logger.debug("EmotionManager cerrado")

    async def _on_started(self, event: BaseEvent) -> None:
        if getattr(event, "platform", "desktop") != "desktop":
            return
        if self._voice_drives_talking():
            return
        await self._cancel_task("_hold_task")
        self.talking = True
        self.mouth = True
        self.speaking = True
        logger.debug("Emoción: hablando")
        await self._publish()

    async def _on_delta(self, event: BaseEvent) -> None:
        if (
            self._voice_drives_talking()
            or not isinstance(event, AIResponseDelta)
            or event.platform != "desktop"
        ):
            return
        if not event.emotion:
            return
        await self._set_emotion(event.emotion)

    async def _on_completed(self, event: BaseEvent) -> None:
        if not isinstance(event, AIResponseCompleted) or event.platform != "desktop":
            return
        if event.cancelled:
            self.speaking = False
            self.talking = False
            self.mouth = False
            await self._return_to_idle()
            return
        if event.emotion and not self._voice_drives_talking():
            await self._set_emotion(event.emotion)
        elif event.emotion and self.emotion.value != event.emotion:
            # La voz ya fue cambiando la emoción frase a frase; al cerrar se
            # conserva la última, salvo que no hubiera voz usable.
            pass
        logger.debug("Emoción fijada: %s", self.emotion)
        await self._publish()
        if not self._voice_drives_talking():
            self._hold_task = asyncio.create_task(self._release_talking(), name="emotion-talking")
        self._restart_decay()

    async def _on_tts_started(self, event: BaseEvent) -> None:
        if not self._voice_drives_talking() or not isinstance(event, TTSStarted):
            return
        if self.speaking:
            return
        self.speaking = True
        await self._publish()

    async def _on_sentence(self, event: BaseEvent) -> None:
        if not self._voice_drives_talking() or not isinstance(event, TTSSentenceStarted):
            return
        await self._set_emotion(event.emotion)

    async def _on_mouth(self, event: BaseEvent) -> None:
        if not self._voice_drives_talking() or not isinstance(event, SpeechMouthChanged):
            return
        if self.mouth is event.open and self.talking is event.open:
            return
        self.mouth = event.open
        self.talking = event.open
        if event.open:
            self.speaking = True
        logger.debug("Emoción: boca abierta=%s", event.open)
        await self._publish()

    async def _on_tts_completed(self, event: BaseEvent) -> None:
        if not self._voice_drives_talking() or not isinstance(event, TTSCompleted):
            return
        self.speaking = False
        self.talking = False
        self.mouth = False
        await self._return_to_idle()

    async def _set_emotion(self, value: str) -> None:
        try:
            emotion = Emotion(value)
        except ValueError:
            logger.warning("Emoción recibida no válida %r; se usa happy", value)
            emotion = DEFAULT_EMOTION
        if emotion is self.emotion:
            return
        self.emotion = emotion
        logger.debug("Emoción fijada: %s", self.emotion)
        await self._publish()
        self._restart_decay()

    async def _release_talking(self) -> None:
        try:
            await asyncio.sleep(self._talking_hold_ms / 1000)
        except asyncio.CancelledError:
            raise
        self.talking = False
        self.mouth = False
        self.speaking = False
        await self._return_to_idle()

    async def _return_to_idle(self) -> None:
        """En reposo el avatar vuelve a happy, la expresión por defecto."""
        if self.emotion is not DEFAULT_EMOTION:
            logger.debug("Emoción vuelve a happy")
            self.emotion = DEFAULT_EMOTION
        await self._publish()

    def _restart_decay(self) -> None:
        if self._decay_task is not None:
            self._decay_task.cancel()
        self._decay_task = asyncio.create_task(self._decay(), name="emotion-decay")

    async def _decay(self) -> None:
        try:
            await asyncio.sleep(self._decay_seconds)
        except asyncio.CancelledError:
            raise
        if self.emotion is DEFAULT_EMOTION:
            return
        logger.debug("Emoción vuelve a happy")
        self.emotion = DEFAULT_EMOTION
        await self._publish()

    async def _publish(self) -> None:
        await self._bus.publish(
            AvatarExpressionChanged(
                source="emotion_manager",
                emotion=self.emotion.value,
                talking=self.talking,
                mouth=self.mouth,
                speaking=self.speaking,
            )
        )

    async def _cancel_task(self, attr: str) -> None:
        task = getattr(self, attr)
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        setattr(self, attr, None)
