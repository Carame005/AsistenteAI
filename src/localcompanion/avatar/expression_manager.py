"""Selección del PNG según la emoción recibida."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap

from localcompanion.personality.emotion import DEFAULT_EMOTION, Emotion

logger = logging.getLogger(__name__)

_EXPRESSIONS = tuple(Emotion)


class ExpressionManager:
    """No decide la emoción: solo resuelve el archivo y escala el pixmap."""

    def __init__(self, expressions_dir: Path, size_px: int) -> None:
        self._dir = expressions_dir
        self._size = size_px
        self._cache: dict[tuple[str, bool], QPixmap] = {}
        self._missing: set[str] = set()
        self._check_files()

    def pixmap(self, emotion: str, talking: bool) -> QPixmap:
        key = (emotion, talking)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        path = self._path_for(emotion, talking)
        if not path.is_file():
            logger.error("Falta el sprite %s; se usa happy", path)
            path = self._path_for(DEFAULT_EMOTION.value, talking)
            if not path.is_file():
                path = self._path_for(DEFAULT_EMOTION.value, False)
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            logger.error("No se pudo cargar el sprite %s", path)
            pixmap = QPixmap(self._size, self._size)
            pixmap.fill(Qt.GlobalColor.transparent)
        scaled = pixmap.scaled(
            self._size,
            self._size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._cache[key] = scaled
        logger.debug("Sprite cargado emotion=%s talking=%s archivo=%s", emotion, talking, path.name)
        return scaled

    def _path_for(self, emotion: str, talking: bool) -> Path:
        suffix = "_talking" if talking else ""
        return self._dir / f"{emotion}{suffix}.png"

    def _check_files(self) -> None:
        for emotion in _EXPRESSIONS:
            for talking in (False, True):
                path = self._path_for(emotion.value, talking)
                if not path.is_file():
                    self._missing.add(path.name)
                    logger.error("Sprite ausente al arrancar: %s", path)
        if self._missing:
            logger.error(
                "Faltan %s sprites; el avatar usará happy cuando pueda", len(self._missing)
            )
        else:
            logger.debug("Todos los sprites de expresión están presentes en %s", self._dir)
