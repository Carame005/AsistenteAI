"""Pruebas del motor tiny-voca con dobles. No usan eSpeak ni el modelo."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import yaml

from localcompanion.voice.engines.base_engine import TTSUnavailableError
from localcompanion.voice.engines.tiny_voca_engine import FRONTEND_FINGERPRINT, TinyVocaEngine
from localcompanion.voice.voice_library import VoiceLibrary

CONFIG = {
    "sample_rate": 24000,
    "voices": ["F2", "M2"],
    "symbols": ["<pad>", "a"],
    "max_tokens": 512,
    "frontend_fingerprint": FRONTEND_FINGERPRINT,
}


class NothingToPronounce(ValueError):
    pass


class FakeFrontend:
    LANGUAGE = "es"
    NothingToPronounce = NothingToPronounce

    def __init__(
        self,
        *,
        version: str = "eSpeak NG text-to-speech: 1.52.0",
        fingerprint: str = FRONTEND_FINGERPRINT,
        missing: bool = False,
    ) -> None:
        self.version = version
        self.fingerprint = fingerprint
        self.missing = missing

    def espeak_executable(self) -> str:
        if self.missing:
            raise RuntimeError("missing")
        return "espeak-ng"

    def espeak_version(self) -> str:
        if self.missing:
            raise RuntimeError("missing")
        return self.version

    def frontend_fingerprint(self) -> str:
        return self.fingerprint

    def sentences(self, text: str) -> list[str]:
        return [text]

    def finished(self, text: str) -> str:
        return text if text.endswith(".") else text + "."

    def shorter(self, text: str) -> list[str]:
        return []

    def phonemize(self, text: str) -> SimpleNamespace:
        if "..." == text.strip("."):
            raise NothingToPronounce("nada")
        return SimpleNamespace(ids=(1, 2, 3), stress=(0, 1, 0), symbols=(), unknown=())


class FakeSession:
    def __init__(self, peak: float = 0.5) -> None:
        self.peak = peak
        self.feeds: list[dict] = []

    def run(self, _outputs, feeds):
        self.feeds.append(feeds)
        audio = np.array([[self.peak, -self.peak / 2]], dtype=np.float32)
        return audio, np.zeros((1, 3), dtype=np.int64)


def _install(root: Path, speaker: str = "M2") -> VoiceLibrary:
    voice_id = f"tiny-voca-es-{speaker.lower()}"
    folder = root / voice_id
    folder.mkdir(parents=True)
    (folder / "model.onnx").write_bytes(b"onnx")
    (folder / "model.json").write_text(json.dumps(CONFIG), encoding="utf-8")
    profile = {
        "id": voice_id,
        "name": voice_id,
        "engine": "tiny_voca",
        "language": "es_ES",
        "model_id": "tiny-voca-es",
        "voice_id": speaker,
        "model_path": "model.onnx",
        "config_path": "model.json",
        "preview_path": None,
        "source_url": None,
        "license": "Apache-2.0",
        "attribution": "demo",
        "size_bytes": 4,
    }
    (folder / "profile.yaml").write_text(yaml.safe_dump(profile), encoding="utf-8")
    library = VoiceLibrary(root)
    library.scan()
    return library


def _engine(tmp_path: Path, session: FakeSession, frontend: FakeFrontend | None = None):
    library = _install(tmp_path)
    created: list[Path] = []

    def factory(path: Path) -> FakeSession:
        created.append(path)
        return session

    engine = TinyVocaEngine(
        library,
        session_factory=factory,
        frontend=frontend or FakeFrontend(),  # type: ignore[arg-type]
    )
    return engine, created


async def test_synthesize_feeds_and_normalizes(tmp_path: Path) -> None:
    session = FakeSession(peak=1.5)
    engine, _created = _engine(tmp_path, session)
    samples, rate = await engine.synthesize("Hola", "tiny-voca-es-m2", speech_rate=3.0)
    assert rate == 24000
    assert samples.dtype == np.int16
    assert int(np.max(np.abs(samples))) <= int(0.99 * 32767) + 1
    feeds = session.feeds[0]
    assert feeds["tokens"].dtype == np.int64
    assert feeds["tokens"].shape == (1, 3)
    assert feeds["stress"].shape == (1, 3)
    assert feeds["voice"].tolist() == [1]
    assert feeds["speed"].dtype == np.float32
    assert feeds["speed"].tolist() == [2.0]
    assert feeds["pitch_shift"].tolist() == [0.0]
    assert feeds["pitch_range"].tolist() == [1.0]


async def test_speed_is_clamped_low(tmp_path: Path) -> None:
    session = FakeSession()
    engine, _created = _engine(tmp_path, session)
    await engine.synthesize("Hola", "tiny-voca-es-m2", speech_rate=0.1)
    assert session.feeds[0]["speed"].tolist() == [0.5]


async def test_missing_espeak(tmp_path: Path) -> None:
    engine, _created = _engine(tmp_path, FakeSession(), FakeFrontend(missing=True))
    with pytest.raises(TTSUnavailableError, match="eSpeak NG 1.52.0"):
        await engine.load_voice("tiny-voca-es-m2")


async def test_wrong_espeak_version(tmp_path: Path) -> None:
    engine, _created = _engine(
        tmp_path,
        FakeSession(),
        FakeFrontend(version="eSpeak NG text-to-speech: 1.51.0"),
    )
    with pytest.raises(TTSUnavailableError, match="1.52.0"):
        await engine.load_voice("tiny-voca-es-m2")


async def test_fingerprint_mismatch(tmp_path: Path) -> None:
    engine, _created = _engine(tmp_path, FakeSession(), FakeFrontend(fingerprint="0" * 64))
    with pytest.raises(TTSUnavailableError, match="no coincide"):
        await engine.load_voice("tiny-voca-es-m2")


def test_vendored_frontend_fingerprint() -> None:
    from localcompanion.voice.engines.tiny_voca_frontend import text

    assert text.LANGUAGE == "es"
    assert text.frontend_fingerprint() == FRONTEND_FINGERPRINT


def test_espeak_calls_use_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    from localcompanion.voice.engines.tiny_voca_frontend import text

    seen: list[dict[str, object]] = []

    def fake_run(command: list[str], **kwargs: object) -> SimpleNamespace:
        seen.append(kwargs)
        if "--version" in command:
            return SimpleNamespace(stdout="eSpeak NG text-to-speech: 1.52.0\n")
        return SimpleNamespace(stdout="ˈola\n")

    monkeypatch.setattr(text, "espeak_executable", lambda: "espeak-ng")
    monkeypatch.setattr(text.subprocess, "run", fake_run)
    assert "1.52.0" in text.espeak_version()
    text.espeak_words("Mañana\n")
    assert seen
    assert all(item.get("encoding") == "utf-8" for item in seen)
    assert all(item.get("text") is not True for item in seen)
