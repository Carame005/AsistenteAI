"""Pruebas del gestor de conversación."""

from __future__ import annotations

import asyncio

from fakes import FakeLLMClient, unavailable
from localcompanion.ai.conversation_manager import ConversationManager
from localcompanion.core.config import LLMSettings
from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    AIResponseCompleted,
    BaseEvent,
    ErrorOccurred,
    EventType,
    UserMessage,
)
from localcompanion.core.state_manager import AppState, StateManager


async def _ready(client: FakeLLMClient):
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    manager = ConversationManager(
        bus,
        state,
        client,
        LLMSettings(),
        recent_message_limit=20,
    )
    manager.start()
    return bus, state, manager


async def test_full_turn_streams_and_returns_to_idle() -> None:
    client = FakeLLMClient(["[happy] Ho", "la"])
    bus, state, manager = await _ready(client)
    completed: list[AIResponseCompleted] = []
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, AIResponseCompleted)
        completed.append(event)
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await done.wait()
        assert completed[0].text == "Hola"
        assert completed[0].cancelled is False
        assert state.state is AppState.IDLE
        assert manager.pending_text is None
        assert [item.content for item in manager.context.messages] == ["hola", "Hola"]
    finally:
        await manager.close()
        await bus.close()


async def test_failure_keeps_user_message_and_retry_succeeds() -> None:
    client = FakeLLMClient(error=unavailable())
    bus, state, manager = await _ready(client)
    errors: list[ErrorOccurred] = []
    failed = asyncio.Event()
    done = asyncio.Event()

    async def on_error(event: BaseEvent) -> None:
        assert isinstance(event, ErrorOccurred)
        errors.append(event)
        failed.set()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.ERROR_OCCURRED, on_error)
    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await failed.wait()
        assert manager.pending_text == "hola"
        assert manager.context.messages[0].content == "hola"
        assert state.state is AppState.IDLE
        client.error = None
        client.chunks = ["recuperado"]
        await manager.retry()
        async with asyncio.timeout(1):
            await done.wait()
        assert manager.pending_text is None
        assert manager.context.messages[-1].content == "recuperado"
        assert client.calls == 2
    finally:
        await manager.close()
        await bus.close()


async def test_spontaneous_comment_is_not_stored_as_user_message() -> None:
    client = FakeLLMClient(["[happy] Veo el editor"])
    bus, state, manager = await _ready(client)
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        assert manager.request_spontaneous("COMMENT", "Aplicación: code.exe")
        async with asyncio.timeout(1):
            await done.wait()
        assert [item.role for item in manager.context.messages] == ["assistant"]
        assert manager.context.messages[0].content == "Veo el editor"
        assert state.state is AppState.IDLE
    finally:
        await manager.close()
        await bus.close()


async def test_user_message_replaces_spontaneous_turn() -> None:
    client = FakeLLMClient(hang=True)
    bus, _state, manager = await _ready(client)
    try:
        assert manager.request_spontaneous("REACTION", "pantalla")
        await client.started.wait()
        client.hang = False
        client.chunks = ["[happy] Hola"]
        done = asyncio.Event()

        async def on_done(event: BaseEvent) -> None:
            assert isinstance(event, AIResponseCompleted)
            if not event.cancelled:
                done.set()

        bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await done.wait()
        assert manager.context.messages[-1].content == "Hola"
        assert any(item.content == "hola" for item in manager.context.messages)
    finally:
        await manager.close()
        await bus.close()


async def test_cancel_stops_stream() -> None:
    client = FakeLLMClient(hang=True)
    bus, _state, manager = await _ready(client)
    completed: list[AIResponseCompleted] = []
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, AIResponseCompleted)
        completed.append(event)
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        await client.started.wait()
        await manager.cancel()
        async with asyncio.timeout(1):
            await done.wait()
        assert completed[0].cancelled is True
    finally:
        await manager.close()
        await bus.close()
