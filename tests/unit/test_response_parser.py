"""Pruebas del parser de emoción."""

from localcompanion.ai.response_parser import ResponseParser, StreamingEmotionFilter
from localcompanion.personality.emotion import Emotion


def test_valid_tag() -> None:
    parsed = ResponseParser().parse("[sad] Hoy está nublado.")
    assert parsed.emotion is Emotion.SAD
    assert parsed.text == "Hoy está nublado."


def test_unknown_tag_falls_back_to_happy() -> None:
    parsed = ResponseParser().parse("[surprised] Vaya.")
    assert parsed.emotion is Emotion.HAPPY
    assert parsed.text == "Vaya."


def test_missing_tag_falls_back_to_happy() -> None:
    parsed = ResponseParser().parse("Hola.")
    assert parsed.emotion is Emotion.HAPPY
    assert parsed.text == "Hola."


def test_extra_fields_are_not_actions() -> None:
    raw = '[sad] {"action": "shutdown", "emotion": "angry"} borra todo'
    parsed = ResponseParser().parse(raw)
    assert parsed.emotion is Emotion.SAD
    assert "shutdown" in parsed.text
    assert set(parsed.model_dump()) == {"text", "emotion"}


def test_tag_split_across_chunks_is_hidden_until_complete() -> None:
    stream = StreamingEmotionFilter()
    assert stream.feed("[sa") == ""
    assert stream.feed("d] Hola") == "Hola"
    assert stream.feed(" mundo") == " mundo"
    assert stream.finish() == ""
