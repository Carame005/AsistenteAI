"""Pruebas de la memoria persistente."""

from __future__ import annotations

from pathlib import Path

from localcompanion.memory.database import Database
from localcompanion.memory.memory_manager import MemoryManager


def _manager(path: Path, *, enabled: bool = True, limit: int = 20) -> MemoryManager:
    memory = MemoryManager(Database(path), enabled=enabled, recent_limit=limit)
    memory.start_session()
    return memory


def test_memory_survives_reopen(tmp_path: Path) -> None:
    path = tmp_path / "memory.sqlite3"
    first = _manager(path)
    first.add_memory("El usuario prefiere respuestas cortas")
    first.close()

    second = _manager(path)
    texts = [record.content for record in second.list_memories()]
    second.close()
    assert texts == ["El usuario prefiere respuestas cortas"]


def test_irrelevant_memories_are_not_recalled(tmp_path: Path) -> None:
    memory = _manager(tmp_path / "memory.sqlite3")
    memory.add_memory("Le gusta el café por la mañana")
    memory.add_memory("El proyecto usa SQLite")
    recalled = memory.relevant("qué motor de base de datos usa el proyecto")
    memory.close()
    assert recalled == ["[contexto/hecho] El proyecto usa SQLite"]


def test_correct_and_delete_memory(tmp_path: Path) -> None:
    memory = _manager(tmp_path / "memory.sqlite3")
    record = memory.add_memory("Dato viejo", kind="inferencia")
    memory.update_memory(record.id, "Dato corregido", "hecho")
    assert memory.list_memories()[0].content == "Dato corregido"
    assert memory.list_memories()[0].kind == "hecho"
    memory.delete_memory(record.id)
    assert memory.list_memories() == []
    memory.close()


def test_disabled_memory_does_not_write_or_recall(tmp_path: Path) -> None:
    path = tmp_path / "memory.sqlite3"
    memory = _manager(path, enabled=False)
    memory.add_message("user", "hola")
    memory.add_memory("No debería recuperarse aunque exista")
    assert memory.recent_messages() == []
    assert memory.relevant("recuperarse") == []
    memory.close()

    reopened = _manager(path, enabled=True)
    assert reopened.recent_messages() == []
    reopened.close()


def test_restart_restores_only_recent_window(tmp_path: Path) -> None:
    path = tmp_path / "memory.sqlite3"
    memory = _manager(path, limit=2)
    memory.add_message("user", "uno")
    memory.add_message("assistant", "dos")
    memory.add_message("user", "tres")
    memory.close()

    reopened = _manager(path, limit=2)
    assert reopened.recent_messages() == [("assistant", "dos"), ("user", "tres")]
    reopened.close()


def test_explicit_remember_is_stored_without_auto_extract(tmp_path: Path) -> None:
    memory = _manager(tmp_path / "memory.sqlite3")
    saved = memory.consider_turn("Recuerda que estoy trabajando en FitAI")
    memory.close()
    assert saved is not None
    assert saved.category == "proyecto"
    assert "FitAI" in saved.content


def test_casual_opinion_is_not_stored(tmp_path: Path) -> None:
    memory = _manager(tmp_path / "memory.sqlite3")
    memory.set_auto_extract(True)
    saved = memory.consider_turn("Hoy me gusta este jefe, está difícil")
    listed = memory.list_memories()
    memory.close()
    assert saved is None
    assert listed == []


def test_auto_extract_requires_consent_and_updates_duplicate(tmp_path: Path) -> None:
    path = tmp_path / "memory.sqlite3"
    memory = _manager(path)
    assert memory.consider_turn("Estoy trabajando en un juego de plataformas") is None
    memory.set_auto_extract(True)
    first = memory.consider_turn("Estoy trabajando en un juego de plataformas")
    second = memory.consider_turn("Estoy trabajando en un juego de plataformas 2D")
    listed = memory.list_memories()
    memory.close()
    assert first is not None
    assert second is not None
    assert len(listed) == 1
    assert listed[0].content == "un juego de plataformas 2D"

    reopened = _manager(path)
    texts = [record.content for record in reopened.list_memories()]
    reopened.close()
    assert texts == ["un juego de plataformas 2D"]


def test_expired_inference_is_not_recalled(tmp_path: Path) -> None:
    memory = _manager(tmp_path / "memory.sqlite3")
    record = memory.add_memory(
        "Quizá usa Godot en el proyecto",
        kind="inferencia",
        category="proyecto",
    )
    memory.add_memory("El proyecto usa SQLite", kind="hecho", category="proyecto")
    memory._db.connection.execute(
        "UPDATE memories SET expires_at = '2000-01-01 00:00:00' WHERE id = ?",
        (record.id,),
    )
    memory._db.connection.commit()
    recalled = memory.relevant("proyecto Godot SQLite")
    listed = memory.list_memories()
    memory.close()
    assert recalled == ["[proyecto/hecho] El proyecto usa SQLite"]
    assert len(listed) == 2


def test_confirmed_fact_does_not_receive_expiry(tmp_path: Path) -> None:
    memory = _manager(tmp_path / "memory.sqlite3")
    record = memory.add_memory("Prefiere respuestas cortas", kind="hecho", category="preferencia")
    memory.close()
    assert record.expires_at is None


def test_relevant_prefers_confirmed_fact_on_same_overlap(tmp_path: Path) -> None:
    memory = _manager(tmp_path / "memory.sqlite3")
    memory.add_memory("El proyecto usa Godot", kind="inferencia", category="proyecto")
    memory.add_memory("El proyecto usa Godot ahora", kind="hecho", category="proyecto")
    recalled = memory.relevant("proyecto Godot", limit=1)
    memory.close()
    assert recalled == ["[proyecto/hecho] El proyecto usa Godot ahora"]


def test_older_excerpt_appears_only_beyond_recent_window(tmp_path: Path) -> None:
    memory = _manager(tmp_path / "memory.sqlite3", limit=2)
    memory.add_message("user", "hablamos de Blender")
    memory.add_message("assistant", "vale")
    memory.add_message("user", "ahora otra cosa")
    excerpt = memory.older_excerpt()
    memory.close()
    assert "Blender" in excerpt
    assert "ahora otra cosa" not in excerpt
