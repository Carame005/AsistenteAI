"""Terminales abiertas por el lanzador de LocalCompanion."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = logging.getLogger(__name__)

SESSION_PATH = Path("data/launch_session.json")


class LaunchSession(BaseModel):
    """PIDs de las consolas que abrió el lanzador. No guarda la clave."""

    model_config = ConfigDict(extra="forbid")

    llm_console_pid: int = Field(gt=0)
    app_console_pid: int = Field(gt=0)


def load_launch_session(path: Path = SESSION_PATH) -> LaunchSession | None:
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return LaunchSession.model_validate(raw)
    except (OSError, json.JSONDecodeError, ValidationError):
        logger.warning("No se pudo leer la sesión del lanzador")
        return None


def save_launch_session(session: LaunchSession, path: Path = SESSION_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(session.model_dump_json(indent=2), encoding="utf-8")
