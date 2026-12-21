"""Pruebas de la biblioteca de voces."""

from __future__ import annotations

from pathlib import Path

import yaml

from localcompanion.voice.voice_library import VoiceLibrary


def _install(root: Path, voice_id: str, *, model: str = "model.onnx") -> None:
    folder = root / voice_id
    folder.mkdir(parents=True)
    (folder / "model.onnx").write_bytes(b"onnx")
    (folder / "model.onnx.json").write_text('{"audio": {"sample_rate": 22050}}', encoding="utf-8")
    profile = {
        "id": voice_id,
        "name": voice_id,
        "engine": "piper",
        "language": "es_ES",
        "model_id": voice_id,
        "voice_id": None,
        "model_path": model,
        "config_path": "model.onnx.json",
        "preview_path": None,
        "source_url": None,
        "license": "desconocida",
        "attribution": "desconocida",
        "size_bytes": 4,
    }
    (folder / "profile.yaml").write_text(yaml.safe_dump(profile), encoding="utf-8")


def test_valid_profile_is_listed(tmp_path: Path) -> None:
    _install(tmp_path, "voz_ok")
    library = VoiceLibrary(tmp_path)
    voices = library.scan()
    assert [voice.id for voice in voices] == ["voz_ok"]


def test_duplicate_id_is_ignored(tmp_path: Path, caplog) -> None:
    _install(tmp_path, "voz_ok")
    other = tmp_path / "otra"
    other.mkdir()
    (other / "model.onnx").write_bytes(b"onnx")
    (other / "model.onnx.json").write_text('{"audio": {}}', encoding="utf-8")
    profile = yaml.safe_load((tmp_path / "voz_ok" / "profile.yaml").read_text(encoding="utf-8"))
    (other / "profile.yaml").write_text(yaml.safe_dump(profile), encoding="utf-8")
    library = VoiceLibrary(tmp_path)
    with caplog.at_level("WARNING"):
        voices = library.scan()
    assert len(voices) == 1
    assert voices[0].id == "voz_ok"
    assert "duplicado" in caplog.text


def test_path_outside_voice_folder_is_rejected(tmp_path: Path, caplog) -> None:
    _install(tmp_path, "voz_ok", model="../fuera.onnx")
    (tmp_path / "fuera.onnx").write_bytes(b"onnx")
    library = VoiceLibrary(tmp_path)
    with caplog.at_level("WARNING"):
        voices = library.scan()
    assert voices == []
    assert "fuera" in caplog.text


def test_missing_file_is_rejected(tmp_path: Path) -> None:
    _install(tmp_path, "voz_ok")
    (tmp_path / "voz_ok" / "model.onnx").unlink()
    library = VoiceLibrary(tmp_path)
    assert library.scan() == []


def _install_tiny(root: Path, voice_id: str, speaker: str | None) -> None:
    folder = root / voice_id
    folder.mkdir(parents=True)
    (folder / "model.onnx").write_bytes(b"onnx")
    (folder / "model.json").write_text('{"symbols": ["a"], "voices": ["F2"], "sample_rate": 24000}')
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


def test_tiny_voca_profile_is_listed(tmp_path: Path) -> None:
    _install(tmp_path, "voz_ok")
    _install_tiny(tmp_path, "tiny-voca-es-f2", "F2")
    library = VoiceLibrary(tmp_path)
    voices = {voice.id: voice for voice in library.scan()}
    assert voices["voz_ok"].engine == "piper"
    assert voices["tiny-voca-es-f2"].engine == "tiny_voca"
    assert voices["tiny-voca-es-f2"].voice_id == "F2"


def test_tiny_voca_without_voice_id_is_rejected(tmp_path: Path, caplog) -> None:
    _install_tiny(tmp_path, "tiny-voca-es-f2", None)
    library = VoiceLibrary(tmp_path)
    with caplog.at_level("WARNING"):
        voices = library.scan()
    assert voices == []
    assert "voice_id" in caplog.text
