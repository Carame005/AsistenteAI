"""Pruebas del gestor de conversación."""

from __future__ import annotations

import asyncio
import os

from fakes import FakeLLMClient, unavailable
from localcompanion.ai.context_builder import SPONTANEOUS_MARK
from localcompanion.ai.conversation_manager import (
    ConversationManager,
    _spontaneous_instruction,
    _support_context,
)
from localcompanion.ai.llm_client import LLMHealth, LLMLoading, LLMResponseError
from localcompanion.core.config import LLMSettings
from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    AIResponseCompleted,
    BaseEvent,
    ErrorOccurred,
    EventType,
    UserMessage,
)
from localcompanion.core.state_manager import AppState, StateManager
from localcompanion.perception.app_context import AppContext, ObservationSnapshot
from localcompanion.perception.window_info import WindowInfo, WindowReader


async def _ready(client: FakeLLMClient, screen_image=None, identity_image=None):
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    manager = ConversationManager(
        bus,
        state,
        client,
        LLMSettings(startup_wait_seconds=0.4, retry_interval_seconds=0.05),
        recent_message_limit=20,
        screen_image=screen_image,
        identity_image=identity_image,
    )
    manager.start()
    return bus, state, manager


async def test_full_turn_streams_and_returns_to_idle() -> None:
    client = FakeLLMClient(["[happy] Ho", "la"])
    bus, state, manager = await _ready(client)
    completed: list[AIResponseCompleted] = []
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, AIResponseCompleted)
        completed.append(event)
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await done.wait()
        assert completed[0].text == "Hola"
        assert completed[0].cancelled is False
        assert state.state is AppState.IDLE
        assert manager.pending_text is None
        assert [item.content for item in manager.context.messages] == ["hola", "Hola"]
    finally:
        await manager.close()
        await bus.close()


async def test_failure_keeps_user_message_and_retry_succeeds() -> None:
    client = FakeLLMClient(error=unavailable())
    bus, state, manager = await _ready(client)
    errors: list[ErrorOccurred] = []
    failed = asyncio.Event()
    done = asyncio.Event()

    async def on_error(event: BaseEvent) -> None:
        assert isinstance(event, ErrorOccurred)
        errors.append(event)
        failed.set()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.ERROR_OCCURRED, on_error)
    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await failed.wait()
        assert manager.pending_text == "hola"
        assert manager.context.messages[0].content == "hola"
        assert state.state is AppState.IDLE
        client.error = None
        client.chunks = ["recuperado"]
        await manager.retry()
        async with asyncio.timeout(1):
            await done.wait()
        assert manager.pending_text is None
        assert manager.context.messages[-1].content == "recuperado"
        assert client.calls >= 2
    finally:
        await manager.close()
        await bus.close()


async def test_spontaneous_comment_is_not_stored_as_user_message() -> None:
    client = FakeLLMClient(["[happy] Veo el editor"])
    bus, state, manager = await _ready(client)
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        assert manager.request_spontaneous("COMMENT", "Aplicación: code.exe")
        async with asyncio.timeout(1):
            await done.wait()
        assert [item.role for item in manager.context.messages] == ["user", "assistant"]
        assert manager.context.messages[0].content == SPONTANEOUS_MARK
        assert manager.context.messages[1].content == "Veo el editor"
        assert client.last_messages[0].role == "system"
        assert "Iniciativa autónoma" not in client.last_messages[0].content
        assert client.last_messages[-1].role == "user"
        assert "Contexto observado, solo de apoyo:" in client.last_messages[-1].content
        assert "Aplicación: code.exe" in client.last_messages[-1].content
        assert state.state is AppState.IDLE
    finally:
        await manager.close()
        await bus.close()


async def test_user_message_replaces_spontaneous_turn() -> None:
    client = FakeLLMClient(hang=True)
    bus, _state, manager = await _ready(client)
    try:
        assert manager.request_spontaneous("REACTION", "pantalla")
        await client.started.wait()
        client.hang = False
        client.chunks = ["[happy] Hola"]
        done = asyncio.Event()

        async def on_done(event: BaseEvent) -> None:
            assert isinstance(event, AIResponseCompleted)
            if not event.cancelled:
                done.set()

        bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await done.wait()
        assert manager.context.messages[-1].content == "Hola"
        assert any(item.content == "hola" for item in manager.context.messages)
    finally:
        await manager.close()
        await bus.close()


async def test_cancel_stops_stream() -> None:
    client = FakeLLMClient(hang=True)
    bus, _state, manager = await _ready(client)
    completed: list[AIResponseCompleted] = []
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, AIResponseCompleted)
        completed.append(event)
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        await client.started.wait()
        await manager.cancel()
        async with asyncio.timeout(1):
            await done.wait()
        assert completed[0].cancelled is True
    finally:
        await manager.close()
        await bus.close()


async def test_empty_response_is_not_stored() -> None:
    client = FakeLLMClient(["[happy]"])
    bus, _state, manager = await _ready(client)
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await done.wait()
        assert [item.role for item in manager.context.messages] == ["user"]
        assert manager.context.messages[0].content == "hola"
    finally:
        await manager.close()
        await bus.close()


async def test_spontaneous_turn_sends_screen_image() -> None:
    client = FakeLLMClient(["[happy] Veo el juego"])
    bus, _state, manager = await _ready(client, screen_image=lambda: b"jpeg")
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        assert manager.request_spontaneous("COMMENT", "pantalla")
        async with asyncio.timeout(1):
            await done.wait()
        assert client.seen_images == [(b"jpeg",)]
        assert client.last_messages[-1].images == (b"jpeg",)
    finally:
        await manager.close()
        await bus.close()


async def test_user_turn_sends_portrait_with_the_screen() -> None:
    client = FakeLLMClient(["[happy] Esa soy yo"])
    bus, _state, manager = await _ready(
        client,
        screen_image=lambda: b"jpeg",
        identity_image=lambda: b"retrato",
    )
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="quién es esa"))
        async with asyncio.timeout(1):
            await done.wait()
        assert client.seen_images == [(b"retrato", b"jpeg")]
        system = client.last_messages[0].content
        assert "La primera eres tú, Airi" in system
        assert "La segunda imagen es la pantalla" in system
        assert "No la trates como otra persona" in system
        assert "no forma parte de la pantalla" in system
        assert "Otro personaje, un VTuber, el avatar del usuario u otro dibujo no eres tú" in system
        assert "No comentes la imagen de referencia ni tu propio dibujo del escritorio." in system
        assert "La segunda imagen es la pantalla." in client.last_messages[-1].content
    finally:
        await manager.close()
        await bus.close()


async def test_user_turn_sends_screen_image() -> None:
    client = FakeLLMClient(["[happy] Un menú"])
    bus, _state, manager = await _ready(client, screen_image=lambda: b"jpeg")
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await done.wait()
        assert client.seen_images == [(b"jpeg",)]
        assert "reaccionando al juego" not in client.last_messages[0].content
    finally:
        await manager.close()
        await bus.close()


async def test_spoken_turn_notes_game_exclamations() -> None:
    client = FakeLLMClient(["[happy] Ese ítem es una mierda"])
    bus, _state, manager = await _ready(client, screen_image=lambda: b"jpeg")
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="speech_input", text="vaya puta mierda de ítem"))
        async with asyncio.timeout(1):
            await done.wait()
        assert client.seen_images == [(b"jpeg",)]
        system = client.last_messages[0].content
        assert "reaccionando al juego" in system
        assert "sin preguntarle qué le pasa ni a qué juega" in system
    finally:
        await manager.close()
        await bus.close()


async def test_observation_off_logs_desactivada(caplog) -> None:
    class OffImage:
        last_age_ms = None
        last_skip_reason = "desactivada"

        def __call__(self) -> bytes | None:
            return None

    client = FakeLLMClient(["[happy] Dime"])
    bus, _state, manager = await _ready(client, screen_image=OffImage())
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        with caplog.at_level("DEBUG"):
            await bus.publish(UserMessage(source="test", text="hola"))
            async with asyncio.timeout(1):
                await done.wait()
        assert "imagen=no motivo=desactivada" in caplog.text
        assert client.seen_images == [()]
    finally:
        await manager.close()
        await bus.close()


async def test_image_failure_retries_without_vision() -> None:
    client = FakeLLMClient(["[happy] Sin imagen"])
    client.fail_with_image = True
    bus, _state, manager = await _ready(client, screen_image=lambda: b"jpeg")
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        assert manager.request_spontaneous("COMMENT", "pantalla")
        async with asyncio.timeout(1):
            await done.wait()
        assert client.calls == 2
        assert client.seen_images == [(b"jpeg",), ()]
        assert manager.context.messages[-1].content == "Sin imagen"
    finally:
        await manager.close()
        await bus.close()


async def test_loading_with_image_keeps_vision() -> None:
    client = FakeLLMClient(["[happy] Te veo"])
    client.stream_errors = [LLMLoading("El modelo LLM aún se está cargando")]
    bus, _state, manager = await _ready(client, screen_image=lambda: b"jpeg")
    done = asyncio.Event()
    errors: list[ErrorOccurred] = []

    async def on_done(event: BaseEvent) -> None:
        done.set()

    async def on_error(event: BaseEvent) -> None:
        assert isinstance(event, ErrorOccurred)
        errors.append(event)

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    bus.subscribe(EventType.ERROR_OCCURRED, on_error)
    try:
        assert manager.request_spontaneous("COMMENT", "pantalla")
        async with asyncio.timeout(1):
            await done.wait()
        assert errors == []
        assert client.seen_images == [(b"jpeg",), (b"jpeg",)]
        done.clear()
        assert manager.request_spontaneous("COMMENT", "pantalla")
        async with asyncio.timeout(1):
            await done.wait()
        assert client.seen_images[-1] == (b"jpeg",)
    finally:
        await manager.close()
        await bus.close()


async def test_other_response_error_does_not_pause_vision() -> None:
    client = FakeLLMClient(["[happy] Luego"])
    client.stream_errors = [
        LLMResponseError(
            "El servidor LLM respondió HTTP 400",
            status_code=400,
            detail="roles must alternate",
        )
    ]
    bus, _state, manager = await _ready(client, screen_image=lambda: b"jpeg")
    failed = asyncio.Event()

    async def on_error(event: BaseEvent) -> None:
        failed.set()

    bus.subscribe(EventType.ERROR_OCCURRED, on_error)
    try:
        assert manager.request_spontaneous("COMMENT", "pantalla")
        async with asyncio.timeout(1):
            await failed.wait()
        assert client.seen_images == [(b"jpeg",)]
    finally:
        await manager.close()
        await bus.close()


async def test_turn_waits_while_model_is_loading() -> None:
    client = FakeLLMClient(["[happy] Ya"])
    client.health_results = [LLMHealth(False, "cargando"), LLMHealth(True, "ok")]
    bus, _state, manager = await _ready(client)
    done = asyncio.Event()
    errors: list[ErrorOccurred] = []

    async def on_done(event: BaseEvent) -> None:
        done.set()

    async def on_error(event: BaseEvent) -> None:
        assert isinstance(event, ErrorOccurred)
        errors.append(event)

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    bus.subscribe(EventType.ERROR_OCCURRED, on_error)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await done.wait()
        assert errors == []
        assert manager.context.messages[-1].content == "Ya"
    finally:
        await manager.close()
        await bus.close()


async def test_cancel_during_llm_wait_publishes_cancelled() -> None:
    client = FakeLLMClient(available=False)
    bus, _state, manager = await _ready(client)
    cancelled = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, AIResponseCompleted)
        if event.cancelled:
            cancelled.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        await asyncio.sleep(0.05)
        await manager.cancel()
        async with asyncio.timeout(1):
            await cancelled.wait()
        assert manager.pending_text == "hola"
    finally:
        await manager.close()
        await bus.close()


async def test_llm_wait_deadline_keeps_pending_message() -> None:
    client = FakeLLMClient(available=False)
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    manager = ConversationManager(
        bus,
        state,
        client,
        LLMSettings(startup_wait_seconds=0.15, retry_interval_seconds=0.05),
        recent_message_limit=20,
    )
    manager.start()
    failed = asyncio.Event()

    async def on_error(event: BaseEvent) -> None:
        failed.set()

    bus.subscribe(EventType.ERROR_OCCURRED, on_error)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await failed.wait()
        assert manager.pending_text == "hola"
        assert client.calls == 0
    finally:
        await manager.close()
        await bus.close()


def test_spontaneous_instruction_is_concrete_and_avoids_repeats() -> None:
    comment = _spontaneous_instruction(
        "COMMENT", "Aplicación: isaac.exe", ("Ese enemigo no me gusta",)
    )
    assert "Parece que" in comment
    assert "Veo que" in comment
    assert "No nombres el juego ni la aplicación." in comment
    assert "tu propio avatar del escritorio" in comment
    assert "No uses emojis." in comment
    assert "No insultes ni critiques todo." in comment
    assert "solo de apoyo" in comment
    assert "Ese enemigo no me gusta" in comment
    assert "No empieces como estos comentarios: Ese enemigo." in comment
    assert "Aplicación: isaac.exe" in comment
    question = _spontaneous_instruction("COMMENT", "sala", ("¿Llegas con esa vida?",))
    assert "Esta vez no hagas una pregunta." in question
    reaction = _spontaneous_instruction("REACTION", "Aplicación: chrome.exe", ())
    assert "Puedes mencionar brevemente a qué ha cambiado el usuario." in reaction
    assert "No nombres el juego ni la aplicación." not in reaction
    silence = _spontaneous_instruction("CONVERSATION", "", ())
    assert "Llevas un rato en silencio" in silence
    assert "Saca un tema nuevo" in silence
    assert "No insultes ni critiques todo." in silence


async def test_spontaneous_comment_is_remembered_for_the_next_one() -> None:
    client = FakeLLMClient(["[happy] Ese enemigo no me gusta"])
    bus, _state, manager = await _ready(client)
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        assert manager.request_spontaneous("COMMENT", "sala")
        async with asyncio.timeout(1):
            await done.wait()
        done.clear()
        client.chunks = ["[happy] ¿Llegas con esa vida?"]
        assert manager.request_spontaneous("COMMENT", "sala")
        async with asyncio.timeout(1):
            await done.wait()
        assert "Ese enemigo no me gusta" in client.last_messages[-1].content
        assert "No nombres el juego ni la aplicación." in client.last_messages[-1].content
    finally:
        await manager.close()
        await bus.close()


def test_repeated_ocr_is_dropped_when_the_image_is_sent() -> None:
    summary = "Aplicación: isaac.exe | Ventana: Isaac | Texto: Credit Card gratis"
    assert _support_context(summary, True, "Credit Card gratis") == (
        "Aplicación: isaac.exe | Ventana: Isaac"
    )
    assert _support_context(summary, True, "otra cosa") == summary
    assert _support_context(summary, False, "Credit Card gratis") == summary


async def test_followup_after_comment_sends_image_and_last_remark() -> None:
    client = FakeLLMClient(["[happy] Ese bicho de la esquina"])
    bus, _state, manager = await _ready(client, screen_image=lambda: b"jpeg")
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        assert manager.request_spontaneous("COMMENT", "sala")
        async with asyncio.timeout(1):
            await done.wait()
        done.clear()
        client.chunks = ["[happy] El de la esquina, el amarillo"]
        await bus.publish(UserMessage(source="test", text="Cual?"))
        async with asyncio.timeout(1):
            await done.wait()
        assert client.seen_images[-1] == (b"jpeg",)
        system = client.last_messages[0].content
        assert "Tu último comentario fue: Ese bicho de la esquina" in system
        assert "Cual?" in client.last_messages[-1].content
    finally:
        await manager.close()
        await bus.close()


async def test_image_log_records_skip_reason(caplog) -> None:
    class MissingImage:
        last_age_ms = None
        last_skip_reason = "antigua"

        def __call__(self) -> bytes | None:
            return None

    client = FakeLLMClient(["[happy] Nada"])
    bus, _state, manager = await _ready(client, screen_image=MissingImage())
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        with caplog.at_level("DEBUG"):
            assert manager.request_spontaneous("COMMENT", "sala")
            async with asyncio.timeout(1):
                await done.wait()
        assert "imagen=no motivo=antigua" in caplog.text
    finally:
        await manager.close()
        await bus.close()


async def test_turn_injects_fresh_observation_and_short_tokens() -> None:
    snapshot = ObservationSnapshot(
        application="Discord.exe",
        title="general",
        executable="C:/Apps/Discord.exe",
        pid=4,
        ocr_text="Luis: ya voy",
        summary="Aplicación activa: Discord.exe | Título: general | Texto: Luis: ya voy",
        context=AppContext(
            process="Discord.exe",
            kind="chat",
            sheet="Canal de amigos.",
            attention="Céntrate únicamente en los últimos mensajes del canal.",
        ),
        captured_at=1.0,
    )

    async def refresh() -> ObservationSnapshot:
        return snapshot

    client = FakeLLMClient(["[happy] Luis ya llega"])
    bus, _state, manager = await _ready(client, screen_image=lambda: b"jpeg")
    manager.set_observation(
        refresh_observation=refresh,
        window_reader=None,
        observation_enabled=lambda: True,
        observation_max_tokens=64,
    )
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="qué dicen"))
        async with asyncio.timeout(1):
            await done.wait()
        system = client.last_messages[0].content
        assert "Aplicación activa: Discord.exe | Título: general" in system
        assert "Luis: ya voy" in system
        assert "Canal de amigos." in system
        assert "últimos mensajes" in system
        assert client.last_params is not None
        assert client.last_params.max_tokens == 64
    finally:
        await manager.close()
        await bus.close()


async def test_spontaneous_comment_is_dropped_when_window_changes() -> None:
    snapshot = ObservationSnapshot(
        application="Hades.exe",
        title="Hades",
        executable="C:/Games/Hades.exe",
        pid=10,
        ocr_text="HP 12",
        summary="Aplicación activa: Hades.exe | Título: Hades | Texto: HP 12",
        context=AppContext(
            process="Hades.exe",
            kind="game",
            sheet="",
            attention="Ignora menús estáticos o bordes del HUD.",
        ),
        captured_at=1.0,
    )

    class SwitchingWindows(WindowReader):
        def __init__(self) -> None:
            self.window = WindowInfo("Hades", "C:/Games/Hades.exe", pid=10)

        def read(self) -> WindowInfo:
            return self.window

    windows = SwitchingWindows()

    async def refresh() -> ObservationSnapshot:
        return snapshot

    client = FakeLLMClient(hang=True)
    bus, _state, manager = await _ready(client)
    manager._stale_window_grace_seconds = 0
    manager.set_observation(
        refresh_observation=refresh,
        window_reader=windows,
        observation_enabled=lambda: True,
        observation_max_tokens=64,
    )
    completed: list[AIResponseCompleted] = []
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, AIResponseCompleted)
        completed.append(event)
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        assert manager.request_spontaneous("COMMENT", "sala")
        await client.started.wait()
        windows.window = WindowInfo("YouTube", "C:/Apps/chrome.exe", pid=22)
        async with asyncio.timeout(2):
            await done.wait()
        assert completed[0].cancelled is True
        assert manager.context.messages == ()
        assert manager.speech_allowed() is False
    finally:
        await manager.close()
        await bus.close()


async def test_spontaneous_comment_survives_a_brief_window_change() -> None:
    snapshot = ObservationSnapshot(
        application="PetitPlanet.exe",
        title="Petit Planet",
        executable="C:/Games/PetitPlanet.exe",
        pid=10,
        ocr_text="isla",
        summary="Aplicación activa: PetitPlanet.exe | Título: Petit Planet | Texto: isla",
        context=AppContext(
            process="PetitPlanet.exe",
            kind="game",
            sheet="",
            attention="Ignora menús estáticos o bordes del HUD.",
        ),
        captured_at=1.0,
    )

    class SwitchingWindows(WindowReader):
        def __init__(self) -> None:
            self.window = WindowInfo("Petit Planet", "C:/Games/PetitPlanet.exe", pid=10)

        def read(self) -> WindowInfo:
            return self.window

    windows = SwitchingWindows()

    async def refresh() -> ObservationSnapshot:
        return snapshot

    client = FakeLLMClient(hang=True)
    bus, _state, manager = await _ready(client)
    manager._stale_window_grace_seconds = 1.0
    manager.set_observation(
        refresh_observation=refresh,
        window_reader=windows,
        observation_enabled=lambda: True,
        observation_max_tokens=64,
    )
    try:
        assert manager.request_spontaneous("COMMENT", "isla")
        await client.started.wait()
        windows.window = WindowInfo("Terminal", "C:/Apps/WindowsTerminal.exe", pid=22)
        await asyncio.sleep(0.4)
        windows.window = WindowInfo("Petit Planet", "C:/Games/PetitPlanet.exe", pid=10)
        await asyncio.sleep(0.4)
        assert manager.busy
        assert manager._task is not None and not manager._task.done()
    finally:
        await manager.close()
        await bus.close()


async def test_spontaneous_comment_survives_explorer_during_alt_tab() -> None:
    snapshot = ObservationSnapshot(
        application="PetitPlanet.exe",
        title="Petit Planet",
        executable="C:/Games/PetitPlanet.exe",
        pid=10,
        ocr_text="isla",
        summary="Aplicación activa: PetitPlanet.exe | Título: Petit Planet | Texto: isla",
        context=AppContext(
            process="PetitPlanet.exe",
            kind="game",
            sheet="",
            attention="Ignora menús estáticos o bordes del HUD.",
        ),
        captured_at=1.0,
    )

    class SwitchingWindows(WindowReader):
        def __init__(self) -> None:
            self.window = WindowInfo("Petit Planet", "C:/Games/PetitPlanet.exe", pid=10)

        def read(self) -> WindowInfo:
            return self.window

    windows = SwitchingWindows()

    async def refresh() -> ObservationSnapshot:
        return snapshot

    client = FakeLLMClient(hang=True)
    bus, _state, manager = await _ready(client)
    manager._stale_window_grace_seconds = 0
    manager.set_observation(
        refresh_observation=refresh,
        window_reader=windows,
        observation_enabled=lambda: True,
        observation_max_tokens=64,
    )
    completed: list[AIResponseCompleted] = []
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, AIResponseCompleted)
        completed.append(event)
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        assert manager.request_spontaneous("COMMENT", "isla")
        await client.started.wait()
        windows.window = WindowInfo("", "C:/Windows/explorer.exe", pid=6220)
        await asyncio.sleep(0.6)
        assert manager.busy
        assert manager.speech_allowed()
        assert completed == []
        windows.window = WindowInfo("YouTube", "C:/Apps/chrome.exe", pid=22)
        async with asyncio.timeout(2):
            await done.wait()
        assert completed[0].cancelled is True
        assert manager.speech_allowed() is False
    finally:
        await manager.close()
        await bus.close()


async def test_spontaneous_comment_keeps_going_when_chat_is_focused() -> None:
    snapshot = ObservationSnapshot(
        application="opera.exe",
        title="YouTube",
        executable="C:/Apps/opera.exe",
        pid=10,
        ocr_text="video",
        summary="Aplicación activa: opera.exe | Título: YouTube | Texto: video",
        context=AppContext(
            process="opera.exe",
            kind="other",
            sheet="",
            attention="Céntrate en el contenido principal.",
        ),
        captured_at=1.0,
    )

    class ChatWindows(WindowReader):
        def read(self) -> WindowInfo:
            return WindowInfo("LocalCompanion", "python.exe", pid=os.getpid())

    async def refresh() -> ObservationSnapshot:
        return snapshot

    client = FakeLLMClient(["[happy] Ese vídeo está fuerte"])
    bus, _state, manager = await _ready(client)
    manager.set_observation(
        refresh_observation=refresh,
        window_reader=ChatWindows(),
        observation_enabled=lambda: True,
        observation_max_tokens=64,
    )
    completed: list[AIResponseCompleted] = []
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, AIResponseCompleted)
        completed.append(event)
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        assert manager.request_spontaneous("COMMENT", "sala")
        async with asyncio.timeout(2):
            await done.wait()
        assert completed[0].cancelled is False
        assert completed[0].text == "Ese vídeo está fuerte"
        assert manager.context.messages[-1].content == "Ese vídeo está fuerte"
    finally:
        await manager.close()
        await bus.close()


async def test_speech_guard_ends_when_spontaneous_turn_finishes() -> None:
    snapshot = ObservationSnapshot(
        application="Hades.exe",
        title="Hades",
        executable="C:/Games/Hades.exe",
        pid=10,
        ocr_text="HP 12",
        summary="Aplicación activa: Hades.exe | Título: Hades | Texto: HP 12",
        context=AppContext(
            process="Hades.exe",
            kind="game",
            sheet="",
            attention="Ignora menús estáticos o bordes del HUD.",
        ),
        captured_at=1.0,
    )

    class SwitchingWindows(WindowReader):
        def __init__(self) -> None:
            self.window = WindowInfo("Hades", "C:/Games/Hades.exe", pid=10)

        def read(self) -> WindowInfo:
            return self.window

    windows = SwitchingWindows()

    async def refresh() -> ObservationSnapshot:
        return snapshot

    client = FakeLLMClient(["[happy] Esa sala pica"])
    bus, _state, manager = await _ready(client)
    manager.set_observation(
        refresh_observation=refresh,
        window_reader=windows,
        observation_enabled=lambda: True,
        observation_max_tokens=64,
    )
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        assert manager.request_spontaneous("COMMENT", "sala")
        async with asyncio.timeout(2):
            await done.wait()
        windows.window = WindowInfo("YouTube", "C:/Apps/chrome.exe", pid=22)
        assert manager.speech_allowed()
    finally:
        await manager.close()
        await bus.close()


async def test_desktop_message_keeps_default_origin_on_the_reply() -> None:
    client = FakeLLMClient(["[happy] Hola"])
    bus, _state, manager = await _ready(client)
    completed: list[AIResponseCompleted] = []
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, AIResponseCompleted)
        completed.append(event)
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await done.wait()
        assert completed[0].platform == "desktop"
        assert completed[0].user_id == "local"
        assert completed[0].channel_id == "desktop"
    finally:
        await manager.close()
        await bus.close()


async def test_reply_keeps_the_origin_of_the_incoming_message() -> None:
    client = FakeLLMClient(["[happy] Aquí"])
    bus, _state, manager = await _ready(client)
    completed: list[AIResponseCompleted] = []
    deltas: list[str] = []
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, AIResponseCompleted)
        completed.append(event)
        done.set()

    async def on_delta(event: BaseEvent) -> None:
        deltas.append(getattr(event, "channel_id", ""))

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    bus.subscribe(EventType.AI_RESPONSE_DELTA, on_delta)
    try:
        await bus.publish(
            UserMessage(
                source="test",
                text="hola",
                platform="discord",
                user_id="user_1",
                channel_id="channel_9",
                message_type="text",
            )
        )
        async with asyncio.timeout(1):
            await done.wait()
        assert completed[0].platform == "discord"
        assert completed[0].user_id == "user_1"
        assert completed[0].channel_id == "channel_9"
        assert deltas
        assert set(deltas) == {"channel_9"}
    finally:
        await manager.close()
        await bus.close()


async def test_voice_message_type_adds_the_spoken_note() -> None:
    client = FakeLLMClient(["[happy] Vale"])
    bus, _state, manager = await _ready(client)
    done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(UserMessage(source="test", text="qué jugada", message_type="voice"))
        async with asyncio.timeout(1):
            await done.wait()
        system = client.last_messages[0].content
        assert "habla en voz alta" in system
    finally:
        await manager.close()
        await bus.close()


def test_conversation_manager_does_not_import_perception() -> None:
    import ast
    from pathlib import Path

    source = (
        Path(__file__).resolve().parents[2] / "src/localcompanion/ai/conversation_manager.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
        elif isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
    assert not any(name.startswith("localcompanion.perception") for name in imported)


async def test_llm_disconnect_mid_turn_keeps_pending_message() -> None:
    client = FakeLLMClient(["[happy] a medias", " no llega"])
    client.error_after_chunk = unavailable()
    bus, state, manager = await _ready(client)
    failed = asyncio.Event()

    async def on_error(event: BaseEvent) -> None:
        failed.set()

    bus.subscribe(EventType.ERROR_OCCURRED, on_error)
    try:
        await bus.publish(UserMessage(source="test", text="hola"))
        async with asyncio.timeout(1):
            await failed.wait()
        assert manager.pending_text == "hola"
        assert state.state is AppState.IDLE
        assert client.calls == 1
    finally:
        await manager.close()
        await bus.close()


async def test_desktop_message_waits_while_discord_turn_runs() -> None:
    client = FakeLLMClient(hang=True)
    bus, _state, manager = await _ready(client)
    completed: list[AIResponseCompleted] = []
    desktop_done = asyncio.Event()

    async def on_done(event: BaseEvent) -> None:
        assert isinstance(event, AIResponseCompleted)
        completed.append(event)
        if event.platform == "desktop" and not event.cancelled:
            desktop_done.set()

    bus.subscribe(EventType.AI_RESPONSE_COMPLETED, on_done)
    try:
        await bus.publish(
            UserMessage(
                source="discord",
                text="hola discord",
                platform="discord",
                user_id="42",
                channel_id="100",
            )
        )
        await client.started.wait()
        await bus.publish(UserMessage(source="test", text="hola escritorio"))
        client.hang = False
        client.chunks = ["[happy] Aquí"]
        await manager.cancel()
        async with asyncio.timeout(1):
            await desktop_done.wait()
        platforms = [item.platform for item in completed if not item.cancelled]
        assert "desktop" in platforms
        assert any(item.content == "hola escritorio" for item in manager.context.messages)
    finally:
        await manager.close()
        await bus.close()


def test_restore_messages_skips_empty() -> None:
    manager = ConversationManager(
        EventBus(),
        StateManager(EventBus()),
        FakeLLMClient(),
        LLMSettings(),
        recent_message_limit=20,
    )
    manager.restore_messages([("user", "hola"), ("assistant", "  "), ("assistant", "hey")])
    assert [item.content for item in manager.context.messages] == ["hola", "hey"]
