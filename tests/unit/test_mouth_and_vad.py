"""Pruebas de la boca y del inicio de voz."""

from __future__ import annotations

import numpy as np

from localcompanion.voice.stt.vad_engine import VADEngine
from localcompanion.voice.voice_manager import MouthGate


def test_mouth_hysteresis() -> None:
    gate = MouthGate(0.02, 80)
    assert gate.update(0.05, 1.0) is True
    assert gate.open is True
    assert gate.update(0.0, 1.01) is None
    assert gate.update(0.0, 1.05) is None
    assert gate.open is True
    assert gate.update(0.0, 1.10) is False
    assert gate.open is False
    assert gate.update(0.0, 1.20) is None


def test_speech_started_requires_sustained_voice(monkeypatch) -> None:  # noqa: ANN001
    vad = VADEngine()

    def short(_audio, _sample_rate):  # noqa: ANN001
        return [{"start": 0, "end": 1600}]

    def long(_audio, _sample_rate):  # noqa: ANN001
        return [{"start": 0, "end": 6400}]

    monkeypatch.setattr(vad, "_timestamps", short)
    assert vad.speech_started(np.zeros(16000, dtype=np.float32), min_speech_ms=300) is False
    monkeypatch.setattr(vad, "_timestamps", long)
    assert vad.speech_started(np.zeros(16000, dtype=np.float32), min_speech_ms=300) is True
