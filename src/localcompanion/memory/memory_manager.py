"""Persistencia de mensajes y recuerdos elegidos por el usuario."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from localcompanion.core.logging_setup import private
from localcompanion.memory.database import Database

logger = logging.getLogger(__name__)

_WORD = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9]{3,}")
_STOP = {
    "que",
    "los",
    "las",
    "del",
    "con",
    "por",
    "una",
    "uno",
    "para",
    "como",
    "más",
    "mas",
    "pero",
    "sus",
    "the",
    "and",
}


@dataclass(frozen=True)
class MemoryRecord:
    id: int
    content: str
    kind: str
    source: str


class MemoryManager:
    """Si la memoria está desactivada, no lee ni escribe."""

    def __init__(self, database: Database, *, enabled: bool, recent_limit: int) -> None:
        self._db = database
        self.enabled = enabled
        self._recent_limit = recent_limit
        self._conversation_id: int | None = None

    def close(self) -> None:
        self._db.close()

    def backup(self) -> str:
        return str(self._db.backup())

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if enabled:
            self.set_preference("memory_enabled", "true")
        else:
            self._db.connection.execute(
                "INSERT OR REPLACE INTO user_preferences(key, value) VALUES (?, ?)",
                ("memory_enabled", "false"),
            )
            self._db.connection.commit()
        logger.info("Memoria enabled=%s", enabled)

    def preference(self, key: str) -> str | None:
        row = self._db.connection.execute(
            "SELECT value FROM user_preferences WHERE key = ?",
            (key,),
        ).fetchone()
        return None if row is None else str(row["value"])

    def set_preference(self, key: str, value: str) -> None:
        self._db.connection.execute(
            "INSERT OR REPLACE INTO user_preferences(key, value) VALUES (?, ?)",
            (key, value),
        )
        self._db.connection.commit()

    def start_session(self) -> None:
        if not self.enabled:
            return
        cursor = self._db.connection.execute("INSERT INTO conversations DEFAULT VALUES")
        self._conversation_id = int(cursor.lastrowid)
        self._db.connection.commit()

    def add_message(self, role: str, content: str) -> None:
        if not self.enabled or self._conversation_id is None:
            return
        self._db.connection.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES (?, ?, ?)",
            (self._conversation_id, role, content),
        )
        self._db.connection.commit()
        logger.debug("Mensaje persistido role=%s texto=%s", role, private(content))

    def recent_messages(self) -> list[tuple[str, str]]:
        if not self.enabled:
            return []
        rows = self._db.connection.execute(
            """
            SELECT role, content FROM messages
            ORDER BY id DESC
            LIMIT ?
            """,
            (self._recent_limit,),
        ).fetchall()
        restored = [(str(row["role"]), str(row["content"])) for row in reversed(rows)]
        logger.debug("Mensajes recuperados=%s", len(restored))
        return restored

    def add_memory(
        self, content: str, kind: str = "hecho", source: str = "usuario"
    ) -> MemoryRecord:
        if kind not in {"hecho", "inferencia"}:
            raise ValueError("El tipo de recuerdo debe ser hecho o inferencia")
        text = content.strip()
        if not text:
            raise ValueError("El recuerdo está vacío")
        cursor = self._db.connection.execute(
            "INSERT INTO memories(content, kind, source) VALUES (?, ?, ?)",
            (text, kind, source),
        )
        self._db.connection.commit()
        return MemoryRecord(int(cursor.lastrowid), text, kind, source)

    def update_memory(self, memory_id: int, content: str, kind: str) -> None:
        if kind not in {"hecho", "inferencia"}:
            raise ValueError("El tipo de recuerdo debe ser hecho o inferencia")
        self._db.connection.execute(
            """
            UPDATE memories
            SET content = ?, kind = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (content.strip(), kind, memory_id),
        )
        self._db.connection.commit()

    def delete_memory(self, memory_id: int) -> None:
        self._db.connection.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        self._db.connection.commit()

    def list_memories(self) -> list[MemoryRecord]:
        rows = self._db.connection.execute(
            "SELECT id, content, kind, source FROM memories ORDER BY id"
        ).fetchall()
        return [
            MemoryRecord(int(row["id"]), str(row["content"]), str(row["kind"]), str(row["source"]))
            for row in rows
        ]

    def relevant(self, query: str, limit: int = 3) -> list[str]:
        if not self.enabled:
            return []
        words = _keywords(query)
        if not words:
            return []
        scored: list[tuple[int, MemoryRecord]] = []
        for record in self.list_memories():
            overlap = len(words & _keywords(record.content))
            if overlap:
                scored.append((overlap, record))
        scored.sort(key=lambda item: item[0], reverse=True)
        chosen = scored[:limit]
        return [f"[{record.kind}] {record.content}" for _score, record in chosen]


def _keywords(text: str) -> set[str]:
    return {word.lower() for word in _WORD.findall(text) if word.lower() not in _STOP}
