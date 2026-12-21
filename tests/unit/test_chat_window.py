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
    received: list[str] = []
    done = asyncio.Event()

    async def handler(event: BaseEvent) -> None:
        assert isinstance(event, UserMessage)
        received.append(event.text)
        done.set()

    bus.subscribe(EventType.USER_MESSAGE, handler)
    bridge = QtBridge(bus)
    bridge.attach()
    closed = {"done": False}

    def shutdown() -> None:
        closed["done"] = True

    window = ChatWindow(
        bridge,
        on_cancel=lambda: None,
        on_retry=lambda: None,
        on_shutdown_all=shutdown,
        on_listen_mode=lambda _continuous: None,
        on_talk_press=lambda: None,
    )
    qtbot.addWidget(window)
    window.shutdown_button.click()
    assert closed["done"] is True
    window.input.setText("hola")
    window.send_button.click()
    try:
        async with asyncio.timeout(1):
            await done.wait()
        assert received == ["hola"]
        window._show_user("hola")
        window._start_assistant()
        text = window.history.toPlainText()
        assert re.search(r"\[\d{2}:\d{2}:\d{2}\] Tú: hola", text)
        assert re.search(r"\[\d{2}:\d{2}:\d{2}\] LocalCompanion: ", text)
        window.continuous_box.setChecked(True)
        assert window.talk_button.isEnabled() is False
        assert window.listen_label.text() == "Micrófono: escucha continua"
    finally:
        window.close()
        await bus.close()
