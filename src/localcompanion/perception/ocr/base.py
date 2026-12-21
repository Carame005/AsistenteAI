"""Interfaz de un motor de OCR."""

from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np


class OcrEngine(ABC):
    @abstractmethod
    async def recognize(self, image: np.ndarray) -> str:
        raise NotImplementedError

    @abstractmethod
    async def health_check(self) -> bool:
        raise NotImplementedError
