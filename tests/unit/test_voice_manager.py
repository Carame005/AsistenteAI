"""Pruebas del gestor de voz con dobles."""

from __future__ import annotations

import asyncio

import numpy as np

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    AIResponseCompleted,
    AIResponseDelta,
    AIResponseStarted,
    BaseEvent,
    EventType,
    TTSCompleted,
)
from localcompanion.core.state_manager import AppState, StateManager
from localcompanion.voice.engines.base_engine import TTSBackend
from localcompanion.voice.models.voice_profile import VoiceProfile
from localcompanion.voice.voice_manager import VoiceManager


class FakeTTS(TTSBackend):
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.spoken: list[str] = []

    async def list_voices(self) -> list[VoiceProfile]:
        return []

    async def load_voice(self, voice_id: str) -> None:
        return None

    async def synthesize(self, text: str, voice_id: str, *, speech_rate: float = 1.0):
        if self.fail:
            raise RuntimeError("motor caído")
        self.spoken.append(text)
        return np.zeros(8, dtype=np.int16), 16000

    async def unload(self) -> None:
        return None

    async def health_check(self) -> bool:
        return not self.fail


class FakePlayer:
    def __init__(self) -> None:
        self.played = 0
        self.cancelled = False
        self.volume = 1.0
        self.device = None
        self.gate = asyncio.Event()
        self.gate.set()
        self.started = asyncio.Event()

    async def play(self, samples, sample_rate: int) -> None:
        self.played += 1
        self.started.set()
        await self.gate.wait()

    def cancel(self) -> None:
        self.cancelled = True
        self.gate.set()


async def _ready(engine: FakeTTS, player: FakePlayer):
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    manager = VoiceManager(
        bus,
        state,
        engine,
        player,  # type: ignore[arg-type]
        enabled=True,
        active_voice_id="demo",
        speech_rate=1.0,
    )
    manager.start()
    return bus, state, manager


async def test_speaks_by_sentence_and_returns_to_idle() -> None:
    engine = FakeTTS()
    player = FakePlayer()
    bus, state, manager = await _ready(engine, player)
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, TTSCompleted)
        if not event.cancelled:
            done.set()

    bus.subscribe(EventType.TTS_COMPLETED, on_done)
    try:
        await bus.publish(AIResponseStarted(source="test", request_id="r1"))
        await bus.publish(AIResponseDelta(source="test", request_id="r1", text="Hola. "))
        await bus.publish(AIResponseDelta(source="test", request_id="r1", text="Adiós."))
        await bus.publish(AIResponseCompleted(source="test", request_id="r1", text="Hola. Adiós."))
        async with asyncio.timeout(1):
            await done.wait()
        assert engine.spoken == ["Hola.", "Adiós."]
        assert player.played == 2
        assert state.state is AppState.IDLE
    finally:
        await manager.close()
        await bus.close()


async def test_new_response_cancels_previous_speech() -> None:
    engine = FakeTTS()
    player = FakePlayer()
    player.gate.clear()
    bus, state, manager = await _ready(engine, player)
    cancelled = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, TTSCompleted)
        if event.cancelled:
            cancelled.set()

    bus.subscribe(EventType.TTS_COMPLETED, on_done)
    try:
        await bus.publish(AIResponseStarted(source="test", request_id="r1"))
        await bus.publish(AIResponseDelta(source="test", request_id="r1", text="Primera frase. "))
        await bus.publish(
            AIResponseCompleted(source="test", request_id="r1", text="Primera frase.")
        )
        async with asyncio.timeout(1):
            await player.started.wait()
        await bus.publish(AIResponseStarted(source="test", request_id="r2"))
        async with asyncio.timeout(1):
            await cancelled.wait()
        assert player.cancelled
    finally:
        player.gate.set()
        await manager.close()
        await bus.close()


async def test_engine_failure_keeps_running() -> None:
    engine = FakeTTS(fail=True)
    player = FakePlayer()
    bus, state, manager = await _ready(engine, player)
    errors: list[str] = []
    seen = asyncio.Event()

    async def on_error(event: BaseEvent) -> None:
        errors.append(event.type.value)
        seen.set()

    bus.subscribe(EventType.ERROR_OCCURRED, on_error)
    try:
        await bus.publish(AIResponseStarted(source="test", request_id="r1"))
        await bus.publish(AIResponseCompleted(source="test", request_id="r1", text="Hola."))
        async with asyncio.timeout(1):
            await seen.wait()
        assert errors
        assert state.state in {AppState.IDLE, AppState.SPEAKING}
    finally:
        await manager.close()
        await bus.close()
