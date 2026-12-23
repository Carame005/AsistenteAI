"""Elige el cliente LLM a partir de la configuración."""

from __future__ import annotations

import logging

from localcompanion.ai.llamacpp_client import LlamaCppClient
from localcompanion.ai.llm_client import LLMClient
from localcompanion.core.config import LLMSettings

logger = logging.getLogger(__name__)


def create_llm_client(settings: LLMSettings) -> LLMClient:
    """Hoy solo hay un cliente HTTP compatible con OpenAI.

    `llamacpp` es el valor conocido. Cualquier otro provider avisa y usa el
    mismo cliente, porque `LlamaCppClient` ya habla `/v1/chat/completions`.
    """
    provider = settings.provider.strip().lower() or "llamacpp"
    if provider != "llamacpp":
        logger.warning(
            "Proveedor LLM desconocido provider=%s; se usa el cliente compatible con OpenAI",
            provider,
        )
    return LlamaCppClient(settings)
