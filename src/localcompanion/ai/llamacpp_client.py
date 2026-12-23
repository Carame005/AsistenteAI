"""Cliente HTTP para un servidor compatible con la API de OpenAI (llama.cpp)."""

from __future__ import annotations

import base64
import json
import logging
import os
import time
from collections.abc import AsyncIterator, Sequence
from uuid import uuid4

import httpx

from localcompanion.ai.llm_client import (
    ChatMessage,
    GenerationParams,
    LLMClient,
    LLMHealth,
    LLMLoading,
    LLMResponseError,
    LLMResult,
    LLMTimeout,
    LLMUnavailable,
)
from localcompanion.core.config import LLMSettings
from localcompanion.core.logging_setup import private

logger = logging.getLogger(__name__)


class LlamaCppClient(LLMClient):
    """Habla con `/health` y `/v1/chat/completions`."""

    def __init__(
        self,
        settings: LLMSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        api_key = os.environ.get(settings.api_key_env, "")
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        timeout = httpx.Timeout(
            settings.timeout_seconds,
            connect=settings.connect_timeout_seconds,
        )
        self._client = httpx.AsyncClient(
            base_url=settings.base_url.rstrip("/"),
            headers=headers,
            timeout=timeout,
            transport=transport,
        )
        self.last_finish_reason: str | None = None
        logger.debug(
            "LlamaCppClient listo base_url=%s model=%s api_key_configurada=%s",
            settings.base_url,
            settings.model,
            bool(api_key),
        )

    async def health_check(self) -> LLMHealth:
        try:
            response = await self._client.get("/health")
        except httpx.TimeoutException:
            logger.debug("Health check: timeout")
            return LLMHealth(False, "timeout")
        except httpx.HTTPError as exc:
            logger.debug("Health check: no disponible (%s)", exc)
            return LLMHealth(False, "desconectado")
        if response.status_code == 503:
            logger.debug("Health check: el modelo se está cargando")
            return LLMHealth(False, "cargando")
        if response.status_code >= 400:
            logger.debug("Health check: HTTP %s", response.status_code)
            return LLMHealth(False, f"HTTP {response.status_code}")
        logger.debug("Health check: disponible")
        return LLMHealth(True, "ok")

    async def generate(
        self, messages: Sequence[ChatMessage], params: GenerationParams
    ) -> LLMResult:
        payload = self._payload(messages, params, stream=False)
        request_id = uuid4().hex
        started = time.perf_counter()
        logger.debug(
            "LLM generate request_id=%s mensajes=%s",
            request_id,
            len(messages),
        )
        try:
            response = await self._client.post("/v1/chat/completions", json=payload)
        except httpx.TimeoutException as exc:
            raise LLMTimeout("El servidor LLM no respondió a tiempo") from exc
        except httpx.HTTPError as exc:
            raise LLMUnavailable("No se pudo conectar con el servidor LLM") from exc
        if response.status_code >= 400:
            raise _http_error(response.status_code, response.text)
        try:
            body = response.json()
            text = body["choices"][0]["message"]["content"] or ""
            finish = body["choices"][0].get("finish_reason")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMResponseError("La respuesta del LLM no tiene el formato esperado") from exc
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.debug(
            "LLM generate request_id=%s latencia_ms=%.1f finish=%s texto=%s",
            request_id,
            elapsed_ms,
            finish,
            private(text),
        )
        logger.info("LLM generate request_id=%s latencia_ms=%.1f", request_id, elapsed_ms)
        return LLMResult(text=text, finish_reason=finish)

    async def stream(
        self, messages: Sequence[ChatMessage], params: GenerationParams
    ) -> AsyncIterator[str]:
        payload = self._payload(messages, params, stream=True)
        request_id = uuid4().hex
        started = time.perf_counter()
        first_token_ms: float | None = None
        chunks = 0
        reasoned = 0
        self.last_finish_reason = None
        logger.debug(
            "LLM stream inicio request_id=%s mensajes=%s prompt=%s",
            request_id,
            len(messages),
            private(_join_prompt(messages)),
        )
        try:
            async with self._client.stream(
                "POST", "/v1/chat/completions", json=payload
            ) as response:
                if response.status_code >= 400:
                    body = await response.aread()
                    raise _http_error(
                        response.status_code,
                        body.decode("utf-8", errors="replace"),
                    )
                async for line in response.aiter_lines():
                    piece, finish, has_reasoning = _parse_sse_line(line)
                    if finish:
                        self.last_finish_reason = finish
                    if has_reasoning:
                        reasoned += 1
                    if not piece:
                        continue
                    if first_token_ms is None:
                        first_token_ms = (time.perf_counter() - started) * 1000
                    chunks += 1
                    logger.debug(
                        "LLM stream chunk request_id=%s n=%s texto=%s",
                        request_id,
                        chunks,
                        private(piece),
                    )
                    yield piece
        except (LLMResponseError, LLMLoading):
            raise
        except httpx.TimeoutException as exc:
            raise LLMTimeout("El stream del LLM superó el tiempo de espera") from exc
        except httpx.HTTPError as exc:
            raise LLMUnavailable("Se perdió la conexión con el servidor LLM") from exc
        finally:
            elapsed_ms = (time.perf_counter() - started) * 1000
            logger.debug(
                "LLM stream fin request_id=%s latencia_ms=%.1f ttft_ms=%s chunks=%s finish=%s "
                "razonamiento=%s",
                request_id,
                elapsed_ms,
                f"{first_token_ms:.1f}" if first_token_ms is not None else "-",
                chunks,
                self.last_finish_reason,
                reasoned,
            )
            logger.info(
                "LLM stream request_id=%s latencia_ms=%.1f ttft_ms=%s chunks=%s",
                request_id,
                elapsed_ms,
                f"{first_token_ms:.1f}" if first_token_ms is not None else "-",
                chunks,
            )

    async def aclose(self) -> None:
        await self._client.aclose()
        logger.debug("LlamaCppClient cerrado")

    def _payload(
        self,
        messages: Sequence[ChatMessage],
        params: GenerationParams,
        *,
        stream: bool,
    ) -> dict[str, object]:
        return {
            "model": params.model,
            "messages": [_message_payload(item) for item in messages],
            "temperature": params.temperature,
            "max_tokens": params.max_tokens,
            "stream": stream,
        }


def _log_error_body(status: int, body: str) -> str:
    excerpt = " ".join(body.split())[:200]
    logger.warning("Cuerpo de error del LLM HTTP %s: %s", status, excerpt or "(vacío)")
    return excerpt


def _http_error(status: int, body: str) -> LLMLoading | LLMResponseError:
    excerpt = _log_error_body(status, body)
    if status == 503:
        return LLMLoading("El modelo LLM aún se está cargando")
    return LLMResponseError(
        f"El servidor LLM respondió HTTP {status}",
        status_code=status,
        detail=excerpt,
    )


def _message_payload(item: ChatMessage) -> dict[str, object]:
    if not item.images:
        return {"role": item.role, "content": item.content}
    parts: list[dict[str, object]] = [{"type": "text", "text": item.content}]
    for image in item.images:
        encoded = base64.b64encode(image).decode("ascii")
        parts.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
            }
        )
    return {"role": item.role, "content": parts}


def _join_prompt(messages: Sequence[ChatMessage]) -> str:
    lines = []
    for item in messages:
        extra = "".join(f" [imagen {max(1, len(image) // 1024)} KB]" for image in item.images)
        lines.append(f"{item.role}: {item.content}{extra}")
    return "\n".join(lines)


def _parse_sse_line(line: str) -> tuple[str, str | None, bool]:
    stripped = line.strip()
    if not stripped.startswith("data:"):
        return "", None, False
    data = stripped[5:].strip()
    if not data or data == "[DONE]":
        return "", None, False
    try:
        payload = json.loads(data)
        choice = payload["choices"][0]
        delta = choice.get("delta") or {}
        content = delta.get("content") or ""
        reasoning = delta.get("reasoning_content") or ""
        finish = choice.get("finish_reason")
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
        logger.warning("Línea SSE del LLM ignorada por formato inesperado")
        return "", None, False
    return str(content), finish if isinstance(finish, str) else None, bool(reasoning)
