"""Pruebas del perfil del propietario."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fakes import FakeLLMClient
from localcompanion.ai.conversation_manager import ConversationManager
from localcompanion.ai.user_profile import load_owner_profile, owner_profile_prompt
from localcompanion.core.config import LLMSettings
from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import AIResponseCompleted, BaseEvent, EventType, UserMessage
from localcompanion.core.state_manager import AppState, StateManager
from localcompanion.personality.personality_engine import load_prompt_fragments


def test_owner_profile_file_is_separate_from_personality() -> None:
    profile = load_owner_profile(Path("config/profiles/carlos.md"))
    personality = "\n".join(load_prompt_fragments(Path("config/AIRI_SYSTEM_PROMPT.MD")))
    assert "Nombre: Carlos" in profile
    assert "Godot" in profile
    assert "Iniciativa moderada" in profile
    assert "Nombre: Carlos" not in personality
    assert "Eres Airi" in personality
    assert "Eres Airi" not in profile


def test_missing_profile_returns_empty(tmp_path: Path) -> None:
    assert load_owner_profile(tmp_path / "no-existe.md") == ""
    assert owner_profile_prompt("") == ""


async def test_desktop_turn_receives_owner_profile() -> None:
    profile = load_owner_profile(Path("config/profiles/carlos.md"))
    client = FakeLLMClient(["[happy] Vale"])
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
        owner_profile=profile,
    )
    manager.start()
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="explícame un bucle"))
        async with asyncio.timeout(1):
            await done.wait()
        system = client.last_messages[0].content
        assert "Perfil del usuario" in system
        assert "Nombre: Carlos" in system
        assert "Ejemplos prácticos" in system
        assert "Eres LocalCompanion" in system or "Eres Airi" in system
    finally:
        await manager.close()
        await bus.close()


async def test_other_platform_does_not_receive_owner_profile() -> None:
    client = FakeLLMClient(["[happy] Hola"])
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
        owner_profile="Nombre: Carlos\nProyectos: LocalCompanion",
    )
    manager.start()
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, AIResponseCompleted)
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(
            UserMessage(
                source="test",
                text="hola",
                platform="discord",
                user_id="user_otro",
                channel_id="canal",
            )
        )
        async with asyncio.timeout(1):
            await done.wait()
        system = client.last_messages[0].content
        assert "Nombre: Carlos" not in system
        assert "Perfil del usuario" not in system
    finally:
        await manager.close()
        await bus.close()
