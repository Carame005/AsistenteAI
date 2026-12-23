"""Memoria separada por usuario y consentimiento."""

from __future__ import annotations

from pathlib import Path

from localcompanion.integrations.discord_policy import consent_command
from localcompanion.memory.database import Database
from localcompanion.memory.memory_manager import MemoryManager
from localcompanion.users.identity import IdentityStore
from localcompanion.users.permissions import can_use_persistent_memory


def test_memories_stay_with_their_user(tmp_path: Path) -> None:
    memory = MemoryManager(Database(tmp_path / "memory.sqlite3"), enabled=True, recent_limit=20)
    memory.start_session()
    memory.add_memory("Carlos usa Godot", user_id="user_carlos")
    memory.add_memory("Ana usa Blender", user_id="user_discord_7")
    memory.add_message("user", "hola escritorio")
    memory.add_message("user", "hola discord", user_id="user_discord_7", platform="discord")
    try:
        assert memory.relevant("Godot") == ["[contexto/hecho] Carlos usa Godot"]
        assert memory.relevant("Godot", user_id="user_discord_7") == []
        assert memory.relevant("Blender", user_id="user_discord_7") == [
            "[contexto/hecho] Ana usa Blender"
        ]
        assert memory.recent_messages() == [("user", "hola escritorio")]
        assert [record.content for record in memory.list_memories()] == ["Carlos usa Godot"]
        memory.add_memory("Luis usa Unity", user_id="user_discord_8")
        assert memory.relevant("Unity", user_id="user_discord_7") == []
        assert memory.relevant("Blender", user_id="user_discord_8") == []
    finally:
        memory.close()


def test_consent_is_required_and_forget_is_local(tmp_path: Path) -> None:
    memory = MemoryManager(Database(tmp_path / "memory.sqlite3"), enabled=True, recent_limit=20)
    try:
        assert memory.has_consent("user_carlos")
        assert not memory.has_consent("user_discord_7")
        memory.set_consent("user_discord_7", True)
        assert memory.has_consent("user_discord_7")
        memory.add_memory("Ana usa Blender", user_id="user_discord_7")
        memory.add_memory("Carlos usa Godot")
        memory.forget_user("user_discord_7")
        assert memory.list_memories("user_discord_7") == []
        assert not memory.has_consent("user_discord_7")
        assert memory.list_memories()[0].content == "Carlos usa Godot"
    finally:
        memory.close()


def test_consent_promotes_discord_identity(tmp_path: Path) -> None:
    store = IdentityStore(tmp_path / "users.json")
    temporary = store.resolve("discord", "77")
    assert temporary.temporary
    assert not can_use_persistent_memory(temporary)
    saved = store.accept_discord_memory("77", "Ana")
    assert saved.internal_id == "user_discord_77"
    assert saved.display_name == "Ana"
    assert not saved.temporary
    assert can_use_persistent_memory(saved)
    reloaded = IdentityStore(tmp_path / "users.json")
    assert reloaded.resolve("discord", "77").internal_id == "user_discord_77"


def test_consent_phrases() -> None:
    assert consent_command("Acepto memoria") == "accept"
    assert consent_command("no guardes mi memoria") == "decline"
    assert consent_command("Borra mi memoria.") == "forget"
    assert consent_command("hola") == ""
