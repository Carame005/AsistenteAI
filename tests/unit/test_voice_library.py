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
