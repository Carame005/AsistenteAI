"""Validación de la respuesta del modelo."""

from __future__ import annotations

import logging
import re

from pydantic import BaseModel, ConfigDict

from localcompanion.personality.emotion import ALLOWED_EMOTIONS, DEFAULT_EMOTION, Emotion

logger = logging.getLogger(__name__)

_TAG = re.compile(r"^\s*\[([^\[\]]*)\]\s*(.*)$", re.DOTALL)


class ParsedResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    emotion: Emotion


class ResponseParser:
    """Acepta solo una etiqueta de emoción conocida y el texto visible."""

    def parse(self, raw: str) -> ParsedResponse:
        emotion, text, warning = split_emotion(raw)
        if warning:
            logger.warning("%s", warning)
        logger.debug("Respuesta parseada emocion=%s caracteres=%s", emotion, len(text))
        return ParsedResponse(text=text, emotion=emotion)


class StreamingEmotionFilter:
    """Retiene la etiqueta inicial para no mostrarla durante el streaming."""

    def __init__(self) -> None:
        self._buffer = ""
        self._decided = False

    def feed(self, chunk: str) -> str:
        if self._decided:
            return chunk
        self._buffer += chunk
        if _waiting_for_tag(self._buffer):
            return ""
        self._decided = True
        _emotion, text, _warning = split_emotion(self._buffer)
        self._buffer = ""
        return text

    def finish(self) -> str:
        if self._decided:
            return ""
        self._decided = True
        _emotion, text, _warning = split_emotion(self._buffer)
        self._buffer = ""
        return text


def split_emotion(raw: str) -> tuple[Emotion, str, str | None]:
    match = _TAG.match(raw)
    if match is None:
        text = raw.strip()
        if not text:
            return DEFAULT_EMOTION, "", None
        return DEFAULT_EMOTION, text, "Respuesta sin etiqueta de emoción; se usa happy"
    label = match.group(1).strip().lower()
    text = match.group(2).strip()
    if label not in ALLOWED_EMOTIONS:
        return (
            DEFAULT_EMOTION,
            text,
            f"Etiqueta de emoción no permitida {label!r}; se usa happy",
        )
    return Emotion(label), text, None


def _waiting_for_tag(buffer: str) -> bool:
    stripped = buffer.lstrip()
    if not stripped:
        return True
    if not stripped.startswith("["):
        return False
    return "]" not in stripped
