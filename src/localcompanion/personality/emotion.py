"""Emociones oficiales del avatar."""

from enum import StrEnum


class Emotion(StrEnum):
    HAPPY = "happy"
    ANGRY = "angry"
    EMBARRASSED = "embarrassed"
    SAD = "sad"
    SMUG = "smug"
    MISCHIEVOUS = "mischievous"


DEFAULT_EMOTION = Emotion.HAPPY
ALLOWED_EMOTIONS = frozenset(item.value for item in Emotion)
