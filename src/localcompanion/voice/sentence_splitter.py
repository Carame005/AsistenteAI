"""Parte el texto en frases a medida que llega el streaming."""

from __future__ import annotations

import re

_END = re.compile(r"[.!?…]+")
_ABBREV = {
    "sr",
    "sra",
    "srta",
    "dr",
    "dra",
    "ud",
    "uds",
    "etc",
    "ej",
    "vs",
    "mr",
    "mrs",
    "ms",
    "prof",
}


class SentenceSplitter:
    """Acumula fragmentos y entrega frases completas."""

    def __init__(self) -> None:
        self._buffer = ""

    def feed(self, chunk: str) -> list[str]:
        self._buffer += chunk
        return self._take(final=False)

    def flush(self) -> list[str]:
        return self._take(final=True)

    def reset(self) -> None:
        self._buffer = ""

    def _take(self, *, final: bool) -> list[str]:
        sentences: list[str] = []
        while True:
            cut = _sentence_end(self._buffer)
            if cut is None:
                break
            sentence = self._buffer[:cut].strip()
            self._buffer = self._buffer[cut:].lstrip()
            if sentence:
                sentences.append(sentence)
        if final:
            tail = self._buffer.strip()
            self._buffer = ""
            if tail:
                sentences.append(tail)
        return sentences


def _sentence_end(text: str) -> int | None:
    for match in _END.finditer(text):
        end = match.end()
        if end < len(text) and not text[end].isspace():
            continue
        if end == len(text):
            return None
        word = _word_before(text, match.start())
        if word.lower().rstrip(".") in _ABBREV:
            continue
        return end
    newline = text.find("\n")
    if newline != -1:
        return newline + 1
    return None


def _word_before(text: str, index: int) -> str:
    start = index
    while start > 0 and (text[start - 1].isalnum() or text[start - 1] == "."):
        start -= 1
    return text[start:index]
