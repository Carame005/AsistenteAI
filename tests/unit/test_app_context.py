"""Pruebas de fichas de contexto y clasificación de la aplicación activa."""

from __future__ import annotations

from pathlib import Path

from localcompanion.perception.app_context import (
    CHAT_ATTENTION,
    GAME_ATTENTION,
    ObservationSnapshot,
    classify_kind,
    load_app_context,
    observation_prompt,
    window_changed_drastically,
)
from localcompanion.perception.window_info import WindowInfo, executable_name, usable_rect


def test_executable_name_and_usable_rect() -> None:
    window = WindowInfo("Canal", "C:/Users/me/Discord.exe", pid=12)
    assert executable_name(window) == "Discord.exe"
    assert usable_rect((0, 0, 40, 40)) is None
    assert usable_rect((10, 20, 210, 220)) == (10, 20, 210, 220)


def test_chat_and_fullscreen_classification() -> None:
    discord = WindowInfo("general", "C:/Apps/Discord.exe", pid=3, rect=(0, 0, 800, 600))
    game = WindowInfo(
        "Hades",
        "C:/Games/Hades.exe",
        pid=4,
        rect=(0, 0, 1920, 1080),
    )
    monitor = (0, 0, 1920, 1080)
    assert classify_kind(discord, monitor_rect=monitor) == "chat"
    assert classify_kind(game, monitor_rect=monitor) == "game"
    editor = WindowInfo("Notas", "C:/Apps/editor.exe", pid=5, rect=(100, 100, 700, 500))
    assert classify_kind(editor, monitor_rect=monitor) == "other"
    opera = WindowInfo("YouTube", "C:/Apps/opera.exe", pid=6, rect=(0, 0, 1920, 1080))
    desktop = WindowInfo("Escritorio", "C:/Windows/explorer.exe", pid=7, rect=(0, 0, 1920, 1080))
    assert classify_kind(opera, monitor_rect=monitor) == "other"
    assert classify_kind(desktop, monitor_rect=monitor) == "other"


def test_context_sheet_overrides_kind_and_stays_in_folder(tmp_path: Path) -> None:
    folder = tmp_path / "contexts"
    folder.mkdir()
    (folder / "hades.md").write_text(
        "kind: game\nZagreus intenta escapar del inframundo.\n",
        encoding="utf-8",
    )
    (folder / "discord.md").write_text("kind: chat\nCanal de amigos.\n", encoding="utf-8")
    window = WindowInfo("Hades", "C:/Games/hades.exe", pid=9)
    context = load_app_context(window, folder)
    assert context.kind == "game"
    assert "Zagreus" in context.sheet
    assert context.attention == GAME_ATTENTION
    chat = load_app_context(WindowInfo("amigos", "Discord.exe", pid=2), folder)
    assert chat.kind == "chat"
    assert chat.attention == CHAT_ATTENTION
    missing = load_app_context(WindowInfo("x", "foo bar.exe", pid=1), folder)
    assert missing.sheet == ""


def test_observation_prompt_includes_window_ocr_and_sheet() -> None:
    window = WindowInfo("general", "Discord.exe", pid=2)
    context = load_app_context(window, Path("config/contexts"))
    snapshot = ObservationSnapshot(
        application="Discord.exe",
        title="general",
        executable="Discord.exe",
        pid=2,
        ocr_text="Ana: hola equipo",
        summary="Aplicación activa: Discord.exe | Título: general | Texto: Ana: hola equipo",
        context=context,
        captured_at=1.0,
    )
    prompt = observation_prompt(snapshot)
    assert "Aplicación activa: Discord.exe | Título: general" in prompt
    assert "últimos mensajes" in prompt
    assert "Ana: hola equipo" in prompt
    assert "lista de servidores" in prompt or "barras laterales" in prompt


def test_window_change_detects_process_switch() -> None:
    game = WindowInfo("Hades", "C:/Games/Hades.exe", pid=10)
    same = WindowInfo("Hades - pausa", "C:/Games/Hades.exe", pid=10)
    other = WindowInfo("YouTube", "C:/Apps/chrome.exe", pid=11)
    assert window_changed_drastically(game, same) is False
    assert window_changed_drastically(game, other) is True
