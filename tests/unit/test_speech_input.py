"""Pruebas de la entrada de voz con dobles."""

from __future__ import annotations

import asyncio

import numpy as np

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import BaseEvent, EventType, UserMessage, UserSpeechTranscribed
from localcompanion.core.state_manager import AppState, StateManager
from localcompanion.perception.audio_listener import AudioListener
from localcompanion.voice.speech_input import SpeechInputManager
from localcompanion.voice.stt.stt_engine import STTEngine, Transcription


class FakeStream:
    def __init__(self, **kwargs) -> None:  # noqa: ANN003
        self.kwargs = kwargs
        self.started = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.started = False

    def close(self) -> None:
        return None


class FakeSTT(STTEngine):
    def __init__(self, text: str = "hola", *, fail: bool = False) -> None:
        self.text = text
        self.fail = fail
        self.calls = 0

    async def load(self) -> None:
        return None

    async def transcribe(self, samples: np.ndarray) -> Transcription:
        self.calls += 1
        if self.fail:
            raise RuntimeError("stt caído")
        return Transcription(text=self.text, language="es", duration=1.0)

    async def unload(self) -> None:
        return None


class FakeVAD:
    def __init__(self, speech: bool = True, *, complete: bool = False) -> None:
        self.speech = speech
        self.complete = complete
        self.silence_ms = None

    def trim(self, samples: np.ndarray, sample_rate: int = 16000) -> np.ndarray | None:
        if not self.speech or len(samples) == 0:
            return None
        return samples

    def utterance_complete(self, samples: np.ndarray, sample_rate: int = 16000, **kwargs):
        self.silence_ms = kwargs.get("silence_ms")
        if self.complete and len(samples) > 0:
            return samples
        return None

    def speech_started(self, samples: np.ndarray, sample_rate: int = 16000, **kwargs):
        return self.speech and len(samples) > 0


class FakeVoice:
    def __init__(self) -> None:
        self.cancelled = False

    async def cancel(self, reason: str = "cancel") -> None:
        self.cancelled = True


def _listener(enabled: bool, opened: list[FakeStream]) -> AudioListener:
    def factory(**kwargs):  # noqa: ANN003
        stream = FakeStream(**kwargs)
        opened.append(stream)
        return stream

    return AudioListener(
        enabled=enabled,
        max_record_seconds=1,
        stream_factory=factory,
    )


async def _manager(
    *,
    enabled: bool = True,
    review: bool = True,
    speech: bool = True,
    fail: bool = False,
    voice: FakeVoice | None = None,
):
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    opened: list[FakeStream] = []
    listener = _listener(enabled, opened)
    stt = FakeSTT(fail=fail)
    manager = SpeechInputManager(
        bus,
        state,
        listener,
        FakeVAD(speech),  # type: ignore[arg-type]
        stt,
        voice=voice,  # type: ignore[arg-type]
        review_before_send=review,
        interrupt_tts=True,
        listen_mode="push_to_talk",
        silence_seconds=2.0,
    )
    return bus, state, manager, listener, opened, stt


async def test_continuous_mode_sends_after_silence() -> None:
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    opened: list[FakeStream] = []
    listener = _listener(True, opened)
    vad = FakeVAD(complete=True)
    manager = SpeechInputManager(
        bus,
        state,
        listener,
        vad,  # type: ignore[arg-type]
        FakeSTT("qué tal"),
        voice=None,
        review_before_send=True,
        interrupt_tts=True,
        listen_mode="continuous",
        silence_seconds=2.0,
    )
    messages: list[str] = []
    done = asyncio.Event()

    async def on_message(event: BaseEvent) -> None:
        assert isinstance(event, UserMessage)
        messages.append(event.text)
        assert event.message_type == "voice"
        assert event.platform == "desktop"
        done.set()

    bus.subscribe(EventType.USER_MESSAGE, on_message)
    try:
        await manager.set_enabled(True)
        for _ in range(20):
            if listener.capturing:
                break
            await asyncio.sleep(0.05)
        assert listener.capturing
        listener._on_audio(np.ones((16000, 1), dtype=np.float32), 16000, None, None)
        async with asyncio.timeout(2):
            await done.wait()
        assert messages == ["qué tal"]
        assert vad.silence_ms == 2000
    finally:
        await manager.close()
        await bus.close()


async def test_disabled_mic_does_not_open_stream() -> None:
    bus, state, manager, listener, opened, _stt = await _manager(enabled=False)
    try:
        await manager.press()
        assert opened == []
        assert listener.capturing is False
        assert state.state is AppState.IDLE
    finally:
        await manager.close()
        await bus.close()


async def test_silence_is_discarded() -> None:
    bus, state, manager, listener, opened, stt = await _manager(speech=False)
    transcribed: list[str] = []

    async def on_text(event: BaseEvent) -> None:
        assert isinstance(event, UserSpeechTranscribed)
        transcribed.append(event.text)

    bus.subscribe(EventType.USER_SPEECH_TRANSCRIBED, on_text)
    try:
        await manager.press()
        assert opened and opened[0].started
        listener._on_audio(np.zeros((160, 1), dtype=np.float32), 160, None, None)
        await manager.release()
        assert stt.calls == 0
        assert transcribed == []
        assert state.state is AppState.IDLE
    finally:
        await manager.close()
        await bus.close()


async def test_review_publishes_transcript_without_user_message() -> None:
    bus, state, manager, listener, _opened, _stt = await _manager(review=True)
    transcripts: list[str] = []
    messages: list[str] = []

    async def on_text(event: BaseEvent) -> None:
        assert isinstance(event, UserSpeechTranscribed)
        transcripts.append(event.text)

    async def on_message(event: BaseEvent) -> None:
        assert isinstance(event, UserMessage)
        messages.append(event.text)

    bus.subscribe(EventType.USER_SPEECH_TRANSCRIBED, on_text)
    bus.subscribe(EventType.USER_MESSAGE, on_message)
    try:
        await manager.press()
        listener._on_audio(np.ones((160, 1), dtype=np.float32), 160, None, None)
        await manager.release()
        await bus._queue.join()
        assert transcripts == ["hola"]
        assert messages == []
        assert state.state is AppState.IDLE
    finally:
        await manager.close()
        await bus.close()


async def test_without_review_publishes_user_message() -> None:
    bus, _state, manager, listener, _opened, _stt = await _manager(review=False)
    messages: list[str] = []
    done = asyncio.Event()

    async def on_message(event: BaseEvent) -> None:
        assert isinstance(event, UserMessage)
        messages.append(event.text)
        assert event.message_type == "voice"
        done.set()

    bus.subscribe(EventType.USER_MESSAGE, on_message)
    try:
        await manager.press()
        listener._on_audio(np.ones((160, 1), dtype=np.float32), 160, None, None)
        await manager.release()
        async with asyncio.timeout(1):
            await done.wait()
        assert messages == ["hola"]
    finally:
        await manager.close()
        await bus.close()


async def test_press_cancels_tts() -> None:
    voice = FakeVoice()
    bus, state, manager, _listener, _opened, _stt = await _manager(voice=voice)
    try:
        await state.set_state(AppState.SPEAKING)
        await manager.press()
        assert voice.cancelled
        assert state.state is AppState.LISTENING
    finally:
        await manager.close()
        await bus.close()


async def test_stt_failure_returns_to_idle() -> None:
    bus, state, manager, listener, _opened, _stt = await _manager(fail=True)
    try:
        await manager.press()
        listener._on_audio(np.ones((80, 1), dtype=np.float32), 80, None, None)
        await manager.release()
        assert state.state is AppState.IDLE
    finally:
        await manager.close()
        await bus.close()


async def _continuous_manager(stt: FakeSTT, *, samples: int):
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    opened: list[FakeStream] = []
    listener = _listener(True, opened)
    manager = SpeechInputManager(
        bus,
        state,
        listener,
        FakeVAD(complete=True),  # type: ignore[arg-type]
        stt,
        voice=None,
        review_before_send=True,
        interrupt_tts=True,
        listen_mode="continuous",
        silence_seconds=1.5,
        min_speech_seconds=0.5,
    )
    messages: list[str] = []

    async def on_message(event: BaseEvent) -> None:
        assert isinstance(event, UserMessage)
        messages.append(event.text)

    bus.subscribe(EventType.USER_MESSAGE, on_message)
    await manager.set_enabled(True)
    for _ in range(20):
        if listener.capturing:
            break
        await asyncio.sleep(0.05)
    assert listener.capturing
    listener._on_audio(np.ones((samples, 1), dtype=np.float32), samples, None, None)
    return bus, manager, stt, messages


async def test_continuous_short_audio_is_not_sent() -> None:
    stt = FakeSTT("hola")
    bus, manager, stt, messages = await _continuous_manager(stt, samples=1600)
    try:
        await asyncio.sleep(0.8)
        await bus._queue.join()
        assert stt.calls == 0
        assert messages == []
    finally:
        await manager.close()
        await bus.close()


async def test_continuous_empty_transcript_is_not_sent() -> None:
    stt = FakeSTT("")
    bus, manager, stt, messages = await _continuous_manager(stt, samples=16000)
    try:
        for _ in range(40):
            if stt.calls:
                break
            await asyncio.sleep(0.05)
        await bus._queue.join()
        assert stt.calls == 1
        assert messages == []
    finally:
        await manager.close()
        await bus.close()


async def test_push_to_talk_empty_transcript_keeps_idle() -> None:
    bus, state, manager, listener, _opened, stt = await _manager(review=False)
    stt.text = ""
    messages: list[str] = []

    async def on_message(event: BaseEvent) -> None:
        assert isinstance(event, UserMessage)
        messages.append(event.text)

    bus.subscribe(EventType.USER_MESSAGE, on_message)
    try:
        await manager.press()
        listener._on_audio(np.ones((160, 1), dtype=np.float32), 160, None, None)
        await manager.release()
        await bus._queue.join()
        assert stt.calls == 1
        assert messages == []
        assert state.state is AppState.IDLE
    finally:
        await manager.close()
        await bus.close()


async def test_headphones_barge_in_cancels_voice_and_llm() -> None:
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    await state.set_state(AppState.SPEAKING)
    opened: list[FakeStream] = []
    listener = _listener(True, opened)
    voice = FakeVoice()
    cancelled = {"llm": False}

    async def cancel_llm() -> None:
        cancelled["llm"] = True

    manager = SpeechInputManager(
        bus,
        state,
        listener,
        FakeVAD(speech=True, complete=False),  # type: ignore[arg-type]
        FakeSTT("para"),
        voice=voice,  # type: ignore[arg-type]
        review_before_send=False,
        interrupt_tts=True,
        listen_mode="continuous",
        headphones_mode=True,
        barge_in_min_speech_ms=300,
        cancel_response=cancel_llm,
    )
    detected = asyncio.Event()

    async def on_speech(event: BaseEvent) -> None:
        detected.set()

    bus.subscribe(EventType.USER_SPEECH_DETECTED, on_speech)
    try:
        await manager.set_enabled(True)
        for _ in range(30):
            if listener.capturing:
                break
            await asyncio.sleep(0.05)
        assert listener.capturing
        listener._on_audio(np.ones((16000, 1), dtype=np.float32), 16000, None, None)
        async with asyncio.timeout(2):
            await detected.wait()
        assert voice.cancelled
        assert cancelled["llm"]
        assert state.state is AppState.LISTENING
    finally:
        await manager.close()
        await bus.close()


async def test_without_headphones_mic_stays_closed_while_speaking() -> None:
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    await state.set_state(AppState.SPEAKING)
    opened: list[FakeStream] = []
    listener = _listener(True, opened)
    manager = SpeechInputManager(
        bus,
        state,
        listener,
        FakeVAD(speech=True),  # type: ignore[arg-type]
        FakeSTT("hola"),
        voice=None,
        review_before_send=False,
        interrupt_tts=True,
        listen_mode="continuous",
        headphones_mode=False,
    )
    try:
        await manager.set_enabled(True)
        await asyncio.sleep(0.5)
        assert listener.capturing is False
        assert state.state is AppState.SPEAKING
    finally:
        await manager.close()
        await bus.close()


def test_record_limit_caps_buffer() -> None:
    opened: list[FakeStream] = []
    listener = _listener(True, opened)
    listener.max_record_seconds = 0.01
    listener._limit = 160
    assert listener.start()
    listener._on_audio(np.ones((400, 1), dtype=np.float32), 400, None, None)
    audio = listener.stop()
    assert len(audio) == 160


def test_keep_tail_drops_old_silence() -> None:
    opened: list[FakeStream] = []
    listener = _listener(True, opened)
    assert listener.start()
    listener._on_audio(np.ones((1000, 1), dtype=np.float32), 1000, None, None)
    listener.keep_tail(100)
    audio = listener.snapshot()
    assert len(audio) == 100
