"""Mensajes de error para la interfaz."""

from localcompanion.core.user_errors import user_message


def test_known_origin_has_spanish_message() -> None:
    text = user_message("llm", "connection refused")
    assert "modelo local" in text
    assert "connection refused" not in text


def test_unknown_origin_keeps_message() -> None:
    assert user_message("otro", "detalle concreto") == "detalle concreto"
