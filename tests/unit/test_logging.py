"""Pruebas del logging de depuración."""

from __future__ import annotations

import logging
import sys

from localcompanion.core.config import LoggingSettings
from localcompanion.core.logging_setup import private, setup_logging, shutdown_logging


def test_debug_messages_are_written_to_file(log_settings: LoggingSettings) -> None:
    setup_logging(log_settings)
    try:
        logging.getLogger("localcompanion.test").debug("mensaje de depuracion")
        for handler in logging.getLogger().handlers:
            handler.flush()
        text = log_settings.file_path.read_text(encoding="utf-8")
    finally:
        shutdown_logging()
    assert "mensaje de depuracion" in text
    assert "DEBUG" in text


def test_private_redacts_by_default(configured_logging: LoggingSettings) -> None:
    assert private("hola") == "<redacted len=4>"


def test_private_returns_content_when_enabled(tmp_path) -> None:
    settings = LoggingSettings(
        console_level="CRITICAL",
        file_path=tmp_path / "private.log",
        log_private_content=True,
    )
    setup_logging(settings)
    try:
        assert private("hola") == "hola"
    finally:
        shutdown_logging()


def test_uncaught_exception_is_logged(log_settings: LoggingSettings) -> None:
    setup_logging(log_settings)
    try:
        try:
            raise RuntimeError("fallo no controlado")
        except RuntimeError:
            sys.excepthook(*sys.exc_info())
        for handler in logging.getLogger().handlers:
            handler.flush()
        text = log_settings.file_path.read_text(encoding="utf-8")
    finally:
        shutdown_logging()
    assert "Excepción no controlada" in text
    assert "fallo no controlado" in text
