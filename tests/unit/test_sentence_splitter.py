"""Pruebas del divisor de frases."""

from localcompanion.voice.sentence_splitter import SentenceSplitter


def test_sentence_split_across_chunks() -> None:
    splitter = SentenceSplitter()
    assert splitter.feed("Hola, esto es") == []
    assert splitter.feed(" una frase. Y otra") == ["Hola, esto es una frase."]
    assert splitter.flush() == ["Y otra"]


def test_simple_abbreviation_does_not_split() -> None:
    splitter = SentenceSplitter()
    assert splitter.feed("Hablé con el Dr. Pérez. Luego salí.") == [
        "Hablé con el Dr. Pérez.",
    ]
    assert splitter.flush() == ["Luego salí."]
