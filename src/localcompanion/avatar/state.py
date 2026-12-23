"""Estado visible del avatar. No elige la emoción."""

from __future__ import annotations

from dataclasses import dataclass

from localcompanion.personality.emotion import DEFAULT_EMOTION


@dataclass(frozen=True)
class AvatarState:
    expression: str = DEFAULT_EMOTION.value
    mouth: bool = False
    speaking: bool = False
