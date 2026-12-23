"""Integración de iniciativa, migración y configuración recuperable."""

from __future__ import annotations

import asyncio
from pathlib import Path

import numpy as np

from fakes import FakeLLMClient
from localcompanion.core.application import Application
from localcompanion.core.events import AIResponseCompleted, BaseEvent, EventType
from localcompanion.core.state_manager import AppState
from localcompanion.memory.database import SCHEMA_VERSION, Database
from localcompanion.perception.ocr.base import OcrEngine
from localcompanion.perception.screen_capture import ScreenCapture
from localcompanion.perception.window_info import WindowInfo, WindowReader


class _Capture(ScreenCapture):
    def capture(self, region=None) -> np.ndarray:
        return np.full((32, 48, 4), 40, dtype=np.uint8)


class _Ocr(OcrEngine):
    async def recognize(self, image: np.ndarray) -> str:
        return "pantalla de prueba con texto visible"

    async def health_check(self) -> bool:
        return True


class _Windows(WindowReader):
    def read(self) -> WindowInfo:
        return WindowInfo(executable="editor.exe", title="Notas")


def _config(tmp_path: Path, *, broken: bool = False) -> Path:
    path = tmp_path / "settings.yaml"
    if broken:
        path.write_text("app: [\n", encoding="utf-8")
        return path
    path.write_text(
        "\n".join(
            [
                "logging:",
                "  console_level: CRITICAL",
                f"  file_path: {(tmp_path / 'app.log').as_posix()}",
                "memory:",
                f"  database_path: {(tmp_path / 'memory.sqlite3').as_posix()}",
                "perception:",
                "  screen_observation_enabled: false",
                "behavior:",
                "  autonomous_actions_enabled: false",
                "  global_cooldown_seconds: 0",
                "  event_cooldown_seconds: 0",
                "  user_activity_grace_seconds: 0",
                "  min_summary_change: 0.1",
                "discord:",
                "  enabled: false",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


async def test_start_and_shutdown_with_fakes(tmp_path: Path) -> None:
    app = Application(
        _config(tmp_path),
        llm_client=FakeLLMClient(["[happy] listo"]),
        screen_capture=_Capture(),
        ocr_engine=_Ocr(),
        window_reader=_Windows(),
    )
    await app.start()
    assert app.state is not None
    assert app.state.state is AppState.IDLE
    assert app.behavior is not None
    assert app.behavior.initiative_enabled is False
    await app.shutdown()
    assert app.state.state is AppState.SHUTTING_DOWN


async def test_screen_initiative_produces_comment(tmp_path: Path) -> None:
    client = FakeLLMClient(["[happy] Veo las notas"])
    app = Application(
        _config(tmp_path),
        llm_client=client,
        screen_capture=_Capture(),
        ocr_engine=_Ocr(),
        window_reader=_Windows(),
    )
    await app.start()
    assert app.bus is not None
    assert app.screen_watcher is not None
    assert app.behavior is not None
    done = asyncio.Event()
    texts: list[str] = []

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, AIResponseCompleted)
        if event.text:
            texts.append(event.text)
            done.set()

    app.bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    app.screen_watcher.enabled = True
    app.behavior.set_initiative(True)
    try:
        await app.screen_watcher.tick()
        async with asyncio.timeout(2):
            await done.wait()
        assert texts == ["Veo las notas"]
        assert client.calls == 1
    finally:
        await app.shutdown()


async def test_corrupt_config_starts_with_defaults(tmp_path: Path) -> None:
    app = Application(_config(tmp_path, broken=True), llm_client=FakeLLMClient())
    await app.start()
    try:
        assert app.state is not None
        assert app.state.state is AppState.IDLE
        assert app.startup_notices
        assert (tmp_path / "settings.yaml.bak").is_file()
    finally:
        await app.shutdown()


def test_migration_from_unversioned_database(tmp_path: Path) -> None:
    path = tmp_path / "memory.sqlite3"
    database = Database(path)
    database.connection.execute("PRAGMA user_version = 0")
    database.connection.commit()
    database.close()

    reopened = Database(path)
    version = reopened.connection.execute("PRAGMA user_version").fetchone()[0]
    reopened.close()
    assert version == SCHEMA_VERSION
