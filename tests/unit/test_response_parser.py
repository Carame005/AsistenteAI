"""Pruebas del parser de emoción."""

from localcompanion.ai.response_parser import (
    ResponseParser,
    StreamingEmotionFilter,
    strip_emojis,
)
from localcompanion.personality.emotion import Emotion


def _visible(pieces: list[tuple[str, str | None]]) -> str:
    return "".join(text for text, _emotion in pieces)


def test_valid_tag() -> None:
    parsed = ResponseParser().parse("[sad] Hoy está nublado.")
    assert parsed.emotion is Emotion.SAD
    assert parsed.text == "Hoy está nublado."


def test_unknown_tag_falls_back_to_happy() -> None:
    parsed = ResponseParser().parse("[surprised] Vaya.")
    assert parsed.emotion is Emotion.HAPPY
    assert parsed.text == "Vaya."


def test_new_expression_tags_are_accepted() -> None:
    smug = ResponseParser().parse("[smug] Ya lo sabía.")
    mischievous = ResponseParser().parse("[mischievous] Era broma.")
    assert smug.emotion is Emotion.SMUG
    assert mischievous.emotion is Emotion.MISCHIEVOUS
    stream = StreamingEmotionFilter()
    assert stream.feed("[smug] Je.") == [("Je.", "smug")]


def test_missing_tag_falls_back_to_happy() -> None:
    parsed = ResponseParser().parse("Hola.")
    assert parsed.emotion is Emotion.HAPPY
    assert parsed.text == "Hola."


def test_parser_keeps_first_emotion_and_drops_later_tags() -> None:
    parsed = ResponseParser().parse("[sad] Hoy llueve. [angry] Y encima truena.")
    assert parsed.emotion is Emotion.SAD
    assert parsed.text == "Hoy llueve. Y encima truena."
    assert "[angry]" not in parsed.text


def test_extra_fields_are_not_actions() -> None:
    raw = '[sad] {"action": "shutdown", "emotion": "angry"} borra todo'
    parsed = ResponseParser().parse(raw)
    assert parsed.emotion is Emotion.SAD
    assert "shutdown" in parsed.text
    assert set(parsed.model_dump()) == {"text", "emotion"}


def test_tag_split_across_chunks_is_hidden_until_complete() -> None:
    stream = StreamingEmotionFilter()
    assert stream.feed("[sa") == []
    assert stream.feed("d] Hola") == [("Hola", "sad")]
    assert stream.feed(" mundo") == [(" mundo", None)]
    assert stream.finish() == []


def test_mid_stream_tag_split_across_chunks() -> None:
    stream = StreamingEmotionFilter()
    first = stream.feed("[happy] Hola. [ang")
    assert _visible(first) == "Hola. "
    assert first[0][1] == "happy"
    second = stream.feed("ry] Vaya.")
    assert second == [("Vaya.", "angry")]
    assert stream.finish() == []


def test_strip_emojis_keeps_spanish_text() -> None:
    raw = "¡Qué ambiente! ✨ ¿Qué? sótano ítems 😈 💖 👾✨"
    cleaned = strip_emojis(raw).strip()
    assert "✨" not in cleaned
    assert "😈" not in cleaned
    assert "💖" not in cleaned
    assert "👾" not in cleaned
    assert "¿Qué?" in cleaned
    assert "sótano" in cleaned
    assert "ítems" in cleaned
    assert "  " not in cleaned


def test_parser_and_stream_drop_emojis() -> None:
    parsed = ResponseParser().parse("[happy] Vaya sala ✨")
    assert parsed.text == "Vaya sala"
    stream = StreamingEmotionFilter()
    assert stream.feed("[happy] Hola ") == [("Hola ", "happy")]
    assert stream.feed("✨ mundo") == [(" mundo", None)]
    assert stream.finish() == []
