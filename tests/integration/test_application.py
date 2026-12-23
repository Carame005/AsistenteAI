"""Pruebas de ciclo de vida de la aplicación."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fakes import FakeLLMClient
from localcompanion.core.application import Application
from localcompanion.core.state_manager import AppState

_MAIN_PATH = Path(__file__).resolve().parents[2] / "main.py"


def _write_config(tmp_path: Path, *, discord_enabled: bool = False) -> Path:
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
                "discord:",
                f"  enabled: {'true' if discord_enabled else 'false'}",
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

    leftovers = _leftovers()
    assert leftovers == []

    log_text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "Aplicación en estado IDLE" in log_text
    assert "Aplicación apagada" in log_text


def _leftovers() -> list[asyncio.Task[object]]:
    names = {
        "event-bus",
        "conversation",
        "conversation-stale",
        "emotion-decay",
        "emotion-talking",
        "voice-synth",
        "voice-play",
        "voice-mouth",
        "speech-continuous",
        "behavior-idle",
        "discord-text",
        "discord-reply",
        "discord-flush",
        "ui-user-message",
    }
    return [
        task
        for task in asyncio.all_tasks()
        if not task.done() and (task.get_name() in names or task.get_name().startswith("job:"))
    ]


async def test_shutdown_cancels_an_active_discord_bot(tmp_path: Path, monkeypatch) -> None:
    from localcompanion.integrations.discord_text import DiscordTextBot

    monkeypatch.setattr(
        "localcompanion.integrations.discord_text.bot_token",
        lambda: "token-de-prueba",
    )

    async def hang(self: DiscordTextBot) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(DiscordTextBot, "_run", hang)
    app = Application(_write_config(tmp_path, discord_enabled=True), llm_client=FakeLLMClient())
    await app.start()
    names = {task.get_name() for task in asyncio.all_tasks() if not task.done()}
    assert "discord-text" in names
    await app.shutdown()
    assert _leftovers() == []
    log_text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "Métricas tareas=" in log_text
    assert "GPU " in log_text or "GPU no disponible" in log_text
    assert "LLM servidor log=" in log_text
    assert "Aplicación apagada" in log_text


async def test_shutdown_finishes_with_a_hung_turn(tmp_path: Path) -> None:
    from fakes import FakeLLMClient
    from localcompanion.core.events import UserMessage

    client = FakeLLMClient(hang=True)
    app = Application(_write_config(tmp_path), llm_client=client)
    await app.start()
    assert app.bus is not None
    await app.bus.publish(UserMessage(source="test", text="hola"))
    await client.started.wait()
    await app.shutdown()
    assert _leftovers() == []
    assert "Aplicación apagada" in (tmp_path / "app.log").read_text(encoding="utf-8")


async def test_double_stop_and_shutdown_finish_once(tmp_path: Path) -> None:
    app = Application(_write_config(tmp_path))
    await app.start()
    app.request_stop()
    app.request_stop()
    await asyncio.gather(app.shutdown(), app.shutdown())
    assert _leftovers() == []
    log_text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert log_text.count("Aplicación apagada") == 1
    assert log_text.count("Parada solicitada") == 1


async def test_close_session_finishes_after_last_window_closes(qtbot, tmp_path: Path) -> None:
    import importlib.util

    from PySide6.QtWidgets import QApplication, QWidget

    spec = importlib.util.spec_from_file_location(
        "localcompanion_main",
        _MAIN_PATH,
    )
    assert spec is not None and spec.loader is not None
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)

    qt_app = QApplication.instance()
    assert isinstance(qt_app, QApplication)
    qt_app.setQuitOnLastWindowClosed(False)
    app = Application(_write_config(tmp_path))
    await app.start()
    window = QWidget()
    qtbot.addWidget(window)
    window.show()
    tasks = entry._UiTasks()

    async def close_then_stop() -> None:
        await asyncio.sleep(0.05)
        window.close()
        await asyncio.sleep(0.05)
        assert asyncio.get_running_loop().is_running()
        app.request_stop()

    closer = asyncio.create_task(close_then_stop())
    await entry.close_session(app, window, None, tasks)
    await closer
    assert _leftovers() == []
    assert "Aplicación apagada" in (tmp_path / "app.log").read_text(encoding="utf-8")
