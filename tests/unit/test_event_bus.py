"""Pruebas del EventBus."""

from __future__ import annotations

import asyncio

import pytest

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import BaseEvent, ErrorOccurred, EventType, StateChanged


def _state_event() -> StateChanged:
    return StateChanged(source="test", previous="STARTING", current="IDLE")


@pytest.fixture
async def bus():
    event_bus = EventBus(maxsize=8)
    event_bus.start()
    try:
        yield event_bus
    finally:
        await event_bus.close()


async def test_subscribe_and_publish(bus: EventBus) -> None:
    received: list[BaseEvent] = []
    done = asyncio.Event()

    async def handler(event: BaseEvent) -> None:
        received.append(event)
        done.set()

    bus.subscribe(EventType.STATE_CHANGED, handler)
    await bus.publish(_state_event())
    async with asyncio.timeout(1):
        await done.wait()
    assert received[0].type is EventType.STATE_CHANGED


async def test_unsubscribe_stops_delivery(bus: EventBus) -> None:
    received: list[BaseEvent] = []

    async def handler(event: BaseEvent) -> None:
        received.append(event)

    bus.subscribe(EventType.STATE_CHANGED, handler)
    bus.unsubscribe(EventType.STATE_CHANGED, handler)
    await bus.publish(_state_event())
    await asyncio.sleep(0.05)
    assert received == []


async def test_failed_handler_does_not_stop_bus(bus: EventBus) -> None:
    received: list[str] = []
    errors: list[ErrorOccurred] = []
    healthy_done = asyncio.Event()
    error_done = asyncio.Event()

    async def failing(event: BaseEvent) -> None:
        raise RuntimeError("fallo de prueba")

    async def healthy(event: BaseEvent) -> None:
        received.append(event.type.value)
        healthy_done.set()

    async def on_error(event: BaseEvent) -> None:
        assert isinstance(event, ErrorOccurred)
        errors.append(event)
        error_done.set()

    bus.subscribe(EventType.STATE_CHANGED, failing)
    bus.subscribe(EventType.STATE_CHANGED, healthy)
    bus.subscribe(EventType.ERROR_OCCURRED, on_error)
    await bus.publish(_state_event())
    async with asyncio.timeout(1):
        await healthy_done.wait()
        await error_done.wait()
    assert received == ["STATE_CHANGED"]
    assert errors[0].error_type == "RuntimeError"
    assert errors[0].origin.endswith("failing")


async def test_error_handler_failure_is_not_republished(bus: EventBus) -> None:
    calls = {"count": 0}
    done = asyncio.Event()

    async def bad_error_handler(event: BaseEvent) -> None:
        calls["count"] += 1
        done.set()
        raise RuntimeError("handler de error roto")

    bus.subscribe(EventType.ERROR_OCCURRED, bad_error_handler)
    await bus.publish(
        ErrorOccurred(
            source="test",
            message="original",
            error_type="Example",
            origin="test",
        )
    )
    async with asyncio.timeout(1):
        await done.wait()
    await asyncio.sleep(0.05)
    assert calls["count"] == 1


async def test_full_queue_drops_event(caplog) -> None:
    bus = EventBus(maxsize=1)
    bus.start()
    gate = asyncio.Event()
    entered = asyncio.Event()

    async def blocker(event: BaseEvent) -> None:
        entered.set()
        await gate.wait()

    bus.subscribe(EventType.STATE_CHANGED, blocker)
    try:
        await bus.publish(_state_event())
        await entered.wait()
        await bus.publish(_state_event())
        with caplog.at_level("WARNING"):
            await bus.publish(_state_event())
        assert "Cola de eventos llena" in caplog.text
    finally:
        gate.set()
        await bus.close()


async def test_queued_handler_lets_the_next_event_through(bus: EventBus) -> None:
    started = asyncio.Event()
    release = asyncio.Event()
    later = asyncio.Event()

    async def enqueue_io(event: BaseEvent) -> None:
        started.set()

        async def slow_io() -> None:
            await release.wait()

        asyncio.create_task(slow_io())

    async def on_later(event: BaseEvent) -> None:
        later.set()

    bus.subscribe(EventType.STATE_CHANGED, enqueue_io)
    bus.subscribe(EventType.STATE_CHANGED, on_later)
    await bus.publish(_state_event())
    async with asyncio.timeout(1):
        await started.wait()
        await later.wait()
    assert not release.is_set()
    release.set()


async def test_pending_counts_events_waiting_in_the_queue() -> None:
    bus = EventBus(maxsize=8)
    bus.start()
    gate = asyncio.Event()
    entered = asyncio.Event()

    async def blocker(event: BaseEvent) -> None:
        entered.set()
        await gate.wait()

    bus.subscribe(EventType.STATE_CHANGED, blocker)
    try:
        await bus.publish(_state_event())
        await entered.wait()
        await bus.publish(_state_event())
        assert bus.pending >= 1
    finally:
        gate.set()
        await bus.close()


async def test_close_stops_accepting_events() -> None:
    bus = EventBus()
    bus.start()
    received: list[BaseEvent] = []

    async def handler(event: BaseEvent) -> None:
        received.append(event)

    bus.subscribe(EventType.STATE_CHANGED, handler)
    await bus.publish(_state_event())
    await bus.close()
    assert bus.closed
    await bus.publish(_state_event())
    await asyncio.sleep(0.05)
    assert len(received) == 1
    assert bus._dispatcher is None
