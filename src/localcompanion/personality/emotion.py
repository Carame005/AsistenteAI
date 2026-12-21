"""Emociones oficiales del avatar."""

from enum import StrEnum


class Emotion(StrEnum):
    HAPPY = "happy"
    ANGRY = "angry"
    EMBARRASSED = "embarrassed"
    SAD = "sad"


DEFAULT_EMOTION = Emotion.HAPPY
ALLOWED_EMOTIONS = frozenset(item.value for item in Emotion)
