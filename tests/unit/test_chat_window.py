"""Prueba de humo de la ventana de chat."""

from __future__ import annotations

import asyncio
import re

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import BaseEvent, EventType, UserMessage
from localcompanion.ui.main_window import ChatWindow
from localcompanion.ui.qt_bridge import QtBridge


async def test_send_publishes_user_message(qtbot) -> None:
    bus = EventBus()
    bus.start()
    received: list[UserMessage] = []
    done = asyncio.Event()

    async def handler(event: BaseEvent) -> None:
        assert isinstance(event, UserMessage)
        received.append(event)
        done.set()

    bus.subscribe(EventType.USER_MESSAGE, handler)
    bridge = QtBridge(bus)
    bridge.attach()
    closed = {"done": False}
    chosen: list[str] = []

    def shutdown() -> None:
        closed["done"] = True

    window = ChatWindow(
        bridge,
        on_cancel=lambda: None,
        on_retry=lambda: None,
        on_shutdown_all=shutdown,
        on_listen_mode=lambda _continuous: None,
        on_talk_press=lambda: None,
        on_model_change=chosen.append,
    )
    qtbot.addWidget(window)
    window.shutdown_button.click()
    assert closed["done"] is True
    window.input.setText("hola")
    window.send_button.click()
    try:
        async with asyncio.timeout(1):
            await done.wait()
        assert received[0].text == "hola"
        assert received[0].platform == "desktop"
        assert received[0].channel_id == "desktop"
        assert received[0].message_type == "text"
        window._show_user("hola")
        window._start_assistant()
        text = window.history.toPlainText()
        assert re.search(r"\[\d{2}:\d{2}:\d{2}\] Tú: hola", text)
        assert re.search(r"\[\d{2}:\d{2}:\d{2}\] LocalCompanion: ", text)
        window.continuous_box.setChecked(True)
        assert window.talk_button.isEnabled() is False
        assert window.listen_label.text() == "Micrófono: escucha continua"
        window.set_model_options(
            [("q4", "Q4_0", True), ("q6", "Q6_K", False), ("q8", "Q8_0", True)],
            "q4",
        )
        window.model_box.setCurrentIndex(window.model_box.findData("q8"))
        assert chosen == ["q8"]
        q6 = window.model_box.model().item(window.model_box.findData("q6"))
        assert q6 is not None
        assert q6.isEnabled() is False
    finally:
        window.close()
        await bus.close()
