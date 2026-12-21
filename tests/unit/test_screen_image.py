"""Pruebas de la imagen de pantalla para la visión."""

from __future__ import annotations

import time

import numpy as np
from PySide6.QtGui import QImage

from localcompanion.perception.screen_analyzer import ScreenAnalyzer
from localcompanion.perception.screen_image import ScreenImageProvider, encode_jpeg


def _frame(value: int, side: int = 40) -> np.ndarray:
    frame = np.zeros((side, side, 4), dtype=np.uint8)
    frame[:, :, :3] = value
    frame[:, :, 3] = 255
    return frame


def test_encode_jpeg_respects_max_side(qtbot) -> None:
    data = encode_jpeg(_frame(80, side=200), max_side=64)
    assert data[:2] == b"\xff\xd8"
    image = QImage.fromData(data, "JPEG")
    assert not image.isNull()
    assert max(image.width(), image.height()) == 64


def _provider(analyzer: ScreenAnalyzer, *, allowed: bool = True) -> ScreenImageProvider:
    return ScreenImageProvider(
        analyzer,
        enabled=True,
        max_side=64,
        max_age_seconds=30,
        still_allowed=lambda: allowed,
    )


def test_provider_skips_old_black_and_disabled_frames(qtbot) -> None:
    analyzer = ScreenAnalyzer.__new__(ScreenAnalyzer)
    analyzer.last_frame = _frame(90)
    analyzer.last_frame_at = time.monotonic() - 120
    assert _provider(analyzer).latest() is None

    analyzer.last_frame = _frame(0)
    analyzer.last_frame_at = time.monotonic()
    assert _provider(analyzer).latest() is None

    analyzer.last_frame = _frame(90)
    analyzer.last_frame_at = time.monotonic()
    assert _provider(analyzer, allowed=False).latest() is None
    encoded = _provider(analyzer).latest()
    assert encoded is not None
    assert encoded[:2] == b"\xff\xd8"
