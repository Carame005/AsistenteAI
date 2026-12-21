"""Comparación ligera entre capturas consecutivas."""

from __future__ import annotations

import numpy as np

_THUMB_HEIGHT = 36
_THUMB_WIDTH = 64


class ChangeDetector:
    """Reduce la captura y mide la diferencia media con la anterior."""

    def __init__(self, threshold: float) -> None:
        self.threshold = threshold
        self._previous: np.ndarray | None = None

    def score(self, frame: np.ndarray) -> float:
        thumb = _thumbnail(frame)
        if self._previous is None:
            self._previous = thumb
            return 1.0
        delta = np.mean(np.abs(thumb.astype(np.float32) - self._previous.astype(np.float32)))
        self._previous = thumb
        return float(delta / 255.0)

    def is_significant(self, frame: np.ndarray) -> tuple[bool, float]:
        value = self.score(frame)
        return value >= self.threshold, value

    def reset(self) -> None:
        self._previous = None


def _thumbnail(frame: np.ndarray) -> np.ndarray:
    image = np.asarray(frame)
    if image.ndim == 3:
        gray = image[..., :3].mean(axis=2)
    else:
        gray = image
    rows = np.linspace(0, gray.shape[0] - 1, _THUMB_HEIGHT).astype(int)
    cols = np.linspace(0, gray.shape[1] - 1, _THUMB_WIDTH).astype(int)
    return gray[rows][:, cols].astype(np.uint8)
