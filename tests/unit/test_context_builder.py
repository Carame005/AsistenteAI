"""Pruebas del constructor de contexto."""

from localcompanion.ai.context_builder import ContextBuilder


def test_window_keeps_recent_messages_in_order() -> None:
    context = ContextBuilder(recent_message_limit=3)
    context.add("user", "uno")
    context.add("assistant", "dos")
    context.add("user", "tres")
    context.add("assistant", "cuatro")
    built = context.build("sistema")
    assert [item.role for item in built] == ["system", "assistant", "user", "assistant"]
    assert [item.content for item in built] == ["sistema", "dos", "tres", "cuatro"]
