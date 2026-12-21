"""Pruebas de la sesión que deja el lanzador."""

from __future__ import annotations

from pathlib import Path

from localcompanion.core.launch_session import (
    LaunchSession,
    load_launch_session,
    save_launch_session,
)


def test_session_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "launch_session.json"
    save_launch_session(LaunchSession(llm_console_pid=11, app_console_pid=22), path)
    loaded = load_launch_session(path)
    assert loaded is not None
    assert loaded.llm_console_pid == 11
    assert loaded.app_console_pid == 22
    text = path.read_text(encoding="utf-8")
    assert "api_key" not in text
    assert "clave" not in text


def test_missing_session_is_ignored(tmp_path: Path) -> None:
    assert load_launch_session(tmp_path / "missing.json") is None


def test_broken_session_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "launch_session.json"
    path.write_text("{", encoding="utf-8")
    assert load_launch_session(path) is None
