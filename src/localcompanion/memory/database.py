"""Esquema SQLite de la memoria local, migraciones y copias de seguridad."""

from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
BACKUP_KEEP = 5

_MIGRATIONS: dict[int, str] = {
    1: """
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    conversation_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id)
);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY,
    content TEXT NOT NULL,
    kind TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS user_preferences (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
""",
}


class Database:
    """Abre la base local, migra el esquema y conserva copias recientes."""

    def __init__(self, path: Path, *, backup_dir: Path | None = None) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.backup_dir = (
            Path(backup_dir) if backup_dir is not None else self.path.parent / "backups"
        )
        existed = self.path.is_file() and self.path.stat().st_size > 0
        self._connection = sqlite3.connect(self.path)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA foreign_keys=ON")
        current = self._user_version()
        if existed:
            self.backup()
        if current < SCHEMA_VERSION:
            self._migrate(current)
        logger.debug("Base de memoria abierta en %s version=%s", self.path, self._user_version())

    @property
    def connection(self) -> sqlite3.Connection:
        return self._connection

    def backup(self, destination: Path | None = None) -> Path:
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        if destination is None:
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
            destination = self.backup_dir / f"localcompanion-{stamp}.sqlite3"
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        target = sqlite3.connect(destination)
        try:
            self._connection.backup(target)
        finally:
            target.close()
        self._rotate()
        logger.info("Copia de seguridad de memoria en %s", destination)
        return destination

    def close(self) -> None:
        self._connection.close()
        logger.debug("Base de memoria cerrada")

    def _user_version(self) -> int:
        row = self._connection.execute("PRAGMA user_version").fetchone()
        return int(row[0])

    def _migrate(self, current: int) -> None:
        for version in range(current + 1, SCHEMA_VERSION + 1):
            script = _MIGRATIONS[version]
            logger.info("Migrando memoria de %s a %s", version - 1, version)
            self._connection.executescript(script)
            self._connection.execute(f"PRAGMA user_version = {version}")
            self._connection.commit()

    def _rotate(self) -> None:
        copies = sorted(self.backup_dir.glob("localcompanion-*.sqlite3"))
        extra = copies[:-BACKUP_KEEP]
        for path in extra:
            path.unlink(missing_ok=True)
