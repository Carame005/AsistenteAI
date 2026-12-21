"""Pruebas del scheduler."""

from __future__ import annotations

import asyncio

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import BaseEvent, ErrorOccurred, EventType
from localcompanion.core.scheduler import Scheduler


async def test_periodic_job_runs() -> None:
    bus = EventBus()
    bus.start()
    paused = False
    scheduler = Scheduler(bus, is_paused=lambda: paused)
    calls = {"count": 0}

    async def job() -> None:
        calls["count"] += 1

    scheduler.every("tick", 0.03, job)
    try:
        await asyncio.sleep(0.11)
        assert calls["count"] >= 2
    finally:
        await scheduler.shutdown()
        await bus.close()


async def test_periodic_job_skipped_while_paused() -> None:
    bus = EventBus()
    bus.start()
    paused = True
    scheduler = Scheduler(bus, is_paused=lambda: paused)
    calls = {"count": 0}

    async def job() -> None:
        calls["count"] += 1

    scheduler.every("tick", 0.03, job)
    try:
        await asyncio.sleep(0.1)
        assert calls["count"] == 0
    finally:
        await scheduler.shutdown()
        await bus.close()


async def test_job_error_is_published() -> None:
    bus = EventBus()
    bus.start()
    errors: list[ErrorOccurred] = []
    received = asyncio.Event()

    async def on_error(event: BaseEvent) -> None:
        assert isinstance(event, ErrorOccurred)
        errors.append(event)
        received.set()

    bus.subscribe(EventType.ERROR_OCCURRED, on_error)
    scheduler = Scheduler(bus, is_paused=lambda: False)

    async def job() -> None:
        raise ValueError("job roto")

    scheduler.once("boom", 0.01, job)
    try:
        async with asyncio.timeout(1):
            await received.wait()
        assert len(errors) == 1
        assert errors[0].origin == "boom"
        assert errors[0].error_type == "ValueError"
    finally:
        await scheduler.shutdown()
        await bus.close()


async def test_shutdown_cancels_jobs() -> None:
    bus = EventBus()
    bus.start()
    scheduler = Scheduler(bus, is_paused=lambda: False)
    started = asyncio.Event()

    async def job() -> None:
        started.set()
        await asyncio.sleep(10)

    scheduler.every("slow", 0.01, job)
    await started.wait()
    await scheduler.shutdown()
    assert scheduler._tasks == {}
    pending = [task for task in asyncio.all_tasks() if task.get_name() == "job:slow"]
    assert pending == []
    await bus.close()
