"""Preferencia de iniciativa elegida en la interfaz."""

from __future__ import annotations

import logging
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from localcompanion.core.state_files import quarantine, read_json

logger = logging.getLogger(__name__)

BEHAVIOR_STATE_PATH = Path("data/behavior_state.json")


_UNANSWERED_MODES = {"backoff", "steady"}


class BehaviorState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    initiative_enabled: bool | None = None
    unanswered_mode: str | None = None


def load_behavior_state(
    path: Path = BEHAVIOR_STATE_PATH,
    notices: list[str] | None = None,
) -> BehaviorState:
    raw = read_json(path, notices)
    if raw is None:
        return BehaviorState()
    try:
        return BehaviorState.model_validate(raw)
    except ValidationError as exc:
        backup = quarantine(path)
        message = f"Preferencias de iniciativa no válidas; se apartaron en {backup.name}."
        logger.warning("%s (%s)", message, exc)
        if notices is not None:
            notices.append(message)
        return BehaviorState()


def save_behavior_state(state: BehaviorState, path: Path = BEHAVIOR_STATE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(state.model_dump_json(indent=2), encoding="utf-8")
    logger.debug("Preferencias de iniciativa guardadas en %s", path)


def apply_behavior_state(enabled: bool, state: BehaviorState) -> bool:
    """La preferencia guardada tiene prioridad sobre el YAML."""
    if state.initiative_enabled is None:
        return enabled
    return state.initiative_enabled


def apply_unanswered_mode(default: str, state: BehaviorState) -> str:
    """El modo guardado tiene prioridad sobre el YAML si es válido."""
    if state.unanswered_mode in _UNANSWERED_MODES:
        return state.unanswered_mode
    return default
