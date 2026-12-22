"""Punto de entrada de LocalCompanion."""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys

import qasync
from PySide6.QtWidgets import QApplication, QMessageBox

from localcompanion.avatar.avatar_window import AvatarWindow
from localcompanion.avatar.expression_manager import ExpressionManager
from localcompanion.behavior.behavior_state import load_behavior_state, save_behavior_state
from localcompanion.core.application import Application
from localcompanion.core.launch_session import load_launch_session
from localcompanion.core.paths import prepare_runtime, writable_root
from localcompanion.perception.perception_state import (
    load_perception_state,
    save_perception_state,
)
from localcompanion.ui.first_run_dialog import show_first_run
from localcompanion.ui.main_window import ChatWindow
from localcompanion.ui.memory_dialog import MemoryDialog
from localcompanion.ui.observation_dialog import ObservationDialog
from localcompanion.ui.qt_bridge import QtBridge
from localcompanion.ui.voice_settings import VoiceSettingsDialog
from localcompanion.voice.voice_state import load_voice_state, save_voice_state


async def _run(qt_app: QApplication) -> None:
    companion = Application()
    await companion.start()
    if companion.bus is None or companion.conversation is None:
        raise RuntimeError("La aplicación no arrancó la conversación")

    bridge = QtBridge(companion.bus)
    bridge.attach()
    conversation = companion.conversation

    def cancel() -> None:
        asyncio.create_task(conversation.cancel(), name="ui-cancel")

    def retry() -> None:
        asyncio.create_task(conversation.retry(), name="ui-retry")

    avatar: AvatarWindow | None = None
    settings = companion.settings
    if settings is not None and settings.avatar.enabled:
        expressions = ExpressionManager(settings.avatar.expressions_dir, settings.avatar.size_px)
        avatar = AvatarWindow(settings.avatar, expressions)
        bridge.avatar_expression_changed.connect(avatar.apply_expression)
        avatar.show()

    def toggle_avatar() -> None:
        if avatar is None:
            return
        avatar.setVisible(not avatar.isVisible())

    def open_voice() -> None:
        dialog = VoiceSettingsDialog(companion, window)
        dialog.exec()

    def set_mute(muted: bool) -> None:
        if companion.voice is None:
            return
        companion.voice.muted = muted
        if muted:
            asyncio.create_task(companion.voice.cancel(reason="mute"), name="voice-mute")
        current = load_voice_state()
        update: dict[str, object] = {"muted": muted}
        if companion.settings is not None and "input_device" not in current.model_fields_set:
            update["input_device"] = companion.settings.stt.input_device
        save_voice_state(current.model_copy(update=update))

    model_notice_shown = False

    def talk_press() -> None:
        if companion.speech is not None:
            asyncio.create_task(companion.speech.press(), name="speech-press")

    def talk_release() -> None:
        if companion.speech is not None:
            asyncio.create_task(companion.speech.release(), name="speech-release")

    def mic_toggle(enabled: bool) -> None:
        nonlocal model_notice_shown
        if companion.speech is None:
            return
        if enabled and not model_notice_shown:
            model_notice_shown = True
            QMessageBox.information(
                window,
                "Micrófono",
                "La primera vez se descargará el modelo de transcripción a models/stt.",
            )

        async def apply() -> None:
            if enabled:
                try:
                    await companion.speech.prepare_model()
                except Exception:
                    logging.getLogger(__name__).exception("No se pudo preparar el modelo STT")
                    window.mic_box.setChecked(False)
                    return
                notice = companion.speech.stt_notice
                if notice:
                    window.history.append(notice)
            await companion.speech.set_enabled(enabled)

        asyncio.create_task(apply(), name="speech-mic")

    def listen_mode(continuous: bool) -> None:
        if companion.speech is None:
            return
        mode = "continuous" if continuous else "push_to_talk"
        current = load_voice_state()
        save_voice_state(current.model_copy(update={"listen_mode": mode}))

        async def apply() -> None:
            await companion.speech.set_listen_mode(mode)

        asyncio.create_task(apply(), name="speech-listen-mode")

    def headphones_mode(enabled: bool) -> None:
        if companion.speech is None:
            return
        companion.speech.set_headphones_mode(enabled)
        current = load_voice_state()
        save_voice_state(current.model_copy(update={"headphones_mode": enabled}))

    def observe_toggle(enabled: bool) -> None:
        if companion.screen_watcher is None:
            return
        companion.screen_watcher.enabled = enabled
        current = load_perception_state()
        save_perception_state(current.model_copy(update={"screen_observation_enabled": enabled}))

    def open_observation() -> None:
        ObservationDialog(companion, window).exec()

    def open_memory() -> None:
        if companion.memory is not None:
            MemoryDialog(companion.memory, window).exec()

    def initiative_toggle(enabled: bool) -> None:
        if companion.behavior is None:
            return
        companion.behavior.set_initiative(enabled)
        current = load_behavior_state()
        save_behavior_state(current.model_copy(update={"initiative_enabled": enabled}))

    def typing() -> None:
        if companion.behavior is not None:
            companion.behavior.note_user_activity()

    def shutdown_all() -> None:
        answer = QMessageBox.question(
            window,
            "Apagar todo",
            "Se cerrará LocalCompanion y las terminales del modelo y de la aplicación.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        session = load_launch_session()
        script = writable_root() / "scripts" / "stop-all.ps1"
        if session is not None and script.is_file():
            subprocess.Popen(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script),
                    "-AppPid",
                    str(os.getpid()),
                ],
                cwd=writable_root(),
                creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                close_fds=True,
            )
        companion.request_stop()

    window = ChatWindow(
        bridge,
        on_cancel=cancel,
        on_retry=retry,
        on_toggle_avatar=toggle_avatar if avatar is not None else None,
        on_close=companion.request_stop,
        on_voice_settings=open_voice,
        on_mute=set_mute,
        on_talk_press=talk_press,
        on_talk_release=talk_release,
        on_mic_toggle=mic_toggle,
        on_listen_mode=listen_mode,
        on_headphones=headphones_mode,
        on_observation_toggle=observe_toggle,
        on_observation_settings=open_observation,
        on_memory=open_memory,
        on_initiative_toggle=initiative_toggle,
        on_typing=typing,
        on_shutdown_all=shutdown_all,
    )
    if companion.settings is not None and not companion.settings.stt.review_before_send:
        bridge.speech_transcribed.disconnect(window.show_transcript)
    if companion.voice is not None:
        window.mute_box.setChecked(companion.voice.muted)
    if companion.settings is not None:
        window.set_listen_mode(companion.settings.stt.listen_mode == "continuous")
        window.set_headphones_mode(companion.settings.stt.headphones_mode)
    if companion.screen_watcher is not None:
        window.observe_box.setChecked(companion.screen_watcher.enabled)
    if companion.behavior is not None:
        window.initiative_box.setChecked(companion.behavior.initiative_enabled)
    window.show()
    await show_first_run(companion, window)
    for notice in companion.startup_notices:
        window.history.append(notice)
    qt_app.aboutToQuit.connect(companion.request_stop)
    try:
        await companion.wait_until_stopped()
    finally:
        window.close()
        if avatar is not None:
            avatar.close()
        await companion.shutdown()


def main() -> None:
    prepare_runtime()
    qt_app = QApplication(sys.argv)
    loop = qasync.QEventLoop(qt_app)
    asyncio.set_event_loop(loop)
    try:
        with loop:
            loop.run_until_complete(_run(qt_app))
    except KeyboardInterrupt:
        logging.getLogger(__name__).info("Interrupción de teclado; cierre solicitado")


if __name__ == "__main__":
    main()
