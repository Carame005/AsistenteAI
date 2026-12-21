"""Pruebas del enrutador de motores TTS."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import yaml

from localcompanion.voice.engines.base_engine import TTSBackend, TTSUnavailableError
from localcompanion.voice.engines.engine_router import EngineRouter
from localcompanion.voice.models.voice_profile import VoiceProfile
from localcompanion.voice.voice_library import VoiceLibrary


class FakeEngine(TTSBackend):
    def __init__(self, name: str) -> None:
        self.name = name
        self.loaded: list[str] = []
        self.unloaded = 0
        self.spoken: list[str] = []

    async def list_voices(self) -> list[VoiceProfile]:
        return []

    async def load_voice(self, voice_id: str) -> None:
        self.loaded.append(voice_id)

    async def synthesize(self, text: str, voice_id: str, *, speech_rate: float = 1.0):
        self.spoken.append(voice_id)
        rate = 22050 if self.name == "piper" else 24000
        return np.zeros(4, dtype=np.int16), rate

    async def unload(self) -> None:
        self.unloaded += 1

    async def health_check(self) -> bool:
        return True


def _profile(folder: Path, voice_id: str, engine: str, speaker: str | None) -> None:
    target = folder / voice_id
    target.mkdir(parents=True)
    (target / "model.onnx").write_bytes(b"onnx")
    config_name = "model.onnx.json" if engine == "piper" else "model.json"
    (target / config_name).write_text("{}", encoding="utf-8")
    profile = {
        "id": voice_id,
        "name": voice_id,
        "engine": engine,
        "language": "es_ES",
        "model_id": voice_id,
        "voice_id": speaker,
        "model_path": "model.onnx",
        "config_path": config_name,
        "preview_path": None,
        "source_url": None,
        "license": "desconocida",
        "attribution": "desconocida",
        "size_bytes": 4,
    }
    (target / "profile.yaml").write_text(yaml.safe_dump(profile), encoding="utf-8")


def _library(tmp_path: Path) -> VoiceLibrary:
    _profile(tmp_path, "piper-demo", "piper", None)
    _profile(tmp_path, "tiny-demo", "tiny_voca", "F2")
    _profile(tmp_path, "otra", "desconocido", None)
    library = VoiceLibrary(tmp_path)
    library.scan()
    return library


async def test_routes_by_profile_and_unloads_previous(tmp_path: Path) -> None:
    piper = FakeEngine("piper")
    tiny = FakeEngine("tiny_voca")
    router = EngineRouter(_library(tmp_path), {"piper": piper, "tiny_voca": tiny})
    _samples, rate = await router.synthesize("Hola", "piper-demo")
    assert rate == 22050
    assert piper.spoken == ["piper-demo"]
    _samples, rate = await router.synthesize("Hola", "tiny-demo")
    assert rate == 24000
    assert tiny.spoken == ["tiny-demo"]
    assert piper.unloaded == 1
    await router.unload()
    assert piper.unloaded == 2
    assert tiny.unloaded == 1


async def test_unknown_engine(tmp_path: Path) -> None:
    router = EngineRouter(
        _library(tmp_path),
        {"piper": FakeEngine("piper"), "tiny_voca": FakeEngine("tiny_voca")},
    )
    with pytest.raises(TTSUnavailableError, match="desconocido"):
        await router.synthesize("Hola", "otra")
