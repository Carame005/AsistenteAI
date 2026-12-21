"""Construcción del mensaje de sistema."""

from __future__ import annotations

import logging
from collections.abc import Sequence

logger = logging.getLogger(__name__)

DEFAULT_SYSTEM_PROMPT = (
    "Eres LocalCompanion, un compañero virtual de escritorio. "
    "Responde en español, de forma breve, cercana y clara. "
    "No des órdenes al sistema ni inventes acciones que la aplicación deba ejecutar."
)


class PromptManager:
    """Arma el prompt de sistema a partir de fragmentos de personalidad."""

    def __init__(self, fragments: Sequence[str] | None = None) -> None:
        self._fragments = list(fragments) if fragments else [DEFAULT_SYSTEM_PROMPT]

    def set_fragments(self, fragments: Sequence[str]) -> None:
        self._fragments = list(fragments) if fragments else [DEFAULT_SYSTEM_PROMPT]
        logger.debug("Prompt de sistema actualizado; fragmentos=%s", len(self._fragments))

    def system_prompt(self) -> str:
        prompt = "\n".join(fragment.strip() for fragment in self._fragments if fragment.strip())
        logger.debug("Prompt de sistema generado; caracteres=%s", len(prompt))
        return prompt or DEFAULT_SYSTEM_PROMPT
