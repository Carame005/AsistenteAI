"""Pruebas del instalador de voces."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from localcompanion.voice.voice_installer import VoiceInstaller, VoiceInstallError
from localcompanion.voice.voice_library import VoiceLibrary

CARD = """# Model card
* Language: es_ES
## Dataset
* URL: https://example.invalid/dataset
* License: CC0
"""


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _index(size: int = 10) -> dict:
    return {
        "es_ES-demo-medium": {
            "key": "es_ES-demo-medium",
            "name": "demo",
            "language": {"code": "es_ES"},
            "files": {
                "es/demo/es_ES-demo-medium.onnx": {"size_bytes": size},
                "es/demo/es_ES-demo-medium.onnx.json": {"size_bytes": 20},
                "es/demo/MODEL_CARD": {"size_bytes": 40},
            },
        }
    }


def _handler(*, size: int = 10, config: str | None = None):
    payload = config if config is not None else '{"audio": {"sample_rate": 22050}}'

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("voices.json"):
            return httpx.Response(200, json=_index(size))
        if url.endswith("MODEL_CARD"):
            return httpx.Response(200, text=CARD)
        if url.endswith(".onnx.json"):
            return httpx.Response(200, text=payload)
        if url.endswith(".onnx"):
            return httpx.Response(200, content=b"onnx-bytes")
        return httpx.Response(404)

    return handler


async def test_license_not_accepted(tmp_path: Path) -> None:
    library = VoiceLibrary(tmp_path)
    installer = VoiceInstaller(library, max_download_mb=1, client=_client(_handler()))
    with pytest.raises(VoiceInstallError, match="licencia"):
        await installer.download("es_ES-demo-medium", license_accepted=False)
    await installer.aclose()


async def test_size_limit(tmp_path: Path) -> None:
    library = VoiceLibrary(tmp_path)
    installer = VoiceInstaller(
        library,
        max_download_mb=1,
        client=_client(_handler(size=2_000_000)),
    )
    with pytest.raises(VoiceInstallError, match="límite"):
        await installer.download("es_ES-demo-medium", license_accepted=True)
    await installer.aclose()


async def test_does_not_overwrite(tmp_path: Path) -> None:
    library = VoiceLibrary(tmp_path)
    installer = VoiceInstaller(library, max_download_mb=1, client=_client(_handler()))
    await installer.download("es_ES-demo-medium", license_accepted=True)
    with pytest.raises(VoiceInstallError, match="ya está instalada"):
        await installer.download("es_ES-demo-medium", license_accepted=True)
    await installer.aclose()


async def test_invalid_json(tmp_path: Path) -> None:
    library = VoiceLibrary(tmp_path)
    installer = VoiceInstaller(
        library,
        max_download_mb=1,
        client=_client(_handler(config="no-json")),
    )
    with pytest.raises(VoiceInstallError, match="JSON"):
        await installer.download("es_ES-demo-medium", license_accepted=True)
    await installer.aclose()


def test_local_import(tmp_path: Path) -> None:
    model = tmp_path / "local.onnx"
    config = tmp_path / "local.onnx.json"
    model.write_bytes(b"onnx")
    config.write_text(json.dumps({"audio": {"sample_rate": 16000}}), encoding="utf-8")
    library = VoiceLibrary(tmp_path / "voices")
    installer = VoiceInstaller(library, max_download_mb=1)
    profile = installer.import_local(model, config)
    assert profile.license == "desconocida"
    assert library.get("local") is not None
