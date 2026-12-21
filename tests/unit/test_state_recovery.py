"""Un JSON de estado corrupto se aparta y se usan valores por defecto."""

from __future__ import annotations

from pathlib import Path

from localcompanion.behavior.behavior_state import load_behavior_state
from localcompanion.perception.perception_state import load_perception_state
from localcompanion.voice.voice_state import load_voice_state


def test_corrupt_state_files_are_quarantined(tmp_path: Path) -> None:
    voice = tmp_path / "voice_state.json"
    perception = tmp_path / "perception_state.json"
    behavior = tmp_path / "behavior_state.json"
    for path in (voice, perception, behavior):
        path.write_text("{no", encoding="utf-8")

    notices: list[str] = []
    assert load_voice_state(voice, notices).muted is False
    assert load_perception_state(perception, notices).screen_observation_enabled is None
    assert load_behavior_state(behavior, notices).initiative_enabled is None
    assert not voice.exists()
    assert (tmp_path / "voice_state.json.bak").is_file()
    assert (tmp_path / "perception_state.json.bak").is_file()
    assert (tmp_path / "behavior_state.json.bak").is_file()
    assert len(notices) == 3
