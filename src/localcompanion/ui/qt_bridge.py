"""Puente entre el EventBus y las señales de Qt."""

from __future__ import annotations

import asyncio
import logging

from PySide6.QtCore import QObject, Signal

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    AIResponseCompleted,
    AIResponseDelta,
    AvatarExpressionChanged,
    BaseEvent,
    ErrorOccurred,
    EventType,
    LLMStatusChanged,
    StateChanged,
    UserMessage,
    UserSpeechTranscribed,
)
from localcompanion.core.user_errors import user_message

logger = logging.getLogger(__name__)


class QtBridge(QObject):
    """Traduce eventos a señales y acciones de la UI a publicaciones. Sin lógica de negocio."""

    user_message_shown = Signal(str)
    response_started = Signal()
    response_delta = Signal(str)
    response_finished = Signal(str, bool)
    state_changed = Signal(str)
    llm_status_changed = Signal(bool, str)
    error_occurred = Signal(str)
    avatar_expression_changed = Signal(str, bool, bool, bool)
    speech_transcribed = Signal(str)

    def __init__(self, bus: EventBus) -> None:
        super().__init__()
        self._bus = bus

    def attach(self) -> None:
        self._bus.subscribe(EventType.USER_MESSAGE, self._on_user_message)
        self._bus.subscribe(EventType.AI_RESPONSE_STARTED, self._on_started)
        self._bus.subscribe(EventType.AI_RESPONSE_DELTA, self._on_delta)
        self._bus.subscribe(EventType.AI_RESPONSE_COMPLETED, self._on_completed)
        self._bus.subscribe(EventType.STATE_CHANGED, self._on_state)
        self._bus.subscribe(EventType.LLM_STATUS_CHANGED, self._on_llm)
        self._bus.subscribe(EventType.ERROR_OCCURRED, self._on_error)
        self._bus.subscribe(EventType.AVATAR_EXPRESSION_CHANGED, self._on_avatar)
        self._bus.subscribe(EventType.USER_SPEECH_TRANSCRIBED, self._on_speech)
        logger.debug("QtBridge suscrito al EventBus")

    def submit_user_text(self, text: str) -> None:
        asyncio.create_task(self._publish_user(text), name="ui-user-message")

    async def _publish_user(self, text: str) -> None:
        await self._bus.publish(
            UserMessage(
                source="ui",
                text=text,
                platform="desktop",
                user_id="local",
                channel_id="desktop",
                message_type="text",
            )
        )

    async def _on_user_message(self, event: BaseEvent) -> None:
        if isinstance(event, UserMessage) and event.platform == "desktop":
            self.user_message_shown.emit(event.text)

    async def _on_started(self, event: BaseEvent) -> None:
        if getattr(event, "platform", "desktop") != "desktop":
            return
        self.response_started.emit()

    async def _on_delta(self, event: BaseEvent) -> None:
        if isinstance(event, AIResponseDelta) and event.text and event.platform == "desktop":
            self.response_delta.emit(event.text)

    async def _on_completed(self, event: BaseEvent) -> None:
        if isinstance(event, AIResponseCompleted) and event.platform == "desktop":
            self.response_finished.emit(event.text, event.cancelled)

    async def _on_state(self, event: BaseEvent) -> None:
        if isinstance(event, StateChanged):
            self.state_changed.emit(event.current)

    async def _on_llm(self, event: BaseEvent) -> None:
        if isinstance(event, LLMStatusChanged):
            self.llm_status_changed.emit(event.available, event.detail)

    async def _on_error(self, event: BaseEvent) -> None:
        if isinstance(event, ErrorOccurred):
            self.error_occurred.emit(user_message(event.origin, event.message))

    async def _on_avatar(self, event: BaseEvent) -> None:
        if isinstance(event, AvatarExpressionChanged):
            self.avatar_expression_changed.emit(
                event.emotion,
                event.talking,
                event.mouth,
                event.speaking,
            )

    async def _on_speech(self, event: BaseEvent) -> None:
        if isinstance(event, UserSpeechTranscribed):
            self.speech_transcribed.emit(event.text)
