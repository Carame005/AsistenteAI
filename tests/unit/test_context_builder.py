"""Pruebas del constructor de contexto."""

from localcompanion.ai.context_builder import (
    SPONTANEOUS_MARK,
    ContextBuilder,
    clip_extra,
    compose_turn_extra,
)


def test_window_keeps_recent_messages_in_order() -> None:
    context = ContextBuilder(recent_message_limit=3)
    context.add("user", "uno")
    context.add("assistant", "dos")
    context.add("user", "tres")
    context.add("assistant", "cuatro")
    built = context.build("sistema")
    assert [item.role for item in built] == ["system", "user", "assistant"]
    assert [item.content for item in built] == ["sistema", "tres", "cuatro"]


def test_build_drops_empty_messages_and_leading_assistant() -> None:
    context = ContextBuilder(recent_message_limit=10)
    context.add("assistant", "comentario previo")
    context.add("user", "   ")
    context.add("user", "hola")
    context.add("assistant", "")
    context.add("assistant", "qué tal")
    built = context.build("sistema")
    assert [item.role for item in built] == ["system", "user", "assistant"]
    assert [item.content for item in built[1:]] == ["hola", "qué tal"]


def test_build_merges_consecutive_roles() -> None:
    context = ContextBuilder(recent_message_limit=10)
    context.add("user", "uno")
    context.add("user", "dos")
    context.add("assistant", "tres")
    context.add("assistant", "cuatro")
    built = context.build("sistema")
    assert [item.role for item in built] == ["system", "user", "assistant"]
    assert built[1].content == "uno\n\ndos"
    assert built[2].content == "tres\n\ncuatro"


def test_final_user_is_appended_and_not_stored() -> None:
    context = ContextBuilder(recent_message_limit=10)
    context.add("user", "hola")
    context.add("assistant", "hey")
    built = context.build(
        "sistema",
        final_user="Iniciativa autónoma.\nContexto observado:\npantalla",
    )
    assert [item.role for item in built] == ["system", "user", "assistant", "user"]
    assert built[-1].content.startswith("Iniciativa autónoma.")
    assert [item.content for item in context.messages] == ["hola", "hey"]


def test_images_attach_only_to_the_last_user_message() -> None:
    context = ContextBuilder(recent_message_limit=10)
    context.add("user", "hola")
    context.add("assistant", "hey")
    image = b"jpeg-bytes"
    built = context.build("sistema", final_user="qué ves en la pantalla", images=(image,))
    assert built[-1].role == "user"
    assert built[-1].images == (image,)
    assert all(item.images == () for item in built[:-1])
    assert context.messages[-1].images == ()


def test_spontaneous_comments_keep_alternating_without_user_messages() -> None:
    context = ContextBuilder(recent_message_limit=20)
    for index in range(6):
        context.add_spontaneous(f"comentario {index}")
    built = context.build("sistema", final_user="Iniciativa autónoma.")
    roles = [item.role for item in built[1:]]
    assert roles[0] == "user"
    assert all(left != right for left, right in zip(roles, roles[1:], strict=False))
    assert built[1].content == SPONTANEOUS_MARK
    assert "comentario 0" in [item.content for item in built]
    assert "comentario 5" in [item.content for item in built]
    assert built[-1].content == "Iniciativa autónoma."


def test_session_history_is_capped() -> None:
    context = ContextBuilder(recent_message_limit=3)
    for index in range(10):
        context.add("user", f"u{index}")
        context.add("assistant", f"a{index}")
    assert len(context.messages) == 6
    assert context.messages[0].content == "u7"


def test_extra_budget_does_not_drop_the_user_turn() -> None:
    extra = compose_turn_extra(
        profile="Perfil " + ("x" * 80),
        memories=["recuerdo largo " + ("y" * 80)],
        budget=40,
    )
    assert extra is not None
    assert extra.endswith("…")
    context = ContextBuilder(recent_message_limit=4)
    built = context.build("sistema", extra, final_user="pregunta del usuario")
    assert built[-1].content == "pregunta del usuario"
    assert clip_extra("corto", 40) == "corto"
