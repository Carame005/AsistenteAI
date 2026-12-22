"""Validación de la respuesta del modelo."""

from __future__ import annotations

import logging
import re

from pydantic import BaseModel, ConfigDict

from localcompanion.personality.emotion import ALLOWED_EMOTIONS, DEFAULT_EMOTION, Emotion

logger = logging.getLogger(__name__)

_TAG = re.compile(r"\[([^\[\]]*)\]")
_WORD = re.compile(r"^[A-Za-z_]+$")
_EMOJI = re.compile(
    "["
    "\U0001f000-\U0001faff"
    "\U00002600-\U000027bf"
    "\U00002300-\U000023ff"
    "\U00002b00-\U00002bff"
    "\U0000fe0f"
    "\U0000200d"
    "]+"
)
_SPACES = re.compile(r"[ \t]{2,}")


class ParsedResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    emotion: Emotion


class ResponseParser:
    """Acepta etiquetas de emoción conocidas y el texto visible."""

    def parse(self, raw: str) -> ParsedResponse:
        emotion, text, warnings = strip_emotion_tags(raw)
        text = strip_emojis(text).strip()
        for warning in warnings:
            logger.warning("%s", warning)
        logger.debug("Respuesta parseada emocion=%s caracteres=%s", emotion, len(text))
        return ParsedResponse(text=text, emotion=emotion)


class StreamingEmotionFilter:
    """Quita las etiquetas de emoción y las entrega junto al texto visible."""

    def __init__(self) -> None:
        self._buffer = ""

    def feed(self, chunk: str) -> list[tuple[str, str | None]]:
        self._buffer += chunk
        ready, self._buffer = _split_incomplete_tag(self._buffer)
        return _emit_pieces(ready)

    def finish(self) -> list[tuple[str, str | None]]:
        ready = self._buffer
        self._buffer = ""
        return _emit_pieces(ready)


def strip_emojis(text: str) -> str:
    """Quita pictogramas. Deja letras, tildes, eñes y signos españoles."""
    cleaned = _EMOJI.sub("", text)
    return _SPACES.sub(" ", cleaned)


def strip_emotion_tags(raw: str) -> tuple[Emotion, str, list[str]]:
    """Quita todas las etiquetas de una palabra y toma la emoción de la primera."""
    emotion = DEFAULT_EMOTION
    found = False
    warnings: list[str] = []
    pieces: list[str] = []
    cursor = 0
    for match in _TAG.finditer(raw):
        label = match.group(1).strip()
        if not _WORD.match(label):
            continue
        pieces.append(raw[cursor : match.start()])
        cursor = match.end()
        resolved, warning = _resolve_label(label)
        if warning:
            warnings.append(warning)
        if not found:
            emotion = resolved
            found = True
    pieces.append(raw[cursor:])
    text = _SPACES.sub(" ", "".join(pieces)).strip()
    if not found and text:
        warnings.append("Respuesta sin etiqueta de emoción; se usa happy")
    return emotion, text, warnings


def split_emotion(raw: str) -> tuple[Emotion, str, str | None]:
    emotion, text, warnings = strip_emotion_tags(raw)
    warning = warnings[0] if warnings else None
    return emotion, text, warning


def _resolve_label(label: str) -> tuple[Emotion, str | None]:
    normalized = label.lower()
    if normalized in ALLOWED_EMOTIONS:
        return Emotion(normalized), None
    return (
        DEFAULT_EMOTION,
        f"Etiqueta de emoción no permitida {label!r}; se usa happy",
    )


def _split_incomplete_tag(buffer: str) -> tuple[str, str]:
    open_at = buffer.rfind("[")
    if open_at == -1 or "]" in buffer[open_at:]:
        return buffer, ""
    return buffer[:open_at], buffer[open_at:]


def _emit_pieces(text: str) -> list[tuple[str, str | None]]:
    if not text:
        return []
    pieces: list[tuple[str, str | None]] = []
    cursor = 0
    pending: str | None = None
    found_tag = False
    for match in _TAG.finditer(text):
        label = match.group(1).strip()
        if not _WORD.match(label):
            continue
        before = strip_emojis(text[cursor : match.start()])
        if before or pending is not None:
            pieces.append((before, pending))
        resolved, warning = _resolve_label(label)
        if warning:
            logger.warning("%s", warning)
        pending = resolved.value
        found_tag = True
        cursor = match.end()
    rest = strip_emojis(text[cursor:])
    if found_tag and pending is not None:
        rest = rest.lstrip()
    if rest or pending is not None:
        pieces.append((rest, pending))
    return [(piece, emotion) for piece, emotion in pieces if piece or emotion is not None]
