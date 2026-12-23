"""Contexto de la conversación en la sesión actual."""

from __future__ import annotations

import logging

from localcompanion.ai.llm_client import ChatMessage

logger = logging.getLogger(__name__)

SPONTANEOUS_MARK = "(Airi mira la pantalla y comenta por su cuenta)"


class ContextBuilder:
    """Historial de la sesión. La persistencia la hace la memoria, fuera de este objeto."""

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

    def add_spontaneous(self, text: str) -> None:
        """Guarda un comentario espontáneo como un turno propio, para que no se junte."""
        self.add("user", SPONTANEOUS_MARK)
        self.add("assistant", text)

    def replace(self, messages: list[ChatMessage]) -> None:
        self._messages = list(messages)
        logger.debug("Contexto restaurado; mensajes=%s", len(self._messages))

    def build(
        self,
        system_prompt: str,
        extra: str | None = None,
        *,
        final_user: str | None = None,
        images: tuple[bytes, ...] = (),
    ) -> list[ChatMessage]:
        window = list(self._messages[-self._limit :])
        if final_user and final_user.strip():
            window.append(ChatMessage(role="user", content=final_user.strip()))
        prompt = system_prompt if not extra else f"{system_prompt}\n\n{extra}"
        built = [ChatMessage(role="system", content=prompt), *_normalize(window)]
        if images:
            built = _attach_images(built, images)
        logger.debug(
            "Contexto construido: sistema + %s mensajes (límite=%s, historial=%s)",
            len(built) - 1,
            self._limit,
            len(self._messages),
        )
        return built


def _attach_images(messages: list[ChatMessage], images: tuple[bytes, ...]) -> list[ChatMessage]:
    """Pone las imágenes solo en el último mensaje del usuario. No se guardan."""
    for index in range(len(messages) - 1, 0, -1):
        if messages[index].role == "user":
            current = messages[index]
            messages[index] = ChatMessage(
                role=current.role,
                content=current.content,
                images=tuple(images),
            )
            break
    return messages


def _normalize(messages: list[ChatMessage]) -> list[ChatMessage]:
    """Deja un historial que Gemma puede leer: sin vacíos, empieza en user y alterna."""
    cleaned = [
        ChatMessage(role=item.role, content=item.content.strip())
        for item in messages
        if item.content.strip() and item.role in {"user", "assistant"}
    ]
    while cleaned and cleaned[0].role == "assistant":
        cleaned.pop(0)
    merged: list[ChatMessage] = []
    for item in cleaned:
        if merged and merged[-1].role == item.role:
            previous = merged[-1]
            merged[-1] = ChatMessage(
                role=previous.role,
                content=f"{previous.content}\n\n{item.content}",
            )
        else:
            merged.append(item)
    return merged
