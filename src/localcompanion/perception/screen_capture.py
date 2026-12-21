"""Captura del monitor principal con MSS."""

from __future__ import annotations

import logging
from collections.abc import Callable

import numpy as np

logger = logging.getLogger(__name__)

CaptureFn = Callable[[], np.ndarray]


class ScreenCapture:
    """Devuelve la captura en memoria. No escribe archivos."""

    def __init__(self, grab: CaptureFn | None = None) -> None:
        self._grab = grab
        self.origin = (0, 0)

    def capture(self) -> np.ndarray:
        if self._grab is None:
            frame, self.origin = _grab_primary()
        else:
            frame = np.asarray(self._grab())
        logger.debug("Captura de pantalla forma=%s origen=%s", frame.shape, self.origin)
        return frame


def _grab_primary() -> tuple[np.ndarray, tuple[int, int]]:
    from mss import MSS

    with MSS() as sct:
        monitor = sct.monitors[1]
        shot = sct.grab(monitor)
        frame = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(shot.height, shot.width, 4)
        return frame.copy(), (int(monitor["left"]), int(monitor["top"]))
