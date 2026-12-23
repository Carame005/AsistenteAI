"""El cliente LLM se elige por provider sin añadir un backend nuevo."""

from __future__ import annotations

from localcompanion.ai.llamacpp_client import LlamaCppClient
from localcompanion.ai.llm_factory import create_llm_client
from localcompanion.core.config import LLMSettings


async def test_llamacpp_provider_uses_openai_compatible_client() -> None:
    client = create_llm_client(LLMSettings(provider="llamacpp"))
    try:
        assert isinstance(client, LlamaCppClient)
    finally:
        await client.aclose()


async def test_unknown_provider_falls_back_to_the_same_client(caplog) -> None:
    with caplog.at_level("WARNING"):
        client = create_llm_client(LLMSettings(provider="otro"))
    try:
        assert isinstance(client, LlamaCppClient)
        assert "Proveedor LLM desconocido" in caplog.text
    finally:
        await client.aclose()
