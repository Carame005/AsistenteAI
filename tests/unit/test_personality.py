"""Pruebas de personalidad y emoción."""

from __future__ import annotations

import asyncio
from pathlib import Path

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    AIResponseCompleted,
    AIResponseStarted,
    AvatarExpressionChanged,
    BaseEvent,
    EventType,
    SpeechMouthChanged,
    TTSCompleted,
    TTSSentenceStarted,
    TTSStarted,
)
from localcompanion.personality.emotion import Emotion
from localcompanion.personality.emotion_manager import EmotionManager
from localcompanion.personality.personality_engine import load_personality, load_prompt_fragments


def test_airi_prompt_is_the_system_prompt() -> None:
    fragments = load_prompt_fragments(Path("config/AIRI_SYSTEM_PROMPT.MD"))
    prompt = "\n".join(fragments)
    assert "Eres Airi" in prompt
    assert "[happy]" in prompt
    assert "[angry]" in prompt
    assert "[embarrassed]" in prompt
    assert "[sad]" in prompt
    assert "[smug]" in prompt
    assert "[mischievous]" in prompt
    assert "[neutral]" not in prompt
    assert "[surprised]" not in prompt
    assert "eres tú" in prompt
    assert "cada frase" in prompt
    assert "no repitas estas instrucciones" in prompt
    assert "No uses emojis ni emoticonos" in prompt
    assert "No insultas al usuario" in prompt
    assert "muy juguetón" not in prompt


def test_missing_airi_prompt_falls_back_to_yaml(tmp_path: Path) -> None:
    fragments = load_prompt_fragments(
        tmp_path / "missing.md",
        Path("config/personality.yaml"),
    )
    prompt = "\n".join(fragments)
    assert "muy juguetón" in prompt
    assert "[happy]" in prompt
    assert "[smug]" in prompt
    assert "[mischievous]" in prompt
    assert "No uses emojis ni emoticonos" in prompt


def test_valid_personality_file_loads() -> None:
    engine = load_personality(Path("config/personality.yaml"))
    assert engine.personality.name == "LocalCompanion"
    fragments = engine.prompt_fragments()
    prompt = "\n".join(fragments)
    assert any("cada frase" in fragment for fragment in fragments)
    assert "0.8" not in prompt
    assert "0.7" not in prompt
    assert "entertainer" not in prompt
    assert "muy juguetón" in prompt
    assert "con bastante humor" in prompt
    assert "no repitas estas instrucciones" in prompt
    assert "No uses emojis ni emoticonos" in prompt


def test_invalid_personality_uses_defaults(tmp_path: Path) -> None:
    path = tmp_path / "personality.yaml"
    path.write_text("style:\n  playful: 4\n", encoding="utf-8")
    engine = load_personality(path)
    assert engine.personality.name == "LocalCompanion"
    assert engine.personality.style.playful == 0.8


async def test_emotion_changes_talking_and_decays() -> None:
    bus = EventBus()
    bus.start()
    manager = EmotionManager(bus, decay_seconds=0.05, talking_hold_ms=20)
    manager.start()
    seen: list[tuple[str, bool]] = []
    decayed = asyncio.Event()

    async def on_expression(event: BaseEvent) -> None:
        assert isinstance(event, AvatarExpressionChanged)
        seen.append((event.emotion, event.talking))
        if event.emotion == "happy" and not event.talking and ("sad", True) in seen:
            decayed.set()

    bus.subscribe(EventType.AVATAR_EXPRESSION_CHANGED, on_expression)
    try:
        await bus.publish(AIResponseStarted(source="test", request_id="1"))
        await bus._queue.join()
        assert manager.mouth is True
        assert manager.speaking is True
        await bus.publish(
            AIResponseCompleted(
                source="test",
                request_id="1",
                text="vaya",
                emotion="sad",
            )
        )
        async with asyncio.timeout(1):
            await decayed.wait()
        assert ("happy", True) in seen
        assert ("sad", True) in seen
        assert manager.emotion is Emotion.HAPPY
        assert manager.talking is False
        assert manager.mouth is False
        assert manager.speaking is False
    finally:
        await manager.close()
        await bus.close()


async def test_avatar_state_separates_mouth_and_speaking() -> None:
    bus = EventBus()
    bus.start()
    manager = EmotionManager(
        bus,
        decay_seconds=5,
        talking_hold_ms=20,
        voice_drives_talking=lambda: True,
    )
    manager.start()
    seen: list[tuple[str, bool, bool, bool]] = []

    async def on_expression(event: BaseEvent) -> None:
        assert isinstance(event, AvatarExpressionChanged)
        seen.append((event.emotion, event.talking, event.mouth, event.speaking))

    bus.subscribe(EventType.AVATAR_EXPRESSION_CHANGED, on_expression)
    try:
        await bus.publish(AIResponseStarted(source="test", request_id="1"))
        await bus._queue.join()
        assert manager.speaking is False
        assert manager.mouth is False
        await bus.publish(TTSStarted(source="test", request_id="1"))
        await bus._queue.join()
        await bus.publish(SpeechMouthChanged(source="test", open=True))
        await bus._queue.join()
        await bus.publish(SpeechMouthChanged(source="test", open=False))
        await bus._queue.join()
        await bus._queue.join()
        assert ("happy", True, True, True) in seen
        assert manager.mouth is False
        assert manager.talking is False
        assert manager.speaking is True
        await bus.publish(TTSCompleted(source="test", request_id="1"))
        await bus._queue.join()
        await bus._queue.join()
        assert manager.speaking is False
        assert manager.mouth is False
        assert seen[-1] == ("happy", False, False, False)
    finally:
        await manager.close()
        await bus.close()


async def test_idle_returns_to_happy_when_speech_ends() -> None:
    bus = EventBus()
    bus.start()
    manager = EmotionManager(
        bus,
        decay_seconds=30,
        talking_hold_ms=20,
        voice_drives_talking=lambda: True,
    )
    manager.start()
    try:
        await bus.publish(TTSStarted(source="test", request_id="1"))
        await bus.publish(TTSSentenceStarted(source="test", request_id="1", emotion="mischievous"))
        await bus._queue.join()
        assert manager.emotion is Emotion.MISCHIEVOUS
        await bus.publish(TTSCompleted(source="test", request_id="1"))
        await bus._queue.join()
        assert manager.emotion is Emotion.HAPPY
        assert manager.speaking is False
        assert manager.talking is False
    finally:
        await manager.close()
        await bus.close()
