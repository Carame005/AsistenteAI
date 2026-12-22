"""Preferencias de voz elegidas por el usuario."""

from __future__ import annotations

import logging
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from localcompanion.core.config import VoiceSettings
from localcompanion.core.state_files import quarantine, read_json

logger = logging.getLogger(__name__)

VOICE_STATE_PATH = Path("data/voice_state.json")


class VoiceState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active_voice_id: str | None = None
    speech_rate: float | None = Field(default=None, gt=0)
    volume: float | None = Field(default=None, ge=0, le=1)
    output_device: int | None = None
    input_device: int | None = None
    listen_mode: str | None = None
    headphones_mode: bool | None = None
    muted: bool = False


def load_voice_state(
    path: Path = VOICE_STATE_PATH,
    notices: list[str] | None = None,
) -> VoiceState:
    raw = read_json(path, notices)
    if raw is None:
        return VoiceState()
    try:
        return VoiceState.model_validate(raw)
    except ValidationError as exc:
        backup = quarantine(path)
        message = f"Preferencias de voz no válidas; se apartaron en {backup.name}."
        logger.warning("%s (%s)", message, exc)
        if notices is not None:
            notices.append(message)
        return VoiceState()


def save_voice_state(state: VoiceState, path: Path = VOICE_STATE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(state.model_dump_json(indent=2), encoding="utf-8")
    logger.debug("Preferencias de voz guardadas en %s", path)


def apply_voice_state(settings: VoiceSettings, state: VoiceState) -> VoiceSettings:
    """Las preferencias guardadas tienen prioridad sobre el YAML."""
    update: dict[str, object] = {}
    if "active_voice_id" in state.model_fields_set:
        update["active_voice_id"] = state.active_voice_id
    if state.speech_rate is not None:
        update["speech_rate"] = state.speech_rate
    if state.volume is not None:
        update["volume"] = state.volume
    if "output_device" in state.model_fields_set:
        update["output_device"] = state.output_device
    if not update:
        return settings
    return settings.model_copy(update=update)
