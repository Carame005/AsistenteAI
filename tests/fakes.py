"""Dobles de prueba."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence

from localcompanion.ai.llm_client import (
    ChatMessage,
    GenerationParams,
    LLMClient,
    LLMHealth,
    LLMResponseError,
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
        self.last_params: GenerationParams | None = None
        self.fail_with_image = False
        self.health_results: list[LLMHealth] = []
        self.stream_errors: list[Exception] = []
        self.error_after_chunk: Exception | None = None

    async def health_check(self) -> LLMHealth:
        if self.health_results:
            health = self.health_results.pop(0)
            self.available = health.available
            return health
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
        self.last_params = params
        images = tuple(image for item in messages for image in item.images)
        self.seen_images.append(images)
        self.started.set()
        if self.stream_errors:
            raise self.stream_errors.pop(0)
        if self.fail_with_image and images:
            raise LLMResponseError(
                "El servidor LLM respondió HTTP 400",
                status_code=400,
                detail="image input is not supported by this model",
            )
        if self.error is not None:
            raise self.error
        if self.hang:
            await asyncio.sleep(30)
        for index, chunk in enumerate(self.chunks):
            yield chunk
            if index == 0 and self.error_after_chunk is not None:
                raise self.error_after_chunk

    async def aclose(self) -> None:
        return None


def unavailable() -> LLMUnavailable:
    return LLMUnavailable("desconectado")
