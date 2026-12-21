"""Estado global de la aplicación y transiciones válidas."""

from __future__ import annotations

import logging
from enum import StrEnum

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import AppPaused, AppResumed, StateChanged

logger = logging.getLogger(__name__)


class AppState(StrEnum):
    STARTING = "STARTING"
    IDLE = "IDLE"
    LISTENING = "LISTENING"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"
    OBSERVING = "OBSERVING"
    PAUSED = "PAUSED"
    ERROR = "ERROR"
    SHUTTING_DOWN = "SHUTTING_DOWN"


class InvalidTransition(Exception):
    """La transición solicitada no está permitida."""

    def __init__(self, current: AppState, target: AppState) -> None:
        self.current = current
        self.target = target
        super().__init__(f"Transición no válida: {current} -> {target}")


_ACTIVE = {
    AppState.IDLE,
    AppState.LISTENING,
    AppState.THINKING,
    AppState.SPEAKING,
    AppState.OBSERVING,
}

# Desde cualquier estado activo se puede pausar, fallar o apagar.
# PAUSED solo vuelve mediante resume(), salvo apagado o error.
_TRANSITIONS: dict[AppState, set[AppState]] = {
    AppState.STARTING: {AppState.IDLE, AppState.ERROR, AppState.SHUTTING_DOWN},
    AppState.IDLE: {
        AppState.LISTENING,
        AppState.THINKING,
        AppState.SPEAKING,
        AppState.OBSERVING,
        AppState.PAUSED,
        AppState.ERROR,
        AppState.SHUTTING_DOWN,
    },
    AppState.LISTENING: {
        AppState.IDLE,
        AppState.THINKING,
        AppState.PAUSED,
        AppState.ERROR,
        AppState.SHUTTING_DOWN,
    },
    AppState.THINKING: {
        AppState.IDLE,
        AppState.LISTENING,
        AppState.SPEAKING,
        AppState.PAUSED,
        AppState.ERROR,
        AppState.SHUTTING_DOWN,
    },
    AppState.SPEAKING: {
        AppState.IDLE,
        AppState.LISTENING,
        AppState.THINKING,
        AppState.PAUSED,
        AppState.ERROR,
        AppState.SHUTTING_DOWN,
    },
    AppState.OBSERVING: {
        AppState.IDLE,
        AppState.THINKING,
        AppState.PAUSED,
        AppState.ERROR,
        AppState.SHUTTING_DOWN,
    },
    AppState.PAUSED: {AppState.ERROR, AppState.SHUTTING_DOWN},
    AppState.ERROR: {AppState.IDLE, AppState.PAUSED, AppState.SHUTTING_DOWN},
    AppState.SHUTTING_DOWN: set(),
}


class StateManager:
    """Mantiene el estado global y publica sus cambios en el EventBus."""

    def __init__(self, bus: EventBus, source: str = "state_manager") -> None:
        self._bus = bus
        self._source = source
        self._state = AppState.STARTING
        self._state_before_pause: AppState | None = None
        logger.debug("StateManager creado en estado %s", self._state)

    @property
    def state(self) -> AppState:
        return self._state

    @property
    def is_paused(self) -> bool:
        return self._state is AppState.PAUSED

    def can_transition(self, target: AppState) -> bool:
        return target in _TRANSITIONS[self._state]

    async def set_state(self, target: AppState, reason: str | None = None) -> None:
        if target is self._state:
            logger.debug("Estado sin cambios: %s", self._state)
            return
        if not self.can_transition(target):
            logger.error("Transición rechazada: %s -> %s reason=%s", self._state, target, reason)
            raise InvalidTransition(self._state, target)
        previous = self._state
        self._state = target
        if target is not AppState.PAUSED:
            self._state_before_pause = None
        logger.info("Estado %s -> %s reason=%s", previous, target, reason)
        await self._bus.publish(
            StateChanged(
                source=self._source,
                previous=previous.value,
                current=target.value,
                reason=reason,
            )
        )

    async def pause(self) -> None:
        if self._state is AppState.PAUSED:
            logger.debug("La aplicación ya estaba en pausa")
            return
        if self._state not in _ACTIVE and self._state is not AppState.ERROR:
            logger.error("No se puede pausar desde el estado %s", self._state)
            raise InvalidTransition(self._state, AppState.PAUSED)
        previous = self._state
        self._state_before_pause = previous
        self._state = AppState.PAUSED
        logger.info("Aplicación en pausa; estado previo %s", previous)
        await self._bus.publish(
            StateChanged(
                source=self._source,
                previous=previous.value,
                current=AppState.PAUSED.value,
                reason="pause",
            )
        )
        await self._bus.publish(AppPaused(source=self._source, previous_state=previous.value))

    async def resume(self) -> None:
        if self._state is not AppState.PAUSED:
            logger.debug("Reanudación ignorada; estado actual %s", self._state)
            return
        restored = self._state_before_pause or AppState.IDLE
        self._state = restored
        self._state_before_pause = None
        logger.info("Aplicación reanudada; estado restaurado %s", restored)
        await self._bus.publish(
            StateChanged(
                source=self._source,
                previous=AppState.PAUSED.value,
                current=restored.value,
                reason="resume",
            )
        )
        await self._bus.publish(AppResumed(source=self._source, restored_state=restored.value))
