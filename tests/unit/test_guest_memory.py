"""Un invitado no recibe el perfil ni la memoria persistente del propietario."""

from __future__ import annotations

import asyncio

from fakes import FakeLLMClient
from localcompanion.ai.conversation_manager import ConversationManager
from localcompanion.core.config import LLMSettings
from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import BaseEvent, EventType, UserMessage
from localcompanion.core.state_manager import AppState, StateManager
from localcompanion.users.identity import IdentityStore
from localcompanion.users.permissions import can_see_owner_profile, can_use_persistent_memory


class _Memory:
    def __init__(self) -> None:
        self.saved: list[tuple[str, str]] = []
        self.considered: list[str] = []

    def add_message(self, role: str, content: str, **_scope: str) -> None:
        self.saved.append((role, content))

    def relevant(self, query: str, limit: int = 3, **_scope: str) -> list[str]:
        return ["secreto del propietario"]

    def consider_turn(self, user_text: str, **_scope: str) -> None:
        self.considered.append(user_text)


async def test_guest_turn_skips_owner_memory_and_profile(tmp_path) -> None:
    store = IdentityStore(tmp_path / "users.json")
    memory = _Memory()
    client = FakeLLMClient(["[happy] Hola"])
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)

    def persist(platform: str, user_id: str) -> bool:
        return can_use_persistent_memory(store.resolve(platform, user_id))

    def profile(platform: str, user_id: str) -> bool:
        return can_see_owner_profile(store.resolve(platform, user_id))

    manager = ConversationManager(
        bus,
        state,
        client,
        LLMSettings(startup_wait_seconds=0.4, retry_interval_seconds=0.05),
        recent_message_limit=20,
        memory=memory,
        owner_profile="Nombre: Carlos",
        persist_memory=persist,
        show_owner_profile=profile,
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
                text="hola",
                platform="discord",
                user_id="999",
                channel_id="canal",
            )
        )
        async with asyncio.timeout(1):
            await done.wait()
        system = client.last_messages[0].content
        assert "Nombre: Carlos" not in system
        assert "secreto del propietario" not in system
        assert memory.saved == []
        assert memory.considered == []
    finally:
        await manager.close()
        await bus.close()
