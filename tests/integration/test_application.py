"""Pruebas de ciclo de vida de la aplicación."""

from __future__ import annotations

import asyncio
from pathlib import Path

from localcompanion.core.application import Application
from localcompanion.core.state_manager import AppState


def _write_config(tmp_path: Path) -> Path:
    config = tmp_path / "settings.yaml"
    log_path = (tmp_path / "app.log").as_posix()
    config.write_text(
        "\n".join(
            [
                "app:",
                "  name: LocalCompanion",
                "logging:",
                "  console_level: CRITICAL",
                f"  file_path: {log_path}",
                "  log_private_content: false",
                "memory:",
                f"  database_path: {(tmp_path / 'memory.sqlite3').as_posix()}",
                "perception:",
                "  screen_observation_enabled: false",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return config


async def test_start_pause_resume_and_shutdown(tmp_path: Path) -> None:
    app = Application(_write_config(tmp_path))
    await app.start()
    assert app.state is not None
    assert app.state.state is AppState.IDLE

    await app.pause()
    assert app.state.state is AppState.PAUSED
    await app.resume()
    assert app.state.state is AppState.IDLE

    bus = app.bus
    await app.shutdown()
    assert app.state.state is AppState.SHUTTING_DOWN
    assert bus is not None and bus.closed

    leftovers = [
        task
        for task in asyncio.all_tasks()
        if task.get_name()
        in {
            "event-bus",
            "conversation",
            "emotion-decay",
            "emotion-talking",
            "voice-manager",
            "speech-continuous",
        }
        or task.get_name().startswith("job:")
    ]
    assert leftovers == []

    log_text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "Aplicación en estado IDLE" in log_text
    assert "Aplicación apagada" in log_text
