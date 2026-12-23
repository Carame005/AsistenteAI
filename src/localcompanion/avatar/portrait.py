"""Retrato de Airi para que el modelo se reconozca en la pantalla."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from localcompanion.personality.emotion import DEFAULT_EMOTION

logger = logging.getLogger(__name__)

_JPEG_QUALITY = 85
DEFAULT_PORTRAIT_SIDE = 384


def encode_portrait_jpeg(path: Path, max_side: int = DEFAULT_PORTRAIT_SIDE) -> bytes:
    """Carga un sprite y lo entrega en JPEG reducido. El cliente de visión espera JPEG."""
    image = QImage(str(path))
    if image.isNull():
        raise RuntimeError(f"No se pudo leer el retrato {path}")
    if image.hasAlphaChannel():
        canvas = QImage(image.size(), QImage.Format.Format_RGB32)
        canvas.fill(QColor(245, 245, 245))
        painter = QPainter(canvas)
        painter.drawImage(0, 0, image)
        painter.end()
        image = canvas
    if max(image.width(), image.height()) > max_side:
        image = image.scaled(
            max_side,
            max_side,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    payload = QByteArray()
    buffer = QBuffer(payload)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "JPEG", _JPEG_QUALITY):
        raise RuntimeError(f"No se pudo codificar el retrato {path}")
    buffer.close()
    return bytes(payload)


class PortraitReference:
    """Entrega el JPEG de happy.png. Si falta, la visión sigue solo con la pantalla."""

    def __init__(self, expressions_dir: Path, max_side: int = DEFAULT_PORTRAIT_SIDE) -> None:
        self._path = expressions_dir / f"{DEFAULT_EMOTION.value}.png"
        self._max_side = max_side
        self._jpeg: bytes | None = None
        self._failed = False

    def jpeg(self) -> bytes | None:
        if self._jpeg is not None:
            return self._jpeg
        if self._failed:
            return None
        try:
            self._jpeg = encode_portrait_jpeg(self._path, self._max_side)
        except Exception:
            self._failed = True
            logger.exception("No se pudo preparar el retrato de referencia %s", self._path)
            return None
        logger.debug("Retrato de referencia listo KB=%s", max(1, len(self._jpeg) // 1024))
        return self._jpeg
