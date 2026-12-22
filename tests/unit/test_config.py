"""Pruebas de carga de configuración."""

from __future__ import annotations

from pathlib import Path

from localcompanion.core.config import Settings, load_settings


def test_missing_file_uses_defaults(tmp_path: Path, caplog) -> None:
    missing = tmp_path / "missing.yaml"
    with caplog.at_level("WARNING"):
        settings = load_settings(missing)
    assert settings == Settings()
    assert settings.perception.screen_observation_enabled is False
    assert "No se encontró" in caplog.text


def test_valid_file_overrides_defaults(tmp_path: Path) -> None:
    path = tmp_path / "settings.yaml"
    path.write_text(
        "app:\n  name: Prueba\nbehavior:\n  global_cooldown_seconds: 15\n",
        encoding="utf-8",
    )
    settings = load_settings(path)
    assert settings.app.name == "Prueba"
    assert settings.behavior.global_cooldown_seconds == 15
    assert settings.llm.model == "local-model"


def test_broken_yaml_uses_defaults(tmp_path: Path, caplog) -> None:
    path = tmp_path / "settings.yaml"
    path.write_text("app: [\n", encoding="utf-8")
    notices: list[str] = []
    with caplog.at_level("ERROR"):
        settings = load_settings(path, notices)
    assert settings == Settings()
    assert "No se pudo leer" in caplog.text
    assert not path.exists()
    assert (tmp_path / "settings.yaml.bak").is_file()
    assert notices


def test_invalid_field_falls_back_section(tmp_path: Path, caplog) -> None:
    path = tmp_path / "settings.yaml"
    path.write_text(
        "app:\n  name: Conservado\nllm:\n  timeout_seconds: -5\n  model: otro\n",
        encoding="utf-8",
    )
    with caplog.at_level("ERROR"):
        settings = load_settings(path)
    assert settings.app.name == "Conservado"
    assert settings.llm.timeout_seconds == 120
    assert settings.llm.model == "local-model"
    assert "llm.timeout_seconds" in caplog.text


def test_invalid_log_level_falls_back(tmp_path: Path, caplog) -> None:
    path = tmp_path / "settings.yaml"
    path.write_text("logging:\n  console_level: VERBOSE\n", encoding="utf-8")
    with caplog.at_level("ERROR"):
        settings = load_settings(path)
    assert settings.logging.console_level == "INFO"
    assert "logging.console_level" in caplog.text


def test_project_settings_file_loads() -> None:
    settings = load_settings(Path("config/settings.yaml"))
    assert settings.app.name == "LocalCompanion"
    assert settings.logging.file_path == Path("logs/localcompanion.log")
    assert settings.logging.log_private_content is False
    assert settings.perception.screen_observation_enabled is False
    assert settings.perception.ocr_language == "es"
    assert settings.voice.enabled is True
    assert settings.stt.enabled is False
    assert settings.stt.listen_mode == "push_to_talk"
    assert settings.stt.model == "large-v3-turbo"
    assert settings.stt.silence_seconds == 1.5
    assert settings.stt.min_speech_seconds == 0.5
    assert "videojuegos" in settings.stt.initial_prompt
    assert settings.behavior.autonomous_actions_enabled is False
    assert settings.perception.force_analysis_seconds == 60
    assert settings.behavior.global_cooldown_seconds == 60
    assert settings.behavior.max_spontaneous_actions_per_hour == 0
    assert settings.behavior.event_cooldown_seconds == 60
    assert settings.behavior.user_activity_grace_seconds == 20
    assert settings.behavior.min_summary_change == 0.3
    assert settings.behavior.periodic_comment_seconds == 60
    assert settings.behavior.unanswered_mode == "backoff"
    assert settings.behavior.max_idle_backoff_seconds == 300
    assert settings.llm.startup_wait_seconds == 120
    assert settings.llm.retry_interval_seconds == 1
    assert settings.perception.vision_retry_seconds == 300
    assert settings.perception.capture_active_window is True
    assert settings.perception.jit_capture is True
    assert settings.perception.ocr_max_chars == 1200
    assert settings.perception.observation_max_tokens == 128
    assert settings.perception.contexts_dir == Path("config/contexts")
    assert settings.perception.screen_observation_enabled is False
    assert settings.logging.trace_third_party is False
    assert settings.logging.event_trace is False
