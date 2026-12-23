"""Eventos tipados del EventBus."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class EventType(StrEnum):
    USER_MESSAGE = "USER_MESSAGE"
    USER_SPEECH_DETECTED = "USER_SPEECH_DETECTED"
    USER_SPEECH_TRANSCRIBED = "USER_SPEECH_TRANSCRIBED"
    SCREEN_CHANGED = "SCREEN_CHANGED"
    APPLICATION_CHANGED = "APPLICATION_CHANGED"
    SCREEN_ANALYSIS_REQUESTED = "SCREEN_ANALYSIS_REQUESTED"
    SCREEN_ANALYSIS_COMPLETED = "SCREEN_ANALYSIS_COMPLETED"
    AI_RESPONSE_STARTED = "AI_RESPONSE_STARTED"
    AI_RESPONSE_DELTA = "AI_RESPONSE_DELTA"
    AI_RESPONSE_COMPLETED = "AI_RESPONSE_COMPLETED"
    LLM_STATUS_CHANGED = "LLM_STATUS_CHANGED"
    TTS_STARTED = "TTS_STARTED"
    TTS_SENTENCE_STARTED = "TTS_SENTENCE_STARTED"
    TTS_COMPLETED = "TTS_COMPLETED"
    SPEECH_MOUTH_CHANGED = "SPEECH_MOUTH_CHANGED"
    AVATAR_EXPRESSION_CHANGED = "AVATAR_EXPRESSION_CHANGED"
    AUTONOMOUS_ACTION_REQUESTED = "AUTONOMOUS_ACTION_REQUESTED"
    AUTONOMOUS_ACTION_APPROVED = "AUTONOMOUS_ACTION_APPROVED"
    AUTONOMOUS_ACTION_REJECTED = "AUTONOMOUS_ACTION_REJECTED"
    APP_PAUSED = "APP_PAUSED"
    APP_RESUMED = "APP_RESUMED"
    ERROR_OCCURRED = "ERROR_OCCURRED"
    STATE_CHANGED = "STATE_CHANGED"


class BaseEvent(BaseModel):
    """Base inmutable de todos los eventos."""

    model_config = ConfigDict(frozen=True)

    event_id: str = Field(default_factory=lambda: uuid4().hex)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    source: str
    type: EventType


class StateChanged(BaseEvent):
    type: Literal[EventType.STATE_CHANGED] = EventType.STATE_CHANGED
    previous: str
    current: str
    reason: str | None = None


class AppPaused(BaseEvent):
    type: Literal[EventType.APP_PAUSED] = EventType.APP_PAUSED
    previous_state: str


class AppResumed(BaseEvent):
    type: Literal[EventType.APP_RESUMED] = EventType.APP_RESUMED
    restored_state: str


class ErrorOccurred(BaseEvent):
    type: Literal[EventType.ERROR_OCCURRED] = EventType.ERROR_OCCURRED
    message: str
    error_type: str
    origin: str


class UserMessage(BaseEvent):
    """Mensaje de cualquier plataforma. El escritorio usa los valores por defecto."""

    type: Literal[EventType.USER_MESSAGE] = EventType.USER_MESSAGE
    text: str
    platform: str = "desktop"
    user_id: str = "local"
    channel_id: str = "desktop"
    message_type: Literal["text", "voice"] = "text"
    audience: Literal["private", "public"] = "private"
    display_name: str = ""


class AIResponseStarted(BaseEvent):
    type: Literal[EventType.AI_RESPONSE_STARTED] = EventType.AI_RESPONSE_STARTED
    request_id: str
    platform: str = "desktop"
    user_id: str = "local"
    channel_id: str = "desktop"


class AIResponseDelta(BaseEvent):
    type: Literal[EventType.AI_RESPONSE_DELTA] = EventType.AI_RESPONSE_DELTA
    request_id: str
    text: str
    emotion: str | None = None
    platform: str = "desktop"
    user_id: str = "local"
    channel_id: str = "desktop"


class AIResponseCompleted(BaseEvent):
    type: Literal[EventType.AI_RESPONSE_COMPLETED] = EventType.AI_RESPONSE_COMPLETED
    request_id: str
    text: str
    finish_reason: str | None = None
    cancelled: bool = False
    emotion: str | None = None
    platform: str = "desktop"
    user_id: str = "local"
    channel_id: str = "desktop"


class LLMStatusChanged(BaseEvent):
    type: Literal[EventType.LLM_STATUS_CHANGED] = EventType.LLM_STATUS_CHANGED
    available: bool
    detail: str


class AvatarExpressionChanged(BaseEvent):
    type: Literal[EventType.AVATAR_EXPRESSION_CHANGED] = EventType.AVATAR_EXPRESSION_CHANGED
    emotion: str
    talking: bool
    mouth: bool = False
    speaking: bool = False


class TTSStarted(BaseEvent):
    type: Literal[EventType.TTS_STARTED] = EventType.TTS_STARTED
    request_id: str


class TTSSentenceStarted(BaseEvent):
    type: Literal[EventType.TTS_SENTENCE_STARTED] = EventType.TTS_SENTENCE_STARTED
    request_id: str
    emotion: str


class TTSCompleted(BaseEvent):
    type: Literal[EventType.TTS_COMPLETED] = EventType.TTS_COMPLETED
    request_id: str
    cancelled: bool = False


class SpeechMouthChanged(BaseEvent):
    type: Literal[EventType.SPEECH_MOUTH_CHANGED] = EventType.SPEECH_MOUTH_CHANGED
    open: bool


class UserSpeechDetected(BaseEvent):
    type: Literal[EventType.USER_SPEECH_DETECTED] = EventType.USER_SPEECH_DETECTED


class UserSpeechTranscribed(BaseEvent):
    type: Literal[EventType.USER_SPEECH_TRANSCRIBED] = EventType.USER_SPEECH_TRANSCRIBED
    text: str
    language: str | None = None
    duration: float = 0.0


class ScreenChanged(BaseEvent):
    type: Literal[EventType.SCREEN_CHANGED] = EventType.SCREEN_CHANGED
    change_score: float


class ApplicationChanged(BaseEvent):
    type: Literal[EventType.APPLICATION_CHANGED] = EventType.APPLICATION_CHANGED
    application: str
    title: str


class ScreenAnalysisRequested(BaseEvent):
    type: Literal[EventType.SCREEN_ANALYSIS_REQUESTED] = EventType.SCREEN_ANALYSIS_REQUESTED
    reason: str


class ScreenAnalysisCompleted(BaseEvent):
    type: Literal[EventType.SCREEN_ANALYSIS_COMPLETED] = EventType.SCREEN_ANALYSIS_COMPLETED
    summary: str
    application: str
    title: str


class AutonomousActionRequested(BaseEvent):
    type: Literal[EventType.AUTONOMOUS_ACTION_REQUESTED] = EventType.AUTONOMOUS_ACTION_REQUESTED
    action_id: str
    kind: str
    priority: int
    reason: str


class AutonomousActionApproved(BaseEvent):
    type: Literal[EventType.AUTONOMOUS_ACTION_APPROVED] = EventType.AUTONOMOUS_ACTION_APPROVED
    action_id: str
    kind: str
    priority: int
    reason: str


class AutonomousActionRejected(BaseEvent):
    type: Literal[EventType.AUTONOMOUS_ACTION_REJECTED] = EventType.AUTONOMOUS_ACTION_REJECTED
    action_id: str
    kind: str
    priority: int
    reason: str
