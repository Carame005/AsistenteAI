"""Punto de entrada de LocalCompanion."""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
from collections.abc import Callable, Coroutine

import qasync
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from localcompanion.ai.llm_server import ModelSwitchError, port_from_base_url, restart_server
from localcompanion.ai.model_choice import (
    MODEL_OPTIONS,
    installed_quants,
    model_path,
    preferred_quant,
    save_choice,
)
from localcompanion.avatar.avatar_window import AvatarWindow
from localcompanion.avatar.expression_manager import ExpressionManager
from localcompanion.behavior.behavior_state import load_behavior_state, save_behavior_state
from localcompanion.core.application import Application
from localcompanion.core.launch_session import SESSION_PATH, load_launch_session
from localcompanion.core.paths import prepare_runtime, writable_root
from localcompanion.integrations.discord_state import DiscordState, save_discord_state
from localcompanion.perception.perception_state import (
    load_perception_state,
    save_perception_state,
)
from localcompanion.ui.discord_dialog import DiscordDialog
from localcompanion.ui.first_run_dialog import show_first_run
from localcompanion.ui.main_window import ChatWindow
from localcompanion.ui.memory_dialog import MemoryDialog
from localcompanion.ui.observation_dialog import ObservationDialog
from localcompanion.ui.qt_bridge import QtBridge
from localcompanion.ui.voice_settings import VoiceSettingsDialog
from localcompanion.voice.voice_state import load_voice_state, save_voice_state

logger = logging.getLogger(__name__)


class _UiTasks:
    """Lanza corrutinas fuera del callback de Qt y conserva la referencia."""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task[None]] = set()

    def spawn(self, factory: Callable[[], Coroutine[object, object, None]], name: str) -> None:
        loop = asyncio.get_running_loop()
        loop.call_soon(self._start, factory, name)

    def _start(self, factory: Callable[[], Coroutine[object, object, None]], name: str) -> None:
        task = asyncio.create_task(factory(), name=name)
        self._tasks.add(task)
        task.add_done_callback(self._finished)

    def _finished(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.error("La tarea %s falló", task.get_name(), exc_info=exc)

    async def aclose(self) -> None:
        await asyncio.sleep(0)
        pending = [task for task in self._tasks if not task.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._tasks.clear()


async def close_session(
    companion: Application,
    window: QWidget,
    avatar: QWidget | None,
    tasks: _UiTasks,
) -> None:
    """Apaga asyncio y después cierra las ventanas, sin dejar que Qt pare el bucle."""
    try:
        await companion.wait_until_stopped()
    finally:
        await companion.shutdown()
        await tasks.aclose()
        window.close()
        if avatar is not None:
            avatar.close()


async def _run(qt_app: QApplication) -> None:
    companion = Application()
    await companion.start()
    if companion.bus is None or companion.conversation is None:
        raise RuntimeError("La aplicación no arrancó la conversación")

    tasks = _UiTasks()
    bridge = QtBridge(companion.bus)
    bridge.attach()
    conversation = companion.conversation

    def cancel() -> None:
        tasks.spawn(conversation.cancel, "ui-cancel")

    def retry() -> None:
        tasks.spawn(conversation.retry, "ui-retry")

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
            tasks.spawn(lambda: companion.voice.cancel(reason="mute"), "voice-mute")
        current = load_voice_state()
        update: dict[str, object] = {"muted": muted}
        if companion.settings is not None and "input_device" not in current.model_fields_set:
            update["input_device"] = companion.settings.stt.input_device
        save_voice_state(current.model_copy(update=update))

    model_notice_shown = False

    def talk_press() -> None:
        if companion.speech is not None:
            tasks.spawn(companion.speech.press, "speech-press")

    def talk_release() -> None:
        if companion.speech is not None:
            tasks.spawn(companion.speech.release, "speech-release")

    def mic_toggle(enabled: bool) -> None:
        nonlocal model_notice_shown
        if companion.speech is None:
            return
        if enabled and not model_notice_shown:
            model_notice_shown = True
            window.history.append(
                "La primera vez se descargará el modelo de transcripción a models/stt."
            )

        async def apply() -> None:
            if enabled:
                try:
                    await companion.speech.prepare_model()
                except Exception:
                    logger.exception("No se pudo preparar el modelo STT")
                    window.mic_box.setChecked(False)
                    return
                notice = companion.speech.stt_notice
                if notice:
                    window.history.append(notice)
            await companion.speech.set_enabled(enabled)

        tasks.spawn(apply, "speech-mic")

    def listen_mode(continuous: bool) -> None:
        if companion.speech is None:
            return
        mode = "continuous" if continuous else "push_to_talk"
        current = load_voice_state()
        save_voice_state(current.model_copy(update={"listen_mode": mode}))

        async def apply() -> None:
            await companion.speech.set_listen_mode(mode)

        tasks.spawn(apply, "speech-listen-mode")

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

    def open_discord() -> None:
        if companion.identity is not None:
            DiscordDialog(companion.identity, window).exec()

    def discord_toggle(enabled: bool) -> None:
        if companion.discord is None:
            return
        save_discord_state(DiscordState(enabled=enabled))
        tasks.spawn(lambda: companion.discord.set_enabled(enabled), "discord-toggle")

    def initiative_toggle(enabled: bool) -> None:
        if companion.behavior is None:
            return
        companion.behavior.set_initiative(enabled)
        current = load_behavior_state()
        save_behavior_state(current.model_copy(update={"initiative_enabled": enabled}))

    def unanswered_mode(mode: str) -> None:
        if companion.behavior is None:
            return
        companion.behavior.set_unanswered_mode(mode)
        current = load_behavior_state()
        save_behavior_state(current.model_copy(update={"unanswered_mode": mode}))

    def typing() -> None:
        if companion.behavior is not None:
            companion.behavior.note_user_activity()

    model_root = writable_root()
    current_quant = preferred_quant(model_root)

    def refresh_models(selected: str | None) -> None:
        installed = set(installed_quants(model_root))
        window.set_model_options(
            [(option.quant, option.label, option.quant in installed) for option in MODEL_OPTIONS],
            selected,
        )

    async def switch_model(quant: str) -> None:
        nonlocal current_quant
        if quant == current_quant:
            window.set_model_busy(False)
            return
        path = model_path(model_root, quant)
        if path is None or not path.is_file():
            window.select_model(current_quant or "")
            window.history.append("Ese modelo no está descargado.")
            window.set_model_busy(False)
            return
        window.set_model_busy(True)
        window.llm_label.setText("LLM: cambiando de modelo")
        try:
            if companion.voice is not None:
                await companion.voice.cancel(reason="model_switch")
            await conversation.cancel()
            settings = companion.settings
            if settings is None:
                raise ModelSwitchError("La configuración no está cargada.")
            await asyncio.to_thread(
                restart_server,
                model_root,
                path,
                port=port_from_base_url(settings.llm.base_url),
                api_key_env=settings.llm.api_key_env,
                session_path=model_root / SESSION_PATH,
            )
            save_choice(quant, model_root / "data" / "model_choice.json")
            current_quant = quant
            deadline = asyncio.get_running_loop().time() + settings.llm.startup_wait_seconds
            while asyncio.get_running_loop().time() < deadline:
                await conversation.check_health()
                if conversation.llm_available:
                    break
                await asyncio.sleep(settings.llm.retry_interval_seconds)
            else:
                window.history.append(
                    "El modelo se está cargando. El primer mensaje esperará a que responda."
                )
        except ModelSwitchError as exc:
            window.select_model(current_quant or "")
            window.history.append(str(exc))
            logger.warning("No se pudo cambiar el modelo: %s", exc)
        except Exception:
            window.select_model(current_quant or "")
            window.history.append("No se pudo cambiar el modelo.")
            logger.exception("Fallo al cambiar el modelo")
        finally:
            window.set_model_busy(False)

    def model_changed(quant: str) -> None:
        # El diálogo modal no puede abrirse dentro de la tarea asyncio: qasync
        # reentra en el bucle y otras tareas despiertan mientras esta sigue activa.
        if quant == current_quant:
            return
        path = model_path(model_root, quant)
        if path is None or not path.is_file():
            window.select_model(current_quant or "")
            window.history.append("Ese modelo no está descargado.")
            return
        label = next(option.label for option in MODEL_OPTIONS if option.quant == quant)
        answer = QMessageBox.question(
            window,
            "Cambiar modelo",
            f"Se reiniciará el servidor con {label}. La respuesta en curso se corta.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            window.select_model(current_quant or "")
            return
        window.set_model_busy(True)
        tasks.spawn(lambda: switch_model(quant), "model-switch")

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
        on_discord=open_discord if companion.identity is not None else None,
        on_discord_toggle=discord_toggle if companion.discord is not None else None,
        on_initiative_toggle=initiative_toggle,
        on_unanswered_mode=unanswered_mode,
        on_typing=typing,
        on_shutdown_all=shutdown_all,
        on_model_change=model_changed,
    )
    refresh_models(current_quant)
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
        window.set_unanswered_mode(companion.behavior.unanswered_mode)
    if companion.discord is not None:
        window.discord_box.setChecked(companion.discord.enabled)
    window.show()
    await show_first_run(companion, window)
    for notice in companion.startup_notices:
        window.history.append(notice)
    qt_app.aboutToQuit.connect(companion.request_stop)
    await close_session(companion, window, avatar, tasks)


def main() -> None:
    prepare_runtime()
    qt_app = QApplication(sys.argv)
    qt_app.setQuitOnLastWindowClosed(False)
    loop = qasync.QEventLoop(qt_app)
    asyncio.set_event_loop(loop)
    try:
        with loop:
            loop.run_until_complete(_run(qt_app))
    except KeyboardInterrupt:
        logging.getLogger(__name__).info("Interrupción de teclado; cierre solicitado")
    qt_app.quit()


if __name__ == "__main__":
    main()
