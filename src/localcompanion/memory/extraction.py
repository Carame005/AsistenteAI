"""Extracción prudente de recuerdos a partir de lo que dice el usuario."""

from __future__ import annotations

import re
from dataclasses import dataclass

CATEGORIES = ("interes", "proyecto", "preferencia", "decision", "contexto")

_REMEMBER = re.compile(
    r"(?:recuerda(?:\s+que)?|no olvides(?:\s+que)?|acu[eé]rdate(?:\s+de)?(?:\s+que)?)\s+(.+)",
    re.IGNORECASE,
)
_PROJECT = re.compile(
    r"(?:estoy trabajando en|mi proyecto(?:\s+actual)?(?:\s+es)?|trabajo en)\s+(.+)",
    re.IGNORECASE,
)
_INTEREST = re.compile(
    r"(?:me interesa|me interesan|me apasiona|me apasionan)\s+(.+)",
    re.IGNORECASE,
)
_PREFERENCE = re.compile(
    r"(?:prefiero|siempre prefiero|no me gusta que|me gusta que)\s+(.+)",
    re.IGNORECASE,
)
_DURABLE_LIKE = re.compile(
    r"(?:siempre me gusta|en general me gusta|me gusta mucho)\s+(.+)",
    re.IGNORECASE,
)
_DECISION = re.compile(
    r"(?:he decidido|decid[ií]|a partir de ahora)\s+(.+)",
    re.IGNORECASE,
)
_CASUAL = re.compile(
    r"\b(hoy|ahora mismo|esta vez|de momento|por ahora)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class MemoryCandidate:
    content: str
    kind: str
    category: str
    explicit: bool


def extract_candidates(user_text: str) -> list[MemoryCandidate]:
    """Devuelve como mucho un candidato claro. No convierte una opinión puntual en recuerdo."""
    text = " ".join(user_text.strip().split())
    if len(text) < 12 or text.endswith("?"):
        return []
    found = (
        _match(_REMEMBER, text, "hecho", "contexto", explicit=True)
        or _match(_PROJECT, text, "hecho", "proyecto", explicit=False)
        or _match(_INTEREST, text, "hecho", "interes", explicit=False)
        or _match(_PREFERENCE, text, "hecho", "preferencia", explicit=False)
        or _match(_DURABLE_LIKE, text, "hecho", "preferencia", explicit=False)
        or _match(_DECISION, text, "hecho", "decision", explicit=False)
    )
    if found is None:
        return []
    if not found.explicit and _CASUAL.search(text):
        return []
    return [found]


def normalize_memory(text: str) -> str:
    cleaned = re.sub(r"[^\wáéíóúüñÁÉÍÓÚÜÑ\s]", " ", text.lower())
    return " ".join(cleaned.split())


def _match(
    pattern: re.Pattern[str],
    text: str,
    kind: str,
    category: str,
    *,
    explicit: bool,
) -> MemoryCandidate | None:
    match = pattern.search(text)
    if match is None:
        return None
    content = match.group(1).strip(" .,:;")
    if len(content) < 4:
        return None
    if explicit:
        category = _category_for(content)
    return MemoryCandidate(content=content, kind=kind, category=category, explicit=explicit)


def _category_for(content: str) -> str:
    lowered = content.lower()
    if any(word in lowered for word in ("proyecto", "trabaj", "fitai", "localcompanion")):
        return "proyecto"
    if any(word in lowered for word in ("prefier", "gusta", "explica", "humor")):
        return "preferencia"
    if any(word in lowered for word in ("interes", "juego", "program")):
        return "interes"
    if "decid" in lowered:
        return "decision"
    return "contexto"
