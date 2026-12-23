"""Carga del perfil del propietario, separado de la personalidad."""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_OWNER_PROFILE_PATH = Path("config/profiles/carlos.md")
_MAX_PROFILE_CHARS = 4000


def load_owner_profile(path: Path | str = DEFAULT_OWNER_PROFILE_PATH) -> str:
    """Devuelve el texto del perfil. Si falta o está vacío, no inventa datos."""
    profile_path = Path(path)
    try:
        text = profile_path.read_text(encoding="utf-8-sig").strip()
    except OSError:
        logger.warning("No se encontró el perfil del propietario en %s", profile_path)
        return ""
    if not text:
        logger.warning("El perfil del propietario está vacío: %s", profile_path)
        return ""
    if len(text) > _MAX_PROFILE_CHARS:
        text = text[: _MAX_PROFILE_CHARS - 1].rstrip() + "…"
        logger.warning("El perfil del propietario se recortó a %s caracteres", _MAX_PROFILE_CHARS)
    logger.debug("Perfil del propietario cargado desde %s", profile_path)
    return text


def owner_profile_prompt(profile: str) -> str:
    """Bloque de contexto. No sustituye al prompt de personalidad."""
    body = profile.strip()
    if not body:
        return ""
    return (
        "Perfil del usuario con el que hablas. No es tu personalidad. "
        "Úsalo para adaptar ejemplos y explicaciones. No lo recites entero salvo que te lo pidan. "
        "No inventes datos que no estén aquí.\n"
        f"{body}"
    )
