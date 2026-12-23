"""Un JSON de estado corrupto se aparta y se usan valores por defecto."""

from __future__ import annotations

from pathlib import Path

from localcompanion.behavior.behavior_state import (
    BehaviorState,
    apply_unanswered_mode,
    load_behavior_state,
    save_behavior_state,
)
from localcompanion.integrations.discord_state import (
    DiscordState,
    apply_discord_state,
    load_discord_state,
    save_discord_state,
)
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


def test_unanswered_mode_is_saved_and_overrides_yaml(tmp_path: Path) -> None:
    path = tmp_path / "behavior_state.json"
    save_behavior_state(BehaviorState(initiative_enabled=True, unanswered_mode="steady"), path)
    loaded = load_behavior_state(path)
    assert loaded.unanswered_mode == "steady"
    assert apply_unanswered_mode("backoff", loaded) == "steady"
    assert apply_unanswered_mode("backoff", BehaviorState()) == "backoff"
    assert apply_unanswered_mode("steady", BehaviorState(unanswered_mode="otro")) == "steady"


def test_discord_preference_overrides_yaml(tmp_path: Path) -> None:
    path = tmp_path / "discord_state.json"
    save_discord_state(DiscordState(enabled=False), path)
    loaded = load_discord_state(path)
    assert apply_discord_state(True, loaded) is False
    assert apply_discord_state(True, DiscordState()) is True
