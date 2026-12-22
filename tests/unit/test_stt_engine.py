"""Pruebas del motor STT con un modelo falso."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from localcompanion.voice.stt.stt_engine import FasterWhisperEngine, is_hallucination


class FakeSegment:
    def __init__(
        self,
        text: str,
        *,
        no_speech_prob: float = 0.1,
        avg_logprob: float = -0.2,
    ) -> None:
        self.text = text
        self.no_speech_prob = no_speech_prob
        self.avg_logprob = avg_logprob


class FakeInfo:
    def __init__(self, duration: float = 2.0) -> None:
        self.duration = duration
        self.language = "es"


class FakeModel:
    def __init__(self, segments: list[FakeSegment], *, duration: float = 2.0) -> None:
        self.segments = segments
        self.duration = duration
        self.kwargs: dict[str, object] = {}

    def transcribe(self, audio, **kwargs):  # noqa: ANN001
        self.kwargs = kwargs
        return iter(self.segments), FakeInfo(self.duration)


def _engine() -> FasterWhisperEngine:
    return FasterWhisperEngine(
        model="large-v3-turbo",
        device="cpu",
        compute_type="int8",
        language="es",
        models_dir=Path("models/stt"),
        initial_prompt="habla de juegos",
    )


def test_transcribe_passes_anti_hallucination_options() -> None:
    model = FakeModel([FakeSegment(" qué tal el ítem")])
    result = _engine()._transcribe_sync(model, np.zeros(16000, dtype=np.float32))
    assert result.text == "qué tal el ítem"
    assert model.kwargs["language"] == "es"
    assert model.kwargs["beam_size"] == 5
    assert model.kwargs["temperature"] == 0.0
    assert model.kwargs["condition_on_previous_text"] is False
    assert model.kwargs["no_speech_threshold"] == 0.6
    assert model.kwargs["log_prob_threshold"] == -1.0
    assert model.kwargs["initial_prompt"] == "habla de juegos"


def test_low_confidence_segments_are_dropped() -> None:
    model = FakeModel(
        [
            FakeSegment(" ruido", no_speech_prob=0.9),
            FakeSegment(" malo", avg_logprob=-1.5),
            FakeSegment(" mierda"),
        ]
    )
    result = _engine()._transcribe_sync(model, np.zeros(16000, dtype=np.float32))
    assert result.text == "mierda"


def test_hallucination_phrases_are_discarded() -> None:
    assert is_hallucination("¡Suscríbete!", 0.8)
    assert is_hallucination("¡Gracias a todos!", 1.1)
    assert is_hallucination("Subtítulos realizados por la comunidad de Amara.org", 2.0)
    assert is_hallucination("¡Ahem!", 0.9)
    assert is_hallucination("¡Buenas!", 1.2)
    assert not is_hallucination("¡Buenas!", 2.0)
    assert not is_hallucination("vaya puta mierda de ítem", 1.4)
    model = FakeModel([FakeSegment("¡Suscríbete!")], duration=0.8)
    result = _engine()._transcribe_sync(model, np.zeros(8000, dtype=np.float32))
    assert result.text == ""


def test_cuda_falls_back_to_cpu_when_vram_is_tight(monkeypatch) -> None:  # noqa: ANN001
    engine = FasterWhisperEngine(
        model="large-v3-turbo",
        device="cuda",
        compute_type="int8",
        language="es",
        models_dir=__import__("pathlib").Path("models/stt"),
        vram_budget_mb=10500,
    )
    monkeypatch.setattr(
        "localcompanion.voice.stt.stt_engine.read_vram_mb",
        lambda: (9800, 12288),
    )
    monkeypatch.setattr("localcompanion.voice.stt.stt_engine.register_cuda_dlls", lambda: None)
    assert engine._resolve_device() == ("cpu", "int8")
    assert engine.notice is not None


def test_cuda_load_failure_falls_back_to_cpu(monkeypatch) -> None:  # noqa: ANN001
    engine = FasterWhisperEngine(
        model="large-v3-turbo",
        device="cuda",
        compute_type="float16",
        language="es",
        models_dir=__import__("pathlib").Path("models/stt"),
    )
    monkeypatch.setattr(engine, "_resolve_device", lambda: ("cuda", "float16"))
    calls: list[str] = []

    class Boom:
        def __init__(self, *_args, **kwargs):  # noqa: ANN003
            calls.append(str(kwargs.get("device")))
            if kwargs.get("device") == "cuda":
                raise RuntimeError("cublas missing")

    import sys
    import types

    fake = types.ModuleType("faster_whisper")
    fake.WhisperModel = Boom  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    model = engine._load_sync()
    assert isinstance(model, Boom)
    assert calls == ["cuda", "cpu"]
    assert engine._device == "cpu"
