"""Preferencias de observación elegidas en la interfaz."""

from __future__ import annotations

import logging
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from localcompanion.core.config import PerceptionSettings
from localcompanion.core.state_files import quarantine, read_json

logger = logging.getLogger(__name__)

PERCEPTION_STATE_PATH = Path("data/perception_state.json")


class PerceptionState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    screen_observation_enabled: bool | None = None
    save_screenshots: bool | None = None
    excluded_applications: list[str] | None = None
    memory_enabled: bool | None = Field(default=None)


def load_perception_state(
    path: Path = PERCEPTION_STATE_PATH,
    notices: list[str] | None = None,
) -> PerceptionState:
    raw = read_json(path, notices)
    if raw is None:
        return PerceptionState()
    try:
        return PerceptionState.model_validate(raw)
    except ValidationError as exc:
        backup = quarantine(path)
        message = f"Preferencias de observación no válidas; se apartaron en {backup.name}."
        logger.warning("%s (%s)", message, exc)
        if notices is not None:
            notices.append(message)
        return PerceptionState()


def save_perception_state(state: PerceptionState, path: Path = PERCEPTION_STATE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(state.model_dump_json(indent=2), encoding="utf-8")


def apply_perception_state(
    settings: PerceptionSettings,
    state: PerceptionState,
) -> PerceptionSettings:
    update: dict[str, object] = {}
    if state.screen_observation_enabled is not None:
        update["screen_observation_enabled"] = state.screen_observation_enabled
    if state.save_screenshots is not None:
        update["save_screenshots"] = state.save_screenshots
    if state.excluded_applications is not None:
        update["excluded_applications"] = state.excluded_applications
    if not update:
        return settings
    return settings.model_copy(update=update)
