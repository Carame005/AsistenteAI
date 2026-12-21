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
    assert profile.engine == "piper"
    assert library.get("local") is not None
    assert (tmp_path / "voices" / "local" / "model.onnx.json").is_file()


def _tiny_files(tmp_path: Path) -> tuple[Path, Path]:
    model = tmp_path / "tiny-voca-es.onnx"
    config = tmp_path / "tiny-voca-es.json"
    model.write_bytes(b"onnx-tiny")
    config.write_text(
        json.dumps(
            {
                "sample_rate": 24000,
                "voices": ["F2", "M2"],
                "symbols": ["<pad>", "a"],
                "max_tokens": 512,
            }
        ),
        encoding="utf-8",
    )
    return model, config


def test_import_tiny_voca_voices(tmp_path: Path) -> None:
    model, config = _tiny_files(tmp_path)
    library = VoiceLibrary(tmp_path / "voices")
    installer = VoiceInstaller(library, max_download_mb=1)
    female = installer.import_local(model, config, internal_voice="F2")
    male = installer.import_local(model, config, internal_voice="M2")
    assert female.id == "tiny-voca-es-f2"
    assert female.engine == "tiny_voca"
    assert female.voice_id == "F2"
    assert female.config_path == "model.json"
    assert female.license == "Apache-2.0"
    assert male.id == "tiny-voca-es-m2"
    assert male.voice_id == "M2"
    assert library.get("tiny-voca-es-f2") is not None
    assert (tmp_path / "voices" / "tiny-voca-es-m2" / "model.json").is_file()


def test_import_tiny_voca_rejects_unknown_speaker(tmp_path: Path) -> None:
    model, config = _tiny_files(tmp_path)
    installer = VoiceInstaller(VoiceLibrary(tmp_path / "voices"), max_download_mb=1)
    with pytest.raises(VoiceInstallError, match="voz interna"):
        installer.import_local(model, config, internal_voice="X9")


def test_unknown_json_is_rejected(tmp_path: Path) -> None:
    model = tmp_path / "local.onnx"
    config = tmp_path / "local.json"
    model.write_bytes(b"onnx")
    config.write_text('{"hola": true}', encoding="utf-8")
    installer = VoiceInstaller(VoiceLibrary(tmp_path / "voices"), max_download_mb=1)
    with pytest.raises(VoiceInstallError, match="Piper ni de tiny-voca"):
        installer.import_local(model, config)
