"""Pruebas del cliente HTTP del LLM."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from localcompanion.ai.llamacpp_client import LlamaCppClient
from localcompanion.ai.llm_client import (
    ChatMessage,
    GenerationParams,
    LLMLoading,
    LLMResponseError,
    LLMTimeout,
    LLMUnavailable,
)
from localcompanion.core.config import LLMSettings


def _settings() -> LLMSettings:
    return LLMSettings(connect_timeout_seconds=1, timeout_seconds=2)


def _params() -> GenerationParams:
    return GenerationParams(model="local-model", temperature=0.2, max_tokens=32)


def _messages() -> list[ChatMessage]:
    return [ChatMessage(role="user", content="hola")]


def _sse(*pieces: str) -> bytes:
    lines = []
    for piece in pieces:
        lines.append(
            'data: {"choices":[{"delta":{"content":"' + piece + '"},"finish_reason":null}]}\n\n'
        )
    lines.append('data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n')
    lines.append("data: [DONE]\n\n")
    return "".join(lines).encode()


async def test_stream_reads_sse() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        return httpx.Response(200, content=_sse("Hola", " mundo"))

    client = LlamaCppClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        chunks = [chunk async for chunk in client.stream(_messages(), _params())]
    finally:
        await client.aclose()
    assert chunks == ["Hola", " mundo"]
    assert client.last_finish_reason == "stop"


async def test_stream_counts_reasoning_without_yielding_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    payload = (
        b'data: {"choices":[{"delta":{"reasoning_content":"pienso en voz alta"},'
        b'"finish_reason":null}]}\n\n'
        b'data: {"choices":[{"delta":{"reasoning_content":"sigo pensando"},'
        b'"finish_reason":null}]}\n\n'
        b'data: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\n'
        b"data: [DONE]\n\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=payload)

    client = LlamaCppClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        with caplog.at_level("DEBUG"):
            chunks = [chunk async for chunk in client.stream(_messages(), _params())]
    finally:
        await client.aclose()
    assert chunks == []
    assert client.last_finish_reason == "length"
    assert "razonamiento=2" in caplog.text
    assert "pienso en voz alta" not in caplog.text
    assert "sigo pensando" not in caplog.text


async def test_stream_accepts_split_sse_lines() -> None:
    payload = _sse("abc")

    class SplitStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield payload[:12]
            yield payload[12:]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=SplitStream())

    client = LlamaCppClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        chunks = [chunk async for chunk in client.stream(_messages(), _params())]
    finally:
        await client.aclose()
    assert chunks == ["abc"]


async def test_http_500_is_response_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=b"nope")

    client = LlamaCppClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(LLMResponseError):
            async for _chunk in client.stream(_messages(), _params()):
                pass
    finally:
        await client.aclose()


def test_payload_sends_image_without_logging_base64(caplog: pytest.LogCaptureFixture) -> None:
    from localcompanion.ai.llamacpp_client import _join_prompt, _message_payload

    image = b"\xff\xd8" + b"x" * 2048
    message = ChatMessage(role="user", content="qué ves", images=(image,))
    payload = _message_payload(message)
    content = payload["content"]
    assert isinstance(content, list)
    assert content[0] == {"type": "text", "text": "qué ves"}
    url = content[1]["image_url"]["url"]
    assert url.startswith("data:image/jpeg;base64,")
    logged = _join_prompt([message])
    assert "[imagen 2 KB]" in logged
    assert "base64" not in logged
    assert url.split(",", 1)[1] not in logged


async def test_http_400_logs_error_excerpt(caplog: pytest.LogCaptureFixture) -> None:
    body = '{"error":{"message":"roles must alternate user and assistant"}}'

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, content=body.encode())

    client = LlamaCppClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        with caplog.at_level("WARNING"), pytest.raises(LLMResponseError):
            async for _chunk in client.stream(_messages(), _params()):
                pass
    finally:
        await client.aclose()
    assert "roles must alternate" in caplog.text
    assert "HTTP 400" in caplog.text


async def test_http_503_is_loading() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, content=b'{"error":"Loading model"}')

    client = LlamaCppClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(LLMLoading):
            async for _chunk in client.stream(_messages(), _params()):
                pass
    finally:
        await client.aclose()


async def test_http_400_keeps_status_and_detail() -> None:
    body = '{"error":{"message":"image input is not supported"}}'

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, content=body.encode())

    client = LlamaCppClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(LLMResponseError) as caught:
            async for _chunk in client.stream(_messages(), _params()):
                pass
    finally:
        await client.aclose()
    assert caught.value.status_code == 400
    assert "image input" in caught.value.detail


async def test_health_503_reports_loading() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, content=b"Loading model")

    client = LlamaCppClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        health = await client.health_check()
    finally:
        await client.aclose()
    assert health.available is False
    assert health.detail == "cargando"


async def test_connection_error_is_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("rechazada", request=request)

    client = LlamaCppClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        health = await client.health_check()
        assert health.available is False
        with pytest.raises(LLMUnavailable):
            async for _chunk in client.stream(_messages(), _params()):
                pass
    finally:
        await client.aclose()


async def test_timeout_is_typed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("lento", request=request)

    client = LlamaCppClient(_settings(), transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(LLMTimeout):
            async for _chunk in client.stream(_messages(), _params()):
                pass
    finally:
        await client.aclose()


async def test_stream_can_be_cancelled() -> None:
    started = asyncio.Event()

    class HangingStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            started.set()
            await asyncio.sleep(30)
            yield b"data: [DONE]\n\n"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=HangingStream())

    client = LlamaCppClient(_settings(), transport=httpx.MockTransport(handler))

    async def consume() -> None:
        async for _chunk in client.stream(_messages(), _params()):
            pass

    task = asyncio.create_task(consume())
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await client.aclose()
