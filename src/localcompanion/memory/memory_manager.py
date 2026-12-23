"""Persistencia de mensajes y recuerdos elegidos por el usuario."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from localcompanion.core.logging_setup import private
from localcompanion.memory.database import Database
from localcompanion.memory.extraction import CATEGORIES, extract_candidates, normalize_memory

logger = logging.getLogger(__name__)

OWNER_MEMORY_ID = "user_carlos"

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
    category: str = "contexto"


class MemoryManager:
    """Si la memoria está desactivada, no lee ni escribe."""

    def __init__(self, database: Database, *, enabled: bool, recent_limit: int) -> None:
        self._db = database
        self.enabled = enabled
        self._recent_limit = recent_limit
        self._conversation_id: int | None = None
        stored = self.preference("memory_auto_extract")
        self.auto_extract = stored == "true"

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

    def add_message(
        self,
        role: str,
        content: str,
        *,
        user_id: str = OWNER_MEMORY_ID,
        platform: str = "desktop",
    ) -> None:
        if not self.enabled or self._conversation_id is None:
            return
        self._db.connection.execute(
            """
            INSERT INTO messages(conversation_id, role, content, user_id, platform)
            VALUES (?, ?, ?, ?, ?)
            """,
            (self._conversation_id, role, content, user_id, platform),
        )
        self._db.connection.commit()
        logger.debug("Mensaje persistido role=%s texto=%s", role, private(content))

    def recent_messages(self) -> list[tuple[str, str]]:
        if not self.enabled:
            return []
        rows = self._db.connection.execute(
            """
            SELECT role, content FROM messages
            WHERE user_id = ? AND platform = 'desktop'
            ORDER BY id DESC
            LIMIT ?
            """,
            (OWNER_MEMORY_ID, self._recent_limit),
        ).fetchall()
        restored = [(str(row["role"]), str(row["content"])) for row in reversed(rows)]
        logger.debug("Mensajes recuperados=%s", len(restored))
        return restored

    def set_auto_extract(self, enabled: bool) -> None:
        self.auto_extract = enabled
        self.set_preference("memory_auto_extract", "true" if enabled else "false")
        logger.info("Extracción automática de recuerdos enabled=%s", enabled)

    def add_memory(
        self,
        content: str,
        kind: str = "hecho",
        source: str = "usuario",
        category: str = "contexto",
        user_id: str = OWNER_MEMORY_ID,
    ) -> MemoryRecord:
        if kind not in {"hecho", "inferencia"}:
            raise ValueError("El tipo de recuerdo debe ser hecho o inferencia")
        if category not in CATEGORIES:
            raise ValueError("La categoría del recuerdo no es válida")
        text = content.strip()
        if not text:
            raise ValueError("El recuerdo está vacío")
        cursor = self._db.connection.execute(
            """
            INSERT INTO memories(content, kind, source, category, user_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (text, kind, source, category, user_id),
        )
        self._db.connection.commit()
        return MemoryRecord(int(cursor.lastrowid), text, kind, source, category)

    def update_memory(
        self,
        memory_id: int,
        content: str,
        kind: str,
        category: str | None = None,
    ) -> None:
        if kind not in {"hecho", "inferencia"}:
            raise ValueError("El tipo de recuerdo debe ser hecho o inferencia")
        if category is not None and category not in CATEGORIES:
            raise ValueError("La categoría del recuerdo no es válida")
        if category is None:
            self._db.connection.execute(
                """
                UPDATE memories
                SET content = ?, kind = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (content.strip(), kind, memory_id),
            )
        else:
            self._db.connection.execute(
                """
                UPDATE memories
                SET content = ?, kind = ?, category = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (content.strip(), kind, category, memory_id),
            )
        self._db.connection.commit()

    def delete_memory(self, memory_id: int) -> None:
        self._db.connection.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        self._db.connection.commit()

    def list_memories(self, user_id: str = OWNER_MEMORY_ID) -> list[MemoryRecord]:
        rows = self._db.connection.execute(
            """
            SELECT id, content, kind, source, category FROM memories
            WHERE user_id = ?
            ORDER BY id
            """,
            (user_id,),
        ).fetchall()
        return [
            MemoryRecord(
                int(row["id"]),
                str(row["content"]),
                str(row["kind"]),
                str(row["source"]),
                str(row["category"] or "contexto"),
            )
            for row in rows
        ]

    def consider_turn(
        self,
        user_text: str,
        *,
        user_id: str = OWNER_MEMORY_ID,
    ) -> MemoryRecord | None:
        """Guarda un recuerdo solo si el mensaje lo justifica. No modifica el prompt."""
        if not self.enabled:
            return None
        candidates = extract_candidates(user_text)
        if not candidates:
            return None
        candidate = candidates[0]
        if not candidate.explicit and not self.auto_extract:
            return None
        existing = self._find_duplicate(candidate.content, user_id)
        if existing is not None:
            if normalize_memory(existing.content) == normalize_memory(candidate.content):
                logger.debug("Recuerdo duplicado omitido id=%s", existing.id)
                return existing
            self.update_memory(
                existing.id,
                candidate.content,
                candidate.kind,
                candidate.category,
            )
            logger.info("Recuerdo actualizado id=%s categoria=%s", existing.id, candidate.category)
            return MemoryRecord(
                existing.id,
                candidate.content,
                candidate.kind,
                existing.source,
                candidate.category,
            )
        record = self.add_memory(
            candidate.content,
            kind=candidate.kind,
            source="extraccion",
            category=candidate.category,
            user_id=user_id,
        )
        logger.info("Recuerdo extraído id=%s categoria=%s", record.id, record.category)
        return record

    def _find_duplicate(self, content: str, user_id: str) -> MemoryRecord | None:
        needle = normalize_memory(content)
        if not needle:
            return None
        for record in self.list_memories(user_id):
            current = normalize_memory(record.content)
            if not current:
                continue
            if current == needle or needle in current or current in needle:
                return record
        return None

    def relevant(self, query: str, limit: int = 3, *, user_id: str = OWNER_MEMORY_ID) -> list[str]:
        if not self.enabled:
            return []
        words = _keywords(query)
        if not words:
            return []
        scored: list[tuple[int, MemoryRecord]] = []
        for record in self.list_memories(user_id):
            overlap = len(words & _keywords(record.content))
            if overlap:
                scored.append((overlap, record))
        scored.sort(key=lambda item: item[0], reverse=True)
        chosen = scored[:limit]
        return [f"[{record.category}/{record.kind}] {record.content}" for _score, record in chosen]

    def has_consent(self, user_id: str) -> bool:
        if user_id == OWNER_MEMORY_ID:
            return True
        row = self._db.connection.execute(
            "SELECT granted FROM memory_consents WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return row is not None and int(row["granted"]) == 1

    def set_consent(self, user_id: str, granted: bool) -> None:
        if user_id == OWNER_MEMORY_ID:
            return
        self._db.connection.execute(
            """
            INSERT OR REPLACE INTO memory_consents(user_id, granted, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            """,
            (user_id, 1 if granted else 0),
        )
        self._db.connection.commit()
        logger.info("Consentimiento de memoria user=%s granted=%s", user_id, granted)

    def save_profile(self, user_id: str, display_name: str) -> None:
        name = display_name.strip() or user_id
        self._db.connection.execute(
            """
            INSERT INTO user_profiles(user_id, display_name, notes)
            VALUES (?, ?, '')
            ON CONFLICT(user_id) DO UPDATE SET display_name = excluded.display_name
            """,
            (user_id, name),
        )
        self._db.connection.commit()

    def profile_name(self, user_id: str) -> str:
        row = self._db.connection.execute(
            "SELECT display_name FROM user_profiles WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return "" if row is None else str(row["display_name"])

    def forget_user(self, user_id: str) -> None:
        if user_id == OWNER_MEMORY_ID:
            return
        self._db.connection.execute("DELETE FROM memories WHERE user_id = ?", (user_id,))
        self._db.connection.execute("DELETE FROM messages WHERE user_id = ?", (user_id,))
        self._db.connection.execute("DELETE FROM memory_consents WHERE user_id = ?", (user_id,))
        self._db.connection.commit()
        logger.info("Memoria de usuario borrada user=%s", user_id)


def _keywords(text: str) -> set[str]:
    return {word.lower() for word in _WORD.findall(text) if word.lower() not in _STOP}
