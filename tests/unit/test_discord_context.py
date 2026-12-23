"""Un turno de Discord no usa el historial ni la pantalla del escritorio."""

from __future__ import annotations

import asyncio

from fakes import FakeLLMClient
from localcompanion.ai.conversation_manager import ConversationManager
from localcompanion.core.config import LLMSettings
from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import BaseEvent, EventType, UserMessage
from localcompanion.core.state_manager import AppState, StateManager


async def test_discord_turn_does_not_see_desktop_history() -> None:
    client = FakeLLMClient(["[happy] Vale", "[happy] Hola"])
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    manager = ConversationManager(
        bus,
        state,
        client,
        LLMSettings(startup_wait_seconds=0.4, retry_interval_seconds=0.05),
        recent_message_limit=20,
        owner_profile="Nombre: Carlos",
        screen_image=lambda: b"imagen",
        identity_image=lambda: b"retrato",
    )
    manager.start()
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="secreto del escritorio"))
        async with asyncio.timeout(1):
            await done.wait()
        done.clear()
        await state.set_state(AppState.IDLE)
        await bus.publish(
            UserMessage(
                source="test",
                text="hola desde discord",
                platform="discord",
                user_id="42",
                channel_id="100",
            )
        )
        async with asyncio.timeout(1):
            await done.wait()
        contents = [message.content for message in client.last_messages]
        joined = "\n".join(contents)
        assert "hola desde discord" in joined
        assert "secreto del escritorio" not in joined
        assert "Nombre: Carlos" not in joined
        assert all(message.images == () for message in client.last_messages)
    finally:
        await manager.close()
        await bus.close()


async def test_two_discord_users_do_not_share_history() -> None:
    client = FakeLLMClient(["[happy] Uno", "[happy] Dos"])
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    manager = ConversationManager(
        bus,
        state,
        client,
        LLMSettings(startup_wait_seconds=0.4, retry_interval_seconds=0.05),
        recent_message_limit=20,
    )
    manager.start()
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(
            UserMessage(
                source="test",
                text="secreto de ana",
                platform="discord",
                user_id="7",
                channel_id="100",
            )
        )
        async with asyncio.timeout(1):
            await done.wait()
        done.clear()
        await state.set_state(AppState.IDLE)
        await bus.publish(
            UserMessage(
                source="test",
                text="hola luis",
                platform="discord",
                user_id="8",
                channel_id="100",
            )
        )
        async with asyncio.timeout(1):
            await done.wait()
        joined = "\n".join(message.content for message in client.last_messages)
        assert "hola luis" in joined
        assert "secreto de ana" not in joined
    finally:
        await manager.close()
        await bus.close()
