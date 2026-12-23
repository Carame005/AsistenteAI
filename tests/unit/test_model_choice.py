"""Elección y reinicio del modelo local."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from localcompanion.ai.llm_server import ModelSwitchError, PortOwner, stop_owned_server
from localcompanion.ai.model_choice import (
    installed_quants,
    load_choice,
    preferred_quant,
    save_choice,
)
from localcompanion.core.launch_session import LaunchSession, save_launch_session


def _touch_models(root: Path, *names: str) -> None:
    folder = root / "models" / "llm"
    folder.mkdir(parents=True)
    for name in names:
        (folder / name).write_bytes(b"gguf")


def test_preferred_quant_uses_saved_choice(tmp_path: Path) -> None:
    _touch_models(
        tmp_path,
        "gemma-4-E4B_q4_0-it.gguf",
        "google_gemma-4-E4B-it-Q6_K.gguf",
    )
    choice = tmp_path / "model_choice.json"
    save_choice("q6", choice)
    assert load_choice(choice) == "q6"
    assert preferred_quant(tmp_path, choice) == "q6"
    assert installed_quants(tmp_path) == ("q4", "q6")


def test_missing_saved_model_falls_back_to_q4(tmp_path: Path) -> None:
    _touch_models(tmp_path, "gemma-4-E4B_q4_0-it.gguf", "gemma-4-E4B-it-Q8_0.gguf")
    choice = tmp_path / "model_choice.json"
    save_choice("q6", choice)
    assert preferred_quant(tmp_path, choice) == "q4"


def test_launcher_reads_saved_quant(tmp_path: Path, monkeypatch) -> None:
    spec = importlib.util.spec_from_file_location(
        "launcher",
        Path("scripts/launcher.py"),
    )
    assert spec is not None and spec.loader is not None
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    _touch_models(
        tmp_path,
        "gemma-4-E4B_q4_0-it.gguf",
        "gemma-4-E4B-it-Q8_0.gguf",
    )
    choice = tmp_path / "data" / "model_choice.json"
    choice.parent.mkdir()
    choice.write_text('{"quant": "q8"}', encoding="utf-8")
    monkeypatch.delenv("LOCALCOMPANION_MODEL", raising=False)
    assert (
        launcher.resolve_model(tmp_path) == tmp_path / "models" / "llm" / "gemma-4-E4B-it-Q8_0.gguf"
    )


def test_stop_refuses_foreign_listener(tmp_path: Path) -> None:
    stopped: list[int] = []

    def inspect(_port: int) -> PortOwner:
        return PortOwner(pid=44, owned=False)

    try:
        stop_owned_server(
            8090,
            session_path=tmp_path / "launch_session.json",
            inspect=inspect,
            stop_tree=stopped.append,
            in_use=lambda _port: True,
        )
    except ModelSwitchError as exc:
        assert "no es el servidor" in str(exc)
    else:
        raise AssertionError("debía rechazar un proceso ajeno")
    assert stopped == []


def test_stop_closes_launcher_console(tmp_path: Path) -> None:
    session_path = tmp_path / "launch_session.json"
    save_launch_session(LaunchSession(llm_console_pid=15, app_console_pid=16), session_path)
    stopped: list[int] = []
    listening = {"value": True}

    def inspect(_port: int) -> PortOwner | None:
        if not listening["value"]:
            return None
        return PortOwner(pid=90, owned=True)

    def stop_tree(pid: int) -> None:
        stopped.append(pid)
        listening["value"] = False

    stop_owned_server(
        8090,
        session_path=session_path,
        inspect=inspect,
        stop_tree=stop_tree,
        in_use=lambda _port: listening["value"],
    )
    assert stopped == [15]
