"""Pruebas del avatar."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from localcompanion.avatar.avatar_window import AvatarWindow
from localcompanion.avatar.expression_manager import ExpressionManager
from localcompanion.core.config import AvatarSettings
from localcompanion.personality.emotion import Emotion


def test_expression_mapping_and_missing_sprite(qtbot, tmp_path: Path) -> None:
    source = Path("assets/expressions")
    for name in (
        "happy.png",
        "happy_talking.png",
        "angry.png",
        "angry_talking.png",
        "embarrassed.png",
        "embarrassed_talking.png",
        "sad.png",
        "sad_talking.png",
        "smug.png",
        "smug_talking.png",
        "mischievous.png",
        "mischievous_talking.png",
    ):
        (tmp_path / name).write_bytes((source / name).read_bytes())
    (tmp_path / "sad.png").unlink()

    manager = ExpressionManager(tmp_path, 64)
    happy = manager.pixmap(Emotion.HAPPY.value, False)
    talking = manager.pixmap(Emotion.ANGRY.value, True)
    missing = manager.pixmap(Emotion.SAD.value, False)
    smug = ExpressionManager(source, 64).pixmap(Emotion.SMUG.value, False)
    mischievous = ExpressionManager(source, 64).pixmap(Emotion.MISCHIEVOUS.value, True)
    assert not happy.isNull()
    assert not talking.isNull()
    assert not smug.isNull()
    assert not mischievous.isNull()
    assert missing.toImage() == happy.toImage()


def test_avatar_window_flags_and_visibility(qtbot) -> None:
    settings = AvatarSettings(size_px=80, always_on_top=True)
    window = AvatarWindow(settings, ExpressionManager(Path("assets/expressions"), 80))
    qtbot.addWidget(window)
    window.apply_expression("angry", True, mouth=False, speaking=True)
    assert window._emotion == "angry"
    assert window._talking is True
    assert window.state.expression == "angry"
    assert window.state.mouth is False
    assert window.state.speaking is True
    flags = window.windowFlags()
    assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.WindowStaysOnTopHint
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus
    window.show()
    assert window.isVisible()
    window.hide()
    assert not window.isVisible()
    assert window._topmost_timer is not None
    assert window._topmost_timer.isActive()

    plain = AvatarWindow(
        AvatarSettings(size_px=80, always_on_top=False),
        ExpressionManager(Path("assets/expressions"), 80),
    )
    qtbot.addWidget(plain)
    assert plain._topmost_timer is None
