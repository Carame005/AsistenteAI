"""Pruebas del gestor de conversación."""

from __future__ import annotations

import asyncio

from fakes import FakeLLMClient, unavailable
from localcompanion.ai.conversation_manager import ConversationManager, _spontaneous_instruction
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


async def _ready(client: FakeLLMClient, screen_image=None):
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
        screen_image=screen_image,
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
        assert client.last_messages[0].role == "system"
        assert "Iniciativa autónoma" not in client.last_messages[0].content
        assert client.last_messages[-1].role == "user"
        assert "Contexto observado, solo de apoyo:" in client.last_messages[-1].content
        assert "Aplicación: code.exe" in client.last_messages[-1].content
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


async def test_empty_response_is_not_stored() -> None:
    client = FakeLLMClient(["[happy]"])
    bus, _state, manager = await _ready(client)
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await done.wait()
        assert [item.role for item in manager.context.messages] == ["user"]
        assert manager.context.messages[0].content == "hola"
    finally:
        await manager.close()
        await bus.close()


async def test_spontaneous_turn_sends_screen_image() -> None:
    client = FakeLLMClient(["[happy] Veo el juego"])
    bus, _state, manager = await _ready(client, screen_image=lambda: b"jpeg")
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        assert manager.request_spontaneous("COMMENT", "pantalla")
        async with asyncio.timeout(1):
            await done.wait()
        assert client.seen_images == [(b"jpeg",)]
        assert client.last_messages[-1].images == (b"jpeg",)
    finally:
        await manager.close()
        await bus.close()


async def test_user_turn_sends_image_only_when_asking_about_screen() -> None:
    client = FakeLLMClient(["[happy] Un menú"])
    bus, _state, manager = await _ready(client, screen_image=lambda: b"jpeg")
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await done.wait()
        assert client.seen_images == [()]
        done.clear()
        await bus.publish(UserMessage(source="test", text="¿qué ves en la pantalla?"))
        async with asyncio.timeout(1):
            await done.wait()
        assert client.seen_images[-1] == (b"jpeg",)
    finally:
        await manager.close()
        await bus.close()


async def test_image_failure_retries_without_vision() -> None:
    client = FakeLLMClient(["[happy] Sin imagen"])
    client.fail_with_image = True
    bus, _state, manager = await _ready(client, screen_image=lambda: b"jpeg")
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        assert manager.request_spontaneous("COMMENT", "pantalla")
        async with asyncio.timeout(1):
            await done.wait()
        assert client.calls == 2
        assert client.seen_images == [(b"jpeg",), ()]
        assert manager.context.messages[-1].content == "Sin imagen"
    finally:
        await manager.close()
        await bus.close()


def test_spontaneous_instruction_is_concrete_and_avoids_repeats() -> None:
    comment = _spontaneous_instruction(
        "COMMENT", "Aplicación: isaac.exe", ("Ese enemigo no me gusta",)
    )
    assert "Parece que" in comment
    assert "Veo que" in comment
    assert "No nombres el juego ni la aplicación." in comment
    assert "No uses emojis." in comment
    assert "solo de apoyo" in comment
    assert "Ese enemigo no me gusta" in comment
    assert "Aplicación: isaac.exe" in comment
    reaction = _spontaneous_instruction("REACTION", "Aplicación: chrome.exe", ())
    assert "Puedes mencionar brevemente a qué ha cambiado el usuario." in reaction
    assert "No nombres el juego ni la aplicación." not in reaction


async def test_spontaneous_comment_is_remembered_for_the_next_one() -> None:
    client = FakeLLMClient(["[happy] Ese enemigo no me gusta"])
    bus, _state, manager = await _ready(client)
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        assert manager.request_spontaneous("COMMENT", "sala")
        async with asyncio.timeout(1):
            await done.wait()
        done.clear()
        client.chunks = ["[happy] ¿Llegas con esa vida?"]
        assert manager.request_spontaneous("COMMENT", "sala")
        async with asyncio.timeout(1):
            await done.wait()
        assert "Ese enemigo no me gusta" in client.last_messages[-1].content
        assert "No nombres el juego ni la aplicación." in client.last_messages[-1].content
    finally:
        await manager.close()
        await bus.close()


def test_restore_messages_skips_empty() -> None:
    manager = ConversationManager(
        EventBus(),
        StateManager(EventBus()),
        FakeLLMClient(),
        LLMSettings(),
        recent_message_limit=20,
    )
    manager.restore_messages([("user", "hola"), ("assistant", "  "), ("assistant", "hey")])
    assert [item.content for item in manager.context.messages] == ["hola", "hey"]
