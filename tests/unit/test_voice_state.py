"""Preferencias de audio guardadas por el usuario."""

from __future__ import annotations

from pathlib import Path

from localcompanion.core.config import STTSettings
from localcompanion.voice.voice_state import VoiceState, load_voice_state, save_voice_state


def test_input_device_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "voice_state.json"
    save_voice_state(VoiceState(input_device=3, output_device=1), path)
    loaded = load_voice_state(path)
    assert loaded.input_device == 3
    assert "input_device" in loaded.model_fields_set
    settings = STTSettings().model_copy(update={"input_device": loaded.input_device})
    assert settings.input_device == 3


def test_old_voice_state_without_input_device(tmp_path: Path) -> None:
    path = tmp_path / "voice_state.json"
    path.write_text('{"muted": true}', encoding="utf-8")
    loaded = load_voice_state(path)
    assert loaded.muted is True
    assert "input_device" not in loaded.model_fields_set
