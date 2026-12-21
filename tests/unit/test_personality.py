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
)
from localcompanion.personality.emotion import Emotion
from localcompanion.personality.emotion_manager import EmotionManager
from localcompanion.personality.personality_engine import load_personality


def test_valid_personality_file_loads() -> None:
    engine = load_personality(Path("config/personality.yaml"))
    assert engine.personality.name == "LocalCompanion"
    fragments = engine.prompt_fragments()
    assert any("[happy]" in fragment for fragment in fragments)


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
        if event.emotion == "happy" and not event.talking and ("sad", False) in seen:
            decayed.set()

    bus.subscribe(EventType.AVATAR_EXPRESSION_CHANGED, on_expression)
    try:
        await bus.publish(AIResponseStarted(source="test", request_id="1"))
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
        assert ("sad", True) in seen or ("sad", False) in seen
        assert manager.emotion is Emotion.HAPPY
        assert manager.talking is False
    finally:
        await manager.close()
        await bus.close()
