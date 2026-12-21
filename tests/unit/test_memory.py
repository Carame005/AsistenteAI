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
    assert recalled == ["[hecho] El proyecto usa SQLite"]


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
