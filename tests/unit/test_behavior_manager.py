"""Pruebas de las reglas de iniciativa."""

from __future__ import annotations

import asyncio

from localcompanion.behavior.behavior_manager import BehaviorManager
from localcompanion.core.config import BehaviorSettings
from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    ApplicationChanged,
    AutonomousActionApproved,
    AutonomousActionRejected,
    BaseEvent,
    EventType,
    ScreenAnalysisCompleted,
    UserMessage,
)
from localcompanion.core.state_manager import AppState, StateManager


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeConversation:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.cancelled = 0

    def request_spontaneous(self, kind: str, context: str) -> bool:
        self.calls.append((kind, context))
        return True

    async def cancel_spontaneous(self) -> None:
        self.cancelled += 1


async def _ready(
    *,
    enabled: bool = True,
    observation: bool = True,
    settings: BehaviorSettings | None = None,
):
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    clock = FakeClock()
    conversation = FakeConversation()
    chosen = settings or BehaviorSettings(
        autonomous_actions_enabled=enabled,
        global_cooldown_seconds=90,
        max_spontaneous_actions_per_hour=8,
        event_cooldown_seconds=600,
        user_activity_grace_seconds=20,
        min_summary_change=0.3,
        periodic_comment_seconds=0,
        idle_initiative_seconds=0,
    )
    manager = BehaviorManager(
        bus,
        state,
        chosen,
        initiative_enabled=enabled,
        unanswered_mode=chosen.unanswered_mode,
        observation_enabled=lambda: observation,
        request_comment=conversation.request_spontaneous,
        cancel_comment=conversation.cancel_spontaneous,
        clock=clock,
    )
    manager.start()
    approved: list[AutonomousActionApproved] = []
    rejected: list[AutonomousActionRejected] = []

    async def on_approved(event: BaseEvent) -> None:
        assert isinstance(event, AutonomousActionApproved)
        approved.append(event)

    async def on_rejected(event: BaseEvent) -> None:
        assert isinstance(event, AutonomousActionRejected)
        rejected.append(event)

    bus.subscribe(EventType.AUTONOMOUS_ACTION_APPROVED, on_approved)
    bus.subscribe(EventType.AUTONOMOUS_ACTION_REJECTED, on_rejected)
    return bus, state, manager, conversation, clock, approved, rejected


async def _settle() -> None:
    await asyncio.sleep(0.05)


async def _screen(bus: EventBus, summary: str, application: str = "code.exe") -> None:
    await bus.publish(
        ScreenAnalysisCompleted(
            source="test",
            summary=summary,
            application=application,
            title="Editor",
        )
    )
    await _settle()


async def test_disabled_initiative_does_not_comment() -> None:
    bus, _state, manager, conversation, _clock, approved, rejected = await _ready(enabled=False)
    try:
        await _screen(bus, "Aplicación: code.exe | Texto: hola mundo nuevo")
        assert conversation.calls == []
        assert approved == []
        assert rejected and rejected[0].reason == "iniciativa_desactivada"
    finally:
        manager.close()
        await bus.close()


async def test_minor_summary_change_is_ignored() -> None:
    bus, _state, manager, conversation, clock, approved, _rejected = await _ready()
    try:
        await _screen(bus, "Aplicación: code.exe | Texto: el usuario escribe codigo python")
        assert len(conversation.calls) == 1
        clock.advance(120)
        await _screen(bus, "Aplicación: code.exe | Texto: el usuario escribe codigo python ahora")
        assert len(conversation.calls) == 1
        assert len(approved) == 1
    finally:
        manager.close()
        await bus.close()


async def test_global_and_event_cooldowns() -> None:
    settings = BehaviorSettings(
        global_cooldown_seconds=90,
        event_cooldown_seconds=600,
        user_activity_grace_seconds=0,
        min_summary_change=0.3,
        max_spontaneous_actions_per_hour=8,
        idle_initiative_seconds=0,
    )
    bus, _state, manager, conversation, clock, _approved, rejected = await _ready(settings=settings)
    try:
        await bus.publish(ApplicationChanged(source="test", application="code.exe", title="Editor"))
        await _screen(bus, "Aplicación: code.exe | Texto: primera pantalla distinta")
        assert conversation.calls[0][0] == "REACTION"
        await bus.publish(ApplicationChanged(source="test", application="code.exe", title="Editor"))
        await _screen(bus, "Aplicación: code.exe | Texto: otra pantalla completamente nueva aqui")
        assert rejected[-1].reason == "cooldown_global"
        clock.advance(100)
        await bus.publish(ApplicationChanged(source="test", application="code.exe", title="Editor"))
        await _screen(bus, "Aplicación: code.exe | Texto: tercera pantalla totalmente diferente")
        assert rejected[-1].reason == "cooldown_evento"
        assert len(conversation.calls) == 1
    finally:
        manager.close()
        await bus.close()


async def test_hourly_limit() -> None:
    settings = BehaviorSettings(
        global_cooldown_seconds=0,
        event_cooldown_seconds=0,
        user_activity_grace_seconds=0,
        min_summary_change=0.1,
        max_spontaneous_actions_per_hour=1,
        idle_initiative_seconds=0,
    )
    bus, _state, manager, conversation, clock, _approved, rejected = await _ready(settings=settings)
    try:
        await _screen(bus, "texto uno completamente distinto alpha")
        clock.advance(1)
        await _screen(bus, "texto dos completamente distinto beta gamma")
        assert len(conversation.calls) == 1
        assert rejected[-1].reason == "limite_horario"
    finally:
        manager.close()
        await bus.close()


async def test_hourly_limit_zero_does_not_block() -> None:
    settings = BehaviorSettings(
        global_cooldown_seconds=0,
        event_cooldown_seconds=0,
        user_activity_grace_seconds=0,
        min_summary_change=0.1,
        max_spontaneous_actions_per_hour=0,
        idle_initiative_seconds=0,
    )
    bus, _state, manager, conversation, clock, _approved, rejected = await _ready(settings=settings)
    try:
        for index in range(4):
            await _screen(bus, f"texto completamente distinto numero {index} alpha beta")
            clock.advance(1)
        assert len(conversation.calls) == 4
        assert all(item.reason != "limite_horario" for item in rejected)
    finally:
        manager.close()
        await bus.close()


async def test_user_activity_and_non_idle_block() -> None:
    settings = BehaviorSettings(
        global_cooldown_seconds=0,
        event_cooldown_seconds=0,
        user_activity_grace_seconds=20,
        min_summary_change=0.1,
        idle_initiative_seconds=0,
    )
    bus, state, manager, conversation, clock, _approved, rejected = await _ready(settings=settings)
    try:
        manager.note_user_activity()
        await _screen(bus, "pantalla nueva con mucho texto diferente")
        assert rejected[-1].reason == "usuario_activo"
        clock.advance(30)
        await state.set_state(AppState.THINKING)
        await _screen(bus, "otra pantalla nueva con palabras distintas xyz")
        assert rejected[-1].reason == "estado_no_idle"
        assert conversation.calls == []
    finally:
        manager.close()
        await bus.close()


async def test_periodic_comment_passes_with_a_small_summary_change() -> None:
    settings = BehaviorSettings(
        global_cooldown_seconds=0,
        event_cooldown_seconds=0,
        user_activity_grace_seconds=0,
        min_summary_change=0.3,
        max_spontaneous_actions_per_hour=40,
        periodic_comment_seconds=60,
        idle_initiative_seconds=0,
        max_unanswered_initiatives=8,
    )
    bus, _state, manager, conversation, clock, approved, _rejected = await _ready(settings=settings)
    summary = "Aplicación: isaac.exe | Texto: the binding of isaac"
    try:
        await _screen(bus, summary, application="isaac.exe")
        assert len(conversation.calls) == 1
        clock.advance(30)
        await _screen(bus, summary + " ahora", application="isaac.exe")
        assert len(conversation.calls) == 1
        clock.advance(30)
        await _screen(bus, summary + " otra vez", application="isaac.exe")
        assert len(conversation.calls) == 2
        assert conversation.calls[1][0] == "COMMENT"
        assert len(approved) == 2
    finally:
        manager.close()
        await bus.close()


async def test_periodic_comment_still_respects_global_cooldown() -> None:
    settings = BehaviorSettings(
        global_cooldown_seconds=90,
        event_cooldown_seconds=0,
        user_activity_grace_seconds=0,
        min_summary_change=0.3,
        max_spontaneous_actions_per_hour=40,
        periodic_comment_seconds=60,
        idle_initiative_seconds=0,
    )
    bus, _state, manager, conversation, clock, _approved, rejected = await _ready(settings=settings)
    summary = "Aplicación: isaac.exe | Texto: sala"
    try:
        await _screen(bus, summary, application="isaac.exe")
        clock.advance(60)
        await _screen(bus, summary + " siguiente", application="isaac.exe")
        assert len(conversation.calls) == 1
        assert rejected[-1].reason == "cooldown_global"
    finally:
        manager.close()
        await bus.close()


async def test_user_message_cancels_spontaneous_comment() -> None:
    bus, _state, manager, conversation, _clock, approved, _rejected = await _ready()
    try:
        await _screen(bus, "Aplicación: chrome.exe | Texto: articulo largo sobre astronomia")
        assert approved
        await bus.publish(UserMessage(source="test", text="espera"))
        await _settle()
        assert conversation.cancelled == 1
    finally:
        manager.close()
        await bus.close()


async def test_idle_timer_comments_screen_or_starts_a_topic() -> None:
    settings = BehaviorSettings(
        global_cooldown_seconds=90,
        event_cooldown_seconds=600,
        user_activity_grace_seconds=0,
        idle_initiative_seconds=25,
        max_unanswered_initiatives=2,
        max_spontaneous_actions_per_hour=8,
    )
    bus, _state, manager, conversation, clock, approved, rejected = await _ready(
        settings=settings,
        observation=True,
    )
    try:
        manager._last_summary = "sala actual"
        clock.advance(25)
        await manager.check_idle()
        await _settle()
        assert conversation.calls == [("COMMENT", "sala actual")]
        assert approved
        clock.advance(25)
        await manager.check_idle()
        await _settle()
        assert len(conversation.calls) == 2
        clock.advance(25)
        await manager.check_idle()
        await _settle()
        assert len(conversation.calls) == 2
        assert all(item.reason != "sin_respuesta" for item in rejected)
        clock.advance(25)
        await manager.check_idle()
        await _settle()
        assert len(conversation.calls) == 3
    finally:
        manager.close()
        await bus.close()

    bus, _state, manager, conversation, clock, approved, _rejected = await _ready(
        settings=settings,
        observation=False,
    )
    try:
        clock.advance(25)
        await manager.check_idle()
        await _settle()
        assert conversation.calls == [("CONVERSATION", "")]
        assert approved
    finally:
        manager.close()
        await bus.close()


async def test_user_reply_resets_unanswered_initiatives() -> None:
    settings = BehaviorSettings(
        user_activity_grace_seconds=0,
        idle_initiative_seconds=25,
        max_unanswered_initiatives=1,
        global_cooldown_seconds=0,
        max_spontaneous_actions_per_hour=8,
    )
    bus, _state, manager, conversation, clock, _approved, rejected = await _ready(settings=settings)
    try:
        clock.advance(25)
        await manager.check_idle()
        await _settle()
        assert len(conversation.calls) == 1
        await bus.publish(UserMessage(source="test", text="sigo aquí"))
        await _settle()
        clock.advance(25)
        await manager.check_idle()
        await _settle()
        assert len(conversation.calls) == 2
        assert all(item.reason != "sin_respuesta" for item in rejected)
    finally:
        manager.close()
        await bus.close()


def _backoff_settings(*, mode: str = "backoff") -> BehaviorSettings:
    return BehaviorSettings(
        user_activity_grace_seconds=0,
        idle_initiative_seconds=25,
        max_unanswered_initiatives=2,
        global_cooldown_seconds=0,
        event_cooldown_seconds=0,
        max_spontaneous_actions_per_hour=40,
        unanswered_mode=mode,
        max_idle_backoff_seconds=300,
        periodic_comment_seconds=0,
        min_summary_change=0.3,
    )


async def test_backoff_spaces_unanswered_comments() -> None:
    bus, _state, manager, conversation, clock, _approved, rejected = await _ready(
        settings=_backoff_settings()
    )
    try:
        manager._last_summary = "sala"
        for _ in range(2):
            clock.advance(25)
            await manager.check_idle()
            await _settle()
        assert len(conversation.calls) == 2
        clock.advance(25)
        await manager.check_idle()
        await _settle()
        assert len(conversation.calls) == 2
        await _screen(bus, "Aplicación: code.exe | Texto: un cambio muy distinto en la sala")
        assert len(conversation.calls) == 2
        assert rejected[-1].reason == "espaciado"
        clock.advance(25)
        await manager.check_idle()
        await _settle()
        assert len(conversation.calls) == 3
        clock.advance(50)
        await manager.check_idle()
        await _settle()
        assert len(conversation.calls) == 3
        clock.advance(50)
        await manager.check_idle()
        await _settle()
        assert len(conversation.calls) == 4
    finally:
        manager.close()
        await bus.close()


async def test_steady_keeps_the_same_interval() -> None:
    bus, _state, manager, conversation, clock, _approved, _rejected = await _ready(
        settings=_backoff_settings(mode="steady")
    )
    try:
        manager._last_summary = "sala"
        for expected in range(1, 5):
            clock.advance(25)
            await manager.check_idle()
            await _settle()
            assert len(conversation.calls) == expected
    finally:
        manager.close()
        await bus.close()


async def test_reaction_resets_backoff() -> None:
    bus, _state, manager, conversation, clock, _approved, _rejected = await _ready(
        settings=_backoff_settings()
    )
    try:
        manager._last_summary = "sala"
        for _ in range(2):
            clock.advance(25)
            await manager.check_idle()
            await _settle()
        assert len(conversation.calls) == 2
        clock.advance(25)
        await bus.publish(
            ApplicationChanged(source="test", application="chrome.exe", title="Vídeo")
        )
        await _screen(
            bus,
            "Aplicación: chrome.exe | Texto: un vídeo nuevo",
            application="chrome.exe",
        )
        assert conversation.calls[-1][0] == "REACTION"
        clock.advance(25)
        await manager.check_idle()
        await _settle()
        assert conversation.calls[-1][0] == "COMMENT"
        assert len(conversation.calls) == 4
    finally:
        manager.close()
        await bus.close()


async def test_reply_resets_backoff() -> None:
    bus, _state, manager, conversation, clock, _approved, _rejected = await _ready(
        settings=_backoff_settings()
    )
    try:
        manager._last_summary = "sala"
        for _ in range(2):
            clock.advance(25)
            await manager.check_idle()
            await _settle()
        await bus.publish(UserMessage(source="test", text="sigo aquí"))
        await _settle()
        clock.advance(25)
        await manager.check_idle()
        await _settle()
        assert len(conversation.calls) == 3
    finally:
        manager.close()
        await bus.close()


async def test_spontaneous_comment_waits_while_gpu_is_busy() -> None:
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    conversation = FakeConversation()
    manager = BehaviorManager(
        bus,
        state,
        BehaviorSettings(
            autonomous_actions_enabled=True,
            global_cooldown_seconds=0,
            event_cooldown_seconds=0,
            user_activity_grace_seconds=0,
            periodic_comment_seconds=0,
            idle_initiative_seconds=0,
        ),
        initiative_enabled=True,
        observation_enabled=lambda: True,
        request_comment=conversation.request_spontaneous,
        cancel_comment=conversation.cancel_spontaneous,
        defer_spontaneous=lambda: True,
    )
    manager.start()
    rejected: list[AutonomousActionRejected] = []

    async def on_rejected(event: BaseEvent) -> None:
        assert isinstance(event, AutonomousActionRejected)
        rejected.append(event)

    bus.subscribe(EventType.AUTONOMOUS_ACTION_REJECTED, on_rejected)
    try:
        await _screen(bus, "Aplicación: PetitPlanet.exe | Texto: partida", "PetitPlanet.exe")
        assert conversation.calls == []
        assert rejected and rejected[0].reason == "gpu_ocupada"
    finally:
        manager.close()
        await bus.close()
