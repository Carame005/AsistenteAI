"""Ventana transparente del avatar."""

from __future__ import annotations

import ctypes
import json
import logging
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QLabel, QWidget

from localcompanion.avatar.expression_manager import ExpressionManager
from localcompanion.avatar.state import AvatarState
from localcompanion.core.config import AvatarSettings
from localcompanion.personality.emotion import DEFAULT_EMOTION

logger = logging.getLogger(__name__)

UI_STATE_PATH = Path("data/ui_state.json")

_HWND_TOPMOST = -1
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010
_SWP_NOOWNERZORDER = 0x0200


class AvatarWindow(QWidget):
    """Representa la expresión recibida. No decide qué decir ni qué emoción mostrar."""

    def __init__(self, settings: AvatarSettings, expressions: ExpressionManager) -> None:
        super().__init__()
        self._expressions = expressions
        self._drag_offset: QPoint | None = None
        self._emotion = DEFAULT_EMOTION.value
        self._talking = False
        self.state = AvatarState()

        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if settings.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self._label = QLabel(self)
        self._label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.resize(settings.size_px, settings.size_px)
        self._label.resize(settings.size_px, settings.size_px)
        self.apply_expression(self._emotion, False)
        self._restore_position(settings)
        self._topmost_timer: QTimer | None = None
        if settings.always_on_top:
            self._topmost_timer = QTimer(self)
            self._topmost_timer.setInterval(int(settings.topmost_refresh_seconds * 1000))
            self._topmost_timer.timeout.connect(self._reassert_topmost)
            self._topmost_timer.start()
        logger.debug(
            "AvatarWindow creada size=%s always_on_top=%s", settings.size_px, settings.always_on_top
        )

    def apply_expression(
        self,
        emotion: str,
        talking: bool,
        mouth: bool | None = None,
        speaking: bool | None = None,
    ) -> None:
        self._emotion = emotion
        self._talking = talking
        self.state = AvatarState(
            expression=emotion,
            mouth=talking if mouth is None else mouth,
            speaking=talking if speaking is None else speaking,
        )
        pixmap = self._expressions.pixmap(emotion, talking)
        self._label.setPixmap(pixmap)
        self._label.resize(pixmap.size())
        self.resize(pixmap.size())
        logger.debug(
            "Avatar muestra expression=%s mouth=%s speaking=%s",
            self.state.expression,
            self.state.mouth,
            self.state.speaking,
        )

    def _reassert_topmost(self) -> None:
        try:
            ctypes.windll.user32.SetWindowPos(
                int(self.winId()),
                _HWND_TOPMOST,
                0,
                0,
                0,
                0,
                _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE | _SWP_NOOWNERZORDER,
            )
        except Exception:
            logger.debug("No se pudo reafirmar el avatar encima", exc_info=True)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() is Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_offset is not None:
            self._drag_offset = None
            self._save_position()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _restore_position(self, settings: AvatarSettings) -> None:
        saved = _read_position()
        if saved is not None:
            self.move(saved[0], saved[1])
            return
        if settings.position is not None:
            self.move(settings.position.x, settings.position.y)

    def _save_position(self) -> None:
        UI_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {"avatar": {"x": self.x(), "y": self.y()}}
        UI_STATE_PATH.write_text(json.dumps(payload), encoding="utf-8")
        logger.debug("Posición del avatar guardada x=%s y=%s", self.x(), self.y())


def _read_position() -> tuple[int, int] | None:
    from localcompanion.core.state_files import quarantine, read_json

    payload = read_json(UI_STATE_PATH)
    if payload is None:
        return None
    try:
        avatar = payload["avatar"]
        return int(avatar["x"]), int(avatar["y"])
    except (KeyError, TypeError, ValueError):
        quarantine(UI_STATE_PATH)
        logger.warning("No se pudo leer %s; se usa la posición por defecto", UI_STATE_PATH)
        return None
