"""Contexto de la conversación en la sesión actual."""

from __future__ import annotations

import logging

from localcompanion.ai.llm_client import ChatMessage

logger = logging.getLogger(__name__)


class ContextBuilder:
    """Historial en memoria. La persistencia llega en una fase posterior."""

    def __init__(self, recent_message_limit: int) -> None:
        self._limit = recent_message_limit
        self._messages: list[ChatMessage] = []

    @property
    def messages(self) -> tuple[ChatMessage, ...]:
        return tuple(self._messages)

    def add(self, role: str, content: str) -> None:
        self._messages.append(ChatMessage(role=role, content=content))
        logger.debug(
            "Mensaje añadido al contexto role=%s total=%s",
            role,
            len(self._messages),
        )

    def replace(self, messages: list[ChatMessage]) -> None:
        self._messages = list(messages)
        logger.debug("Contexto restaurado; mensajes=%s", len(self._messages))

    def build(self, system_prompt: str, extra: str | None = None) -> list[ChatMessage]:
        window = self._messages[-self._limit :]
        prompt = system_prompt if not extra else f"{system_prompt}\n\n{extra}"
        built = [ChatMessage(role="system", content=prompt), *window]
        logger.debug(
            "Contexto construido: sistema + %s mensajes (límite=%s, historial=%s)",
            len(window),
            self._limit,
            len(self._messages),
        )
        return built
