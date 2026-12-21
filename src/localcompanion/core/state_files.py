"""Lectura de preferencias JSON con recuperación si el archivo está corrupto."""

from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def quarantine(path: Path) -> Path:
    backup = path.with_name(path.name + ".bak")
    if backup.exists():
        backup.unlink()
    path.replace(backup)
    logger.warning("Archivo corrupto apartado en %s", backup)
    return backup


def read_json(path: Path, notices: list[str] | None = None) -> object | None:
    """Devuelve el JSON o None si falta o está corrupto. Un corrupto se aparta."""
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        backup = quarantine(path)
        message = f"No se pudo leer {path.name}; se apartó en {backup.name}."
        logger.warning("%s (%s)", message, exc)
        if notices is not None:
            notices.append(message)
        return None
