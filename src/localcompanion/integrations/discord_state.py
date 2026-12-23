"""Preferencia de Discord elegida en la interfaz."""

from __future__ import annotations

import logging
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from localcompanion.core.state_files import quarantine, read_json

logger = logging.getLogger(__name__)

DISCORD_STATE_PATH = Path("data/discord_state.json")


class DiscordState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None


def load_discord_state(
    path: Path = DISCORD_STATE_PATH,
    notices: list[str] | None = None,
) -> DiscordState:
    raw = read_json(path, notices)
    if raw is None:
        return DiscordState()
    try:
        return DiscordState.model_validate(raw)
    except ValidationError as exc:
        backup = quarantine(path)
        message = f"Preferencias de Discord no válidas; se apartaron en {backup.name}."
        logger.warning("%s (%s)", message, exc)
        if notices is not None:
            notices.append(message)
        return DiscordState()


def save_discord_state(state: DiscordState, path: Path = DISCORD_STATE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(state.model_dump_json(indent=2), encoding="utf-8")
    logger.debug("Preferencias de Discord guardadas en %s", path)


def apply_discord_state(enabled: bool, state: DiscordState) -> bool:
    """La preferencia guardada tiene prioridad sobre el YAML."""
    if state.enabled is None:
        return enabled
    return state.enabled
