"""Fixtures compartidas."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from localcompanion.core.config import LoggingSettings
from localcompanion.core.logging_setup import setup_logging, shutdown_logging


@pytest.fixture(autouse=True)
def _no_live_discord(monkeypatch: pytest.MonkeyPatch) -> None:
    """Las pruebas no abren el bot real aunque haya un token en el equipo."""
    monkeypatch.setattr("localcompanion.integrations.discord_text.bot_token", lambda: "")


@pytest.fixture
def log_settings(tmp_path: Path) -> LoggingSettings:
    return LoggingSettings(
        console_level="CRITICAL",
        file_path=tmp_path / "test.log",
        log_private_content=False,
    )


@pytest.fixture
def configured_logging(log_settings: LoggingSettings) -> Iterator[LoggingSettings]:
    setup_logging(log_settings)
    try:
        yield log_settings
    finally:
        shutdown_logging()
        logging.getLogger().handlers.clear()
