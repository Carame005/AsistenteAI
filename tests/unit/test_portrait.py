"""Pruebas del retrato de referencia."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QImage

from localcompanion.avatar.portrait import PortraitReference, encode_portrait_jpeg


def test_portrait_jpeg_is_reduced(qtbot) -> None:
    data = encode_portrait_jpeg(Path("assets/expressions/happy.png"), max_side=64)
    assert data[:2] == b"\xff\xd8"
    image = QImage.fromData(data, "JPEG")
    assert not image.isNull()
    assert max(image.width(), image.height()) == 64
    corner = image.pixelColor(0, 0)
    assert corner.red() > 200 and corner.green() > 200 and corner.blue() > 200


def test_missing_portrait_returns_none(qtbot, tmp_path: Path) -> None:
    reference = PortraitReference(tmp_path)
    assert reference.jpeg() is None
    assert reference.jpeg() is None
