"""Pruebas del perfil de voz."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from localcompanion.voice.models import VoiceProfile


def _piper() -> dict:
    return {
        "id": "es_ES-demo-medium",
        "name": "demo",
        "engine": "piper",
        "language": "es_ES",
        "model_id": "es_ES-demo-medium",
        "voice_id": None,
        "model_path": "model.onnx",
        "config_path": "model.onnx.json",
        "preview_path": None,
        "source_url": None,
        "license": "desconocida",
        "attribution": "desconocida",
        "size_bytes": 12,
    }


def _tiny() -> dict:
    data = _piper()
    data.update(
        {
            "id": "tiny-voca-es-f2",
            "name": "tiny-voca-es F2",
            "engine": "tiny_voca",
            "model_id": "tiny-voca-es",
            "voice_id": "F2",
            "config_path": "model.json",
            "license": "Apache-2.0",
        }
    )
    return data


def test_piper_profile_roundtrip() -> None:
    profile = VoiceProfile.model_validate(_piper())
    assert VoiceProfile.model_validate(profile.model_dump()) == profile
    assert profile.engine == "piper"
    assert profile.voice_id is None


def test_tiny_voca_profile_roundtrip() -> None:
    profile = VoiceProfile.model_validate(_tiny())
    dumped = profile.model_dump()
    assert dumped["engine"] == "tiny_voca"
    assert dumped["voice_id"] == "F2"
    assert dumped["config_path"] == "model.json"
    assert VoiceProfile.model_validate(dumped) == profile


def test_extra_field_is_rejected() -> None:
    data = _piper()
    data["unexpected"] = True
    with pytest.raises(ValidationError):
        VoiceProfile.model_validate(data)
