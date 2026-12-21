"""Dobles de prueba."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence

from localcompanion.ai.llm_client import (
    ChatMessage,
    GenerationParams,
    LLMClient,
    LLMHealth,
    LLMResult,
    LLMUnavailable,
)


class FakeLLMClient(LLMClient):
    def __init__(
        self,
        chunks: list[str] | None = None,
        *,
        error: Exception | None = None,
        hang: bool = False,
        available: bool = True,
    ) -> None:
        self.chunks = chunks or ["Hola"]
        self.error = error
        self.hang = hang
        self.available = available
        self.calls = 0
        self.last_finish_reason = "stop"
        self.started = asyncio.Event()
        self.last_messages: list[ChatMessage] = []
        self.seen_images: list[tuple[bytes, ...]] = []
        self.fail_with_image = False

    async def health_check(self) -> LLMHealth:
        if self.available:
            return LLMHealth(True, "ok")
        return LLMHealth(False, "desconectado")

    async def generate(
        self, messages: Sequence[ChatMessage], params: GenerationParams
    ) -> LLMResult:
        return LLMResult(text="".join(self.chunks), finish_reason="stop")

    async def stream(
        self, messages: Sequence[ChatMessage], params: GenerationParams
    ) -> AsyncIterator[str]:
        self.calls += 1
        self.last_messages = list(messages)
        images = tuple(image for item in messages for image in item.images)
        self.seen_images.append(images)
        self.started.set()
        if self.fail_with_image and images:
            from localcompanion.ai.llm_client import LLMResponseError

            raise LLMResponseError("El servidor LLM respondió HTTP 400")
        if self.error is not None:
            raise self.error
        if self.hang:
            await asyncio.sleep(30)
        for chunk in self.chunks:
            yield chunk

    async def aclose(self) -> None:
        return None


def unavailable() -> LLMUnavailable:
    return LLMUnavailable("desconectado")
