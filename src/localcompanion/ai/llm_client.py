"""Interfaz del cliente LLM y errores tipados."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class ChatMessage:
    role: str
    content: str
    images: tuple[bytes, ...] = ()


@dataclass(frozen=True)
class GenerationParams:
    model: str
    temperature: float
    max_tokens: int


@dataclass(frozen=True)
class LLMHealth:
    available: bool
    detail: str


@dataclass(frozen=True)
class LLMResult:
    text: str
    finish_reason: str | None


class LLMError(Exception):
    """Error base del cliente LLM."""


class LLMUnavailable(LLMError):
    """El servidor no responde o rechaza la conexión."""


class LLMLoading(LLMUnavailable):
    """El servidor responde, pero el modelo todavía se está cargando."""


class LLMTimeout(LLMError):
    """La petición superó el tiempo de espera."""


class LLMResponseError(LLMError):
    """La respuesta HTTP o el cuerpo no son utilizables."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        detail: str = "",
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail


class LLMClient(ABC):
    """Cliente sustituible. La aplicación no depende de un servidor concreto."""

    @abstractmethod
    async def health_check(self) -> LLMHealth:
        raise NotImplementedError

    @abstractmethod
    async def generate(
        self, messages: Sequence[ChatMessage], params: GenerationParams
    ) -> LLMResult:
        raise NotImplementedError

    @abstractmethod
    def stream(
        self, messages: Sequence[ChatMessage], params: GenerationParams
    ) -> AsyncIterator[str]:
        raise NotImplementedError

    async def aclose(self) -> None:
        return None
