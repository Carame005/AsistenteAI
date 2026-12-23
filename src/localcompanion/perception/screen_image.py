"""Captura reducida de la pantalla para el modelo de visión."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QImage

from localcompanion.perception.change_detector import ChangeDetector
from localcompanion.perception.screen_analyzer import ScreenAnalyzer

logger = logging.getLogger(__name__)

_BLACK_MEAN = 3.0
_JPEG_QUALITY = 80


def encode_jpeg(frame: np.ndarray, max_side: int) -> bytes:
    """Reduce el frame y lo codifica en JPEG. El frame llega en BGRA."""
    image = np.asarray(frame)
    height, width = image.shape[:2]
    bgra = np.ascontiguousarray(image[:, :, :4])
    qimage = QImage(bgra.data, width, height, width * 4, QImage.Format.Format_ARGB32).copy()
    if max(width, height) > max_side:
        qimage = qimage.scaled(
            max_side,
            max_side,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    payload = QByteArray()
    buffer = QBuffer(payload)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not qimage.save(buffer, "JPEG", _JPEG_QUALITY):
        raise RuntimeError("No se pudo codificar la captura en JPEG")
    buffer.close()
    return bytes(payload)


class ScreenImageProvider:
    """Entrega la última captura tapada, o nada si no sirve."""

    def __init__(
        self,
        analyzer: ScreenAnalyzer,
        *,
        enabled: bool,
        max_side: int,
        max_age_seconds: float,
        still_allowed: Callable[[], bool],
    ) -> None:
        self._analyzer = analyzer
        self.enabled = enabled
        self._max_side = max_side
        self._max_age = max_age_seconds
        self._still_allowed = still_allowed
        self.last_age_ms: int | None = None
        self.last_skip_reason: str | None = None
        self._last_sent: np.ndarray | None = None

    def latest(self, *, force: bool = True) -> bytes | None:
        self.last_age_ms = None
        self.last_skip_reason = None
        if not self.enabled or not self._still_allowed():
            self.last_skip_reason = "desactivada"
            return None
        frame = self._analyzer.last_frame
        captured_at = self._analyzer.last_frame_at
        if frame is None or captured_at is None:
            self.last_skip_reason = "sin_frame"
            return None
        age = time.monotonic() - captured_at
        self.last_age_ms = int(age * 1000)
        if age > self._max_age:
            self.last_skip_reason = "antigua"
            logger.debug("Captura demasiado antigua para la visión")
            return None
        if float(np.mean(frame[:, :, :3])) < _BLACK_MEAN:
            self.last_skip_reason = "negra"
            logger.debug("Captura casi negra; no se envía imagen")
            return None
        if not force and self._last_sent is not None and _nearly_identical(self._last_sent, frame):
            self.last_skip_reason = "identica"
            logger.debug("Captura casi idéntica; no se reenvía")
            return None
        try:
            encoded = encode_jpeg(frame, self._max_side)
            self._last_sent = np.array(frame, copy=True)
            return encoded
        except Exception:
            self.last_skip_reason = "sin_frame"
            logger.debug("No se pudo preparar la imagen de pantalla", exc_info=True)
            return None


def _nearly_identical(previous: np.ndarray, current: np.ndarray) -> bool:
    detector = ChangeDetector(0.02)
    detector.score(previous)
    score = detector.score(current)
    return score < 0.02
