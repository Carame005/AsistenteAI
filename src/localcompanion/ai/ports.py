"""Contratos que la conversación usa sin conocer la pantalla ni el almacén."""

from __future__ import annotations

from typing import Protocol


class ObservationView(Protocol):
    """Captura ya resumida. La conversación no lee ventanas ni OCR."""

    @property
    def title(self) -> str: ...

    @property
    def executable(self) -> str: ...

    @property
    def pid(self) -> int: ...

    @property
    def ocr_text(self) -> str: ...

    @property
    def summary(self) -> str: ...

    @property
    def attention(self) -> str: ...

    def prompt_text(self) -> str:
        """Texto de observación que se añade al turno."""
        ...


class WindowView(Protocol):
    """Ventana comparable, sin detalles de la API de Windows."""

    @property
    def title(self) -> str: ...

    @property
    def executable(self) -> str: ...

    @property
    def pid(self) -> int: ...


class ActiveWindowReader(Protocol):
    """Lee la ventana con la que se compara un comentario en curso."""

    def read(self) -> WindowView: ...


class ConversationMemory(Protocol):
    """Persistencia que usa un turno. La conversación no abre la base."""

    def add_message(
        self,
        role: str,
        content: str,
        *,
        user_id: str = "user_carlos",
        platform: str = "desktop",
    ) -> None: ...

    def relevant(
        self,
        query: str,
        limit: int = 3,
        *,
        user_id: str = "user_carlos",
    ) -> list[str]: ...

    def consider_turn(self, user_text: str, *, user_id: str = "user_carlos") -> object: ...
