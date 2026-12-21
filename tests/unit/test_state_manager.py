"""Pruebas del StateManager."""

from __future__ import annotations

import pytest

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import AppPaused, AppResumed, BaseEvent, EventType, StateChanged
from localcompanion.core.state_manager import AppState, InvalidTransition, StateManager


@pytest.fixture
async def manager():
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    try:
        yield state, bus
    finally:
        await bus.close()


async def test_valid_transition_publishes_state_changed(manager) -> None:
    state, bus = manager
    seen: list[StateChanged] = []

    async def handler(event: BaseEvent) -> None:
        assert isinstance(event, StateChanged)
        seen.append(event)

    bus.subscribe(EventType.STATE_CHANGED, handler)
    await state.set_state(AppState.IDLE, reason="test")
    await _drain(bus)
    assert state.state is AppState.IDLE
    assert seen[0].previous == "STARTING"
    assert seen[0].current == "IDLE"


async def test_invalid_transition_raises(manager) -> None:
    state, _bus = manager
    with pytest.raises(InvalidTransition):
        await state.set_state(AppState.SPEAKING)
    assert state.state is AppState.STARTING


async def test_pause_and_resume_restore_previous_state(manager) -> None:
    state, bus = manager
    paused: list[AppPaused] = []
    resumed: list[AppResumed] = []

    async def on_pause(event: BaseEvent) -> None:
        assert isinstance(event, AppPaused)
        paused.append(event)

    async def on_resume(event: BaseEvent) -> None:
        assert isinstance(event, AppResumed)
        resumed.append(event)

    bus.subscribe(EventType.APP_PAUSED, on_pause)
    bus.subscribe(EventType.APP_RESUMED, on_resume)

    await state.set_state(AppState.IDLE)
    await state.set_state(AppState.LISTENING)
    await state.pause()
    assert state.state is AppState.PAUSED
    await state.resume()
    await _drain(bus)

    assert state.state is AppState.LISTENING
    assert paused[0].previous_state == "LISTENING"
    assert resumed[0].restored_state == "LISTENING"


async def _drain(bus: EventBus) -> None:
    await bus._queue.join()
