"""Captura del monitor principal o de una región con MSS."""

from __future__ import annotations

import logging
from collections.abc import Callable

import numpy as np

from localcompanion.perception.window_info import Rect

logger = logging.getLogger(__name__)

CaptureFn = Callable[[], np.ndarray]


class ScreenCapture:
    """Devuelve la captura en memoria. No escribe archivos."""

    def __init__(self, grab: CaptureFn | None = None) -> None:
        self._grab = grab
        self.origin = (0, 0)

    def capture(self, region: Rect | None = None) -> np.ndarray:
        if self._grab is None:
            if region is None:
                frame, self.origin = _grab_primary()
            else:
                frame, self.origin = _grab_region(region)
        else:
            frame = np.asarray(self._grab())
        logger.debug(
            "Captura de pantalla forma=%s origen=%s region=%s",
            frame.shape,
            self.origin,
            region,
        )
        return frame


def _grab_primary() -> tuple[np.ndarray, tuple[int, int]]:
    from mss import MSS

    with MSS() as sct:
        monitor = sct.monitors[1]
        shot = sct.grab(monitor)
        frame = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(shot.height, shot.width, 4)
        return frame.copy(), (int(monitor["left"]), int(monitor["top"]))


def _grab_region(region: Rect) -> tuple[np.ndarray, tuple[int, int]]:
    from mss import MSS

    left, top, right, bottom = region
    with MSS() as sct:
        virtual = sct.monitors[0]
        grab_left = max(left, int(virtual["left"]))
        grab_top = max(top, int(virtual["top"]))
        grab_right = min(right, int(virtual["left"]) + int(virtual["width"]))
        grab_bottom = min(bottom, int(virtual["top"]) + int(virtual["height"]))
        grab_width = grab_right - grab_left
        grab_height = grab_bottom - grab_top
        if grab_width < 8 or grab_height < 8:
            logger.debug("Región de ventana fuera de pantalla; se captura el monitor")
            return _grab_primary()
        shot = sct.grab(
            {
                "left": grab_left,
                "top": grab_top,
                "width": grab_width,
                "height": grab_height,
            }
        )
        frame = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(shot.height, shot.width, 4)
        return frame.copy(), (grab_left, grab_top)
