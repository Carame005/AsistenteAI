"""Reglas de iniciativa: cuándo un cambio de pantalla merece un comentario."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import Callable
from enum import IntEnum, StrEnum
from uuid import uuid4

from localcompanion.core.config import BehaviorSettings
from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    AIResponseCompleted,
    ApplicationChanged,
    AutonomousActionApproved,
    AutonomousActionRejected,
    AutonomousActionRequested,
    BaseEvent,
    EventType,
    ScreenAnalysisCompleted,
    UserMessage,
    UserSpeechDetected,
    UserSpeechTranscribed,
)
from localcompanion.core.logging_setup import private
from localcompanion.core.state_manager import AppState, StateManager

logger = logging.getLogger(__name__)

_HOUR_SECONDS = 3600.0


class InitiativeKind(StrEnum):
    REACTION = "REACTION"
    COMMENT = "COMMENT"
    QUESTION = "QUESTION"
    CONVERSATION = "CONVERSATION"
    REPLY = "REPLY"


class InitiativePriority(IntEnum):
    """Menor número, mayor prioridad. El usuario siempre gana."""

    USER = 1
    PENDING_REPLY = 2
    SCREEN_EVENT = 3
    SPONTANEOUS = 4
    UNPROMPTED = 5


class BehaviorManager:
    """Decide si un cambio de pantalla puede convertirse en un comentario."""

    def __init__(
        self,
        bus: EventBus,
        state: StateManager,
        settings: BehaviorSettings,
        *,
        initiative_enabled: bool,
        unanswered_mode: str = "backoff",
        observation_enabled: Callable[[], bool],
        request_comment: Callable[[str, str], bool],
        cancel_comment: Callable[[], object],
        clock: Callable[[], float] | None = None,
        defer_spontaneous: Callable[[], bool] | None = None,
    ) -> None:
        self._bus = bus
        self._state = state
        self._settings = settings
        self.initiative_enabled = initiative_enabled
        self.unanswered_mode = (
            unanswered_mode if unanswered_mode in {"backoff", "steady"} else "backoff"
        )
        self._observation_enabled = observation_enabled
        self._request_comment = request_comment
        self._cancel_comment = cancel_comment
        self._defer_spontaneous = defer_spontaneous
        self._clock = clock or time.monotonic
        self._pending_application: str | None = None
        self._last_commented_summary = ""
        self._last_global = 0.0
        self._event_times: dict[str, float] = {}
        self._approved_at: deque[float] = deque()
        self._last_user_activity = 0.0
        self._last_interaction = 0.0
        self._unanswered = 0
        self._last_summary = ""
        self._spontaneous_active = False
        self._idle_task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._bus.subscribe(EventType.APPLICATION_CHANGED, self._on_application)
        self._bus.subscribe(EventType.SCREEN_ANALYSIS_COMPLETED, self._on_screen)
        self._bus.subscribe(EventType.USER_MESSAGE, self._on_user)
        self._bus.subscribe(EventType.USER_SPEECH_DETECTED, self._on_speech)
        self._bus.subscribe(EventType.USER_SPEECH_TRANSCRIBED, self._on_speech_text)
        self._bus.subscribe(EventType.AI_RESPONSE_COMPLETED, self._on_response)
        self._last_interaction = self._clock()
        self._idle_task = asyncio.create_task(self._idle_loop(), name="behavior-idle")
        logger.debug(
            "BehaviorManager suscrito; iniciativa=%s sin_respuesta=%s",
            self.initiative_enabled,
            self.unanswered_mode,
        )

    def close(self) -> None:
        self._stop_idle()
        logger.debug("BehaviorManager cerrado")

    async def aclose(self) -> None:
        """Cierra la iniciativa y espera a que el temporizador de silencio termine."""
        task = self._stop_idle()
        if task is not None:
            try:
                await task
            except asyncio.CancelledError:
                pass
        logger.debug("BehaviorManager cerrado")

    def _stop_idle(self) -> asyncio.Task[None] | None:
        self._bus.unsubscribe(EventType.APPLICATION_CHANGED, self._on_application)
        self._bus.unsubscribe(EventType.SCREEN_ANALYSIS_COMPLETED, self._on_screen)
        self._bus.unsubscribe(EventType.USER_MESSAGE, self._on_user)
        self._bus.unsubscribe(EventType.USER_SPEECH_DETECTED, self._on_speech)
        self._bus.unsubscribe(EventType.USER_SPEECH_TRANSCRIBED, self._on_speech_text)
        self._bus.unsubscribe(EventType.AI_RESPONSE_COMPLETED, self._on_response)
        task = self._idle_task
        self._idle_task = None
        if task is not None:
            task.cancel()
        return task

    def set_initiative(self, enabled: bool) -> None:
        self.initiative_enabled = enabled
        logger.info("Iniciativa enabled=%s", enabled)

    def set_unanswered_mode(self, mode: str) -> None:
        if mode not in {"backoff", "steady"}:
            logger.warning("Modo sin respuesta ignorado: %s", mode)
            return
        self.unanswered_mode = mode
        logger.info("Modo sin respuesta=%s", mode)

    def note_user_activity(self) -> None:
        now = self._clock()
        self._last_user_activity = now
        self._last_interaction = now
        self._unanswered = 0

    async def _on_application(self, event: BaseEvent) -> None:
        if isinstance(event, ApplicationChanged):
            self._pending_application = event.application

    async def _on_screen(self, event: BaseEvent) -> None:
        if not isinstance(event, ScreenAnalysisCompleted):
            return
        self._last_summary = event.summary
        application = self._pending_application or event.application
        reacted_to_app = self._pending_application is not None
        self._pending_application = None
        if reacted_to_app:
            kind = InitiativeKind.REACTION
            priority = InitiativePriority.SCREEN_EVENT
        else:
            change = summary_change(self._last_commented_summary, event.summary)
            if change < self._settings.min_summary_change and not self._periodic_comment_due():
                logger.debug("Cambio de pantalla menor; no se comenta change=%.2f", change)
                return
            kind = InitiativeKind.COMMENT
            priority = InitiativePriority.SPONTANEOUS
        await self._consider(kind, priority, application, event.summary)

    async def _on_user(self, event: BaseEvent) -> None:
        if isinstance(event, UserMessage):
            self.note_user_activity()
            await self._yield_to_user()

    async def _on_speech(self, event: BaseEvent) -> None:
        if isinstance(event, UserSpeechDetected):
            self.note_user_activity()
            await self._yield_to_user()

    async def _on_speech_text(self, event: BaseEvent) -> None:
        if isinstance(event, UserSpeechTranscribed):
            self.note_user_activity()

    async def _on_response(self, event: BaseEvent) -> None:
        if isinstance(event, AIResponseCompleted):
            self._spontaneous_active = False
            self._last_interaction = self._clock()

    async def _idle_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(1)
                await self.check_idle()
        except asyncio.CancelledError:
            logger.debug("Temporizador de silencio detenido")
            raise

    def _current_idle_interval(self) -> float:
        """Intervalo de silencio vigente. En backoff crece si el usuario no responde."""
        base = self._settings.idle_initiative_seconds
        if self.unanswered_mode != "backoff" or base <= 0:
            return base
        extra = self._unanswered - self._settings.max_unanswered_initiatives
        if extra < 0:
            return base
        interval = base * (2 ** (extra + 1))
        return min(interval, self._settings.max_idle_backoff_seconds)

    async def check_idle(self) -> None:
        if self._settings.idle_initiative_seconds <= 0:
            return
        interval = self._current_idle_interval()
        if self._clock() - self._last_interaction < interval:
            return
        logger.debug(
            "Silencio de iniciativa; intervalo=%.0f s sin_respuesta=%s modo=%s",
            interval,
            self._unanswered,
            self.unanswered_mode,
        )
        self._last_interaction = self._clock()
        if self._observation_enabled():
            await self._consider(
                InitiativeKind.COMMENT,
                InitiativePriority.SPONTANEOUS,
                "idle",
                self._last_summary,
                reason="silencio",
                skip_global_cooldown=True,
            )
            return
        await self._consider(
            InitiativeKind.CONVERSATION,
            InitiativePriority.UNPROMPTED,
            "idle",
            "",
            reason="silencio",
            skip_global_cooldown=True,
        )

    async def _yield_to_user(self) -> None:
        if not self._spontaneous_active:
            return
        logger.info("Comentario autónomo cancelado por actividad del usuario")
        result = self._cancel_comment()
        if hasattr(result, "__await__"):
            await result
        self._spontaneous_active = False

    async def _consider(
        self,
        kind: InitiativeKind,
        priority: InitiativePriority,
        application: str,
        summary: str,
        *,
        reason: str = "cambio_de_pantalla",
        skip_global_cooldown: bool = False,
    ) -> None:
        action_id = uuid4().hex
        await self._bus.publish(
            AutonomousActionRequested(
                source="behavior_manager",
                action_id=action_id,
                kind=kind.value,
                priority=int(priority),
                reason=reason,
            )
        )
        rejection = self._rejection(
            kind,
            application,
            skip_global_cooldown=skip_global_cooldown,
            skip_spacing=reason == "silencio",
        )
        if rejection is not None:
            await self._bus.publish(
                AutonomousActionRejected(
                    source="behavior_manager",
                    action_id=action_id,
                    kind=kind.value,
                    priority=int(priority),
                    reason=rejection,
                )
            )
            logger.debug("Iniciativa rechazada kind=%s reason=%s", kind, rejection)
            return
        started = self._request_comment(kind.value, summary)
        if not started:
            await self._bus.publish(
                AutonomousActionRejected(
                    source="behavior_manager",
                    action_id=action_id,
                    kind=kind.value,
                    priority=int(priority),
                    reason="conversacion_ocupada",
                )
            )
            return
        now = self._clock()
        self._last_global = now
        self._event_times[f"{application}:{kind.value}"] = now
        self._approved_at.append(now)
        self._last_commented_summary = summary
        self._last_interaction = now
        if kind is InitiativeKind.REACTION:
            self._unanswered = 0
        else:
            self._unanswered += 1
        self._spontaneous_active = True
        await self._bus.publish(
            AutonomousActionApproved(
                source="behavior_manager",
                action_id=action_id,
                kind=kind.value,
                priority=int(priority),
                reason=reason,
            )
        )
        logger.info("Iniciativa aprobada kind=%s resumen=%s", kind, private(summary))

    def _rejection(
        self,
        kind: InitiativeKind,
        application: str,
        *,
        skip_global_cooldown: bool = False,
        skip_spacing: bool = False,
    ) -> str | None:
        if not self.initiative_enabled:
            return "iniciativa_desactivada"
        screen_action = kind in {InitiativeKind.REACTION, InitiativeKind.COMMENT}
        if screen_action and not self._observation_enabled():
            return "observacion_apagada"
        if self._state.is_paused:
            return "en_pausa"
        if self._defer_spontaneous is not None and self._defer_spontaneous():
            return "gpu_ocupada"
        if self._state.state is not AppState.IDLE:
            return "estado_no_idle"
        now = self._clock()
        grace = self._settings.user_activity_grace_seconds
        if self._last_user_activity and now - self._last_user_activity < grace:
            return "usuario_activo"
        if (
            not skip_spacing
            and self.unanswered_mode == "backoff"
            and kind is InitiativeKind.COMMENT
            and self._settings.idle_initiative_seconds > 0
            and self._last_interaction
            and now - self._last_interaction < self._current_idle_interval()
        ):
            logger.debug(
                "Comentario espaciado; intervalo=%.0f s sin_respuesta=%s",
                self._current_idle_interval(),
                self._unanswered,
            )
            return "espaciado"
        if (
            not skip_global_cooldown
            and self._last_global
            and now - self._last_global < self._settings.global_cooldown_seconds
        ):
            return "cooldown_global"
        if not skip_global_cooldown:
            key = f"{application}:{kind.value}"
            last_event = self._event_times.get(key)
            if last_event is not None and now - last_event < self._settings.event_cooldown_seconds:
                return "cooldown_evento"
        self._prune(now)
        hourly_limit = self._settings.max_spontaneous_actions_per_hour
        if hourly_limit > 0 and len(self._approved_at) >= hourly_limit:
            return "limite_horario"
        return None

    def _periodic_comment_due(self) -> bool:
        interval = self._settings.periodic_comment_seconds
        if interval <= 0 or not self._last_global:
            return False
        return self._clock() - self._last_global >= interval

    def _prune(self, now: float) -> None:
        while self._approved_at and now - self._approved_at[0] >= _HOUR_SECONDS:
            self._approved_at.popleft()


def summary_change(previous: str, current: str) -> float:
    """Diferencia textual entre 0 (igual) y 1 (sin palabras en común)."""
    if previous == current:
        return 0.0
    if not previous:
        return 1.0
    left = set(previous.lower().split())
    right = set(current.lower().split())
    if not left and not right:
        return 0.0
    union = left | right
    return 1.0 - (len(left & right) / len(union))
