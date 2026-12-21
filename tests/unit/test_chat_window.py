"""Prueba de humo de la ventana de chat."""

from __future__ import annotations

import asyncio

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
    window = ChatWindow(bridge, on_cancel=lambda: None, on_retry=lambda: None)
    qtbot.addWidget(window)
    window.input.setText("hola")
    window.send_button.click()
    try:
        async with asyncio.timeout(1):
            await done.wait()
        assert received == ["hola"]
    finally:
        window.close()
        await bus.close()
