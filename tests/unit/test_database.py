"""Pruebas de migraciones y copias de la memoria."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from localcompanion.memory.database import SCHEMA_VERSION, Database
from localcompanion.memory.memory_manager import MemoryManager


def test_new_database_sets_schema_version(tmp_path: Path) -> None:
    database = Database(tmp_path / "memory.sqlite3")
    version = database.connection.execute("PRAGMA user_version").fetchone()[0]
    mode = database.connection.execute("PRAGMA journal_mode").fetchone()[0]
    database.close()
    assert version == SCHEMA_VERSION
    assert str(mode).lower() == "wal"


def test_legacy_database_keeps_messages(tmp_path: Path) -> None:
    path = tmp_path / "memory.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE conversations (
            id INTEGER PRIMARY KEY,
            started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE messages (
            id INTEGER PRIMARY KEY,
            conversation_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE memories (
            id INTEGER PRIMARY KEY,
            content TEXT NOT NULL,
            kind TEXT NOT NULL,
            source TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE user_preferences (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        INSERT INTO conversations DEFAULT VALUES;
        INSERT INTO messages(conversation_id, role, content) VALUES (1, 'user', 'hola');
        """
    )
    connection.commit()
    connection.close()

    memory = MemoryManager(Database(path), enabled=True, recent_limit=20)
    restored = memory.recent_messages()
    version = memory._db.connection.execute("PRAGMA user_version").fetchone()[0]
    columns = {
        row[1] for row in memory._db.connection.execute("PRAGMA table_info(memories)").fetchall()
    }
    memory.close()
    assert restored == [("user", "hola")]
    assert version == SCHEMA_VERSION
    assert "category" in columns
    assert list((tmp_path / "backups").glob("localcompanion-*.sqlite3"))


def test_backup_rotation_keeps_five(tmp_path: Path) -> None:
    database = Database(tmp_path / "memory.sqlite3")
    for _ in range(6):
        database.backup()
    copies = list((tmp_path / "backups").glob("localcompanion-*.sqlite3"))
    database.close()
    assert len(copies) == 5
