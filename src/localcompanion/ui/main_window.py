"""Ventana de chat."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QCloseEvent, QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from localcompanion.ui.qt_bridge import QtBridge

logger = logging.getLogger(__name__)


class ChatWindow(QMainWindow):
    """Chat de texto. Las acciones se publican; la ventana no llama al LLM."""

    def __init__(
        self,
        bridge: QtBridge,
        *,
        on_cancel: Callable[[], None],
        on_retry: Callable[[], None],
        on_toggle_avatar: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
        on_voice_settings: Callable[[], None] | None = None,
        on_mute: Callable[[bool], None] | None = None,
        on_talk_press: Callable[[], None] | None = None,
        on_talk_release: Callable[[], None] | None = None,
        on_mic_toggle: Callable[[bool], None] | None = None,
        on_listen_mode: Callable[[bool], None] | None = None,
        on_headphones: Callable[[bool], None] | None = None,
        on_observation_toggle: Callable[[bool], None] | None = None,
        on_observation_settings: Callable[[], None] | None = None,
        on_memory: Callable[[], None] | None = None,
        on_discord: Callable[[], None] | None = None,
        on_discord_toggle: Callable[[bool], None] | None = None,
        on_initiative_toggle: Callable[[bool], None] | None = None,
        on_unanswered_mode: Callable[[str], None] | None = None,
        on_typing: Callable[[], None] | None = None,
        on_shutdown_all: Callable[[], None] | None = None,
        on_model_change: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__()
        self._bridge = bridge
        self._on_cancel = on_cancel
        self._on_retry = on_retry
        self._on_toggle_avatar = on_toggle_avatar
        self._on_close = on_close
        self._on_voice_settings = on_voice_settings
        self._on_mute = on_mute
        self._on_talk_press = on_talk_press
        self._on_talk_release = on_talk_release
        self._on_mic_toggle = on_mic_toggle
        self._on_listen_mode = on_listen_mode
        self._on_headphones = on_headphones
        self._continuous = False
        self._on_observation_toggle = on_observation_toggle
        self._on_observation_settings = on_observation_settings
        self._on_memory = on_memory
        self._on_discord = on_discord
        self._on_discord_toggle = on_discord_toggle
        self._on_initiative_toggle = on_initiative_toggle
        self._on_unanswered_mode = on_unanswered_mode
        self._on_typing = on_typing
        self._on_shutdown_all = on_shutdown_all
        self._on_model_change = on_model_change
        self._talk_held = False
        self._assistant_open = False

        self.setWindowTitle("LocalCompanion")
        self.resize(520, 640)

        self.history = QTextEdit()
        self.history.setReadOnly(True)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Escribe un mensaje")
        self.send_button = QPushButton("Enviar")
        self.cancel_button = QPushButton("Cancelar")
        self.retry_button = QPushButton("Reintentar")
        self.avatar_button = QPushButton("Avatar")
        self.voice_button = QPushButton("Voz")
        self.mute_box = QCheckBox("Silencio")
        self.talk_button = QPushButton("Mantener para hablar")
        self.mic_box = QCheckBox("Micrófono")
        self.continuous_box = QCheckBox("Escucha continua")
        self.headphones_box = QCheckBox("Uso auriculares (permite interrumpir hablando)")
        self.listen_label = QLabel("Micrófono: apagado")
        self.observe_box = QCheckBox("Observar pantalla")
        self.observe_label = QLabel("Pantalla: apagada")
        self.observe_button = QPushButton("Exclusiones")
        self.memory_button = QPushButton("Memoria")
        self.discord_button = QPushButton("Discord")
        self.discord_box = QCheckBox("Discord activo")
        self.discord_label = QLabel("Discord: apagado")
        self.shutdown_button = QPushButton("Apagar todo")
        self.initiative_box = QCheckBox("Iniciativa")
        self.unanswered_box = QComboBox()
        self.unanswered_box.addItem("Sin respuesta: espaciar", "backoff")
        self.unanswered_box.addItem("Sin respuesta: ritmo fijo", "steady")
        self.initiative_label = QLabel("Iniciativa: apagada")
        self.state_label = QLabel("Estado: -")
        self.llm_label = QLabel("LLM: comprobando")
        self.model_box = QComboBox()
        self.model_box.setEnabled(False)

        buttons = QHBoxLayout()
        buttons.addWidget(self.send_button)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.retry_button)
        buttons.addWidget(self.avatar_button)
        buttons.addWidget(self.voice_button)
        buttons.addWidget(self.mute_box)
        buttons.addWidget(self.talk_button)
        buttons.addWidget(self.mic_box)
        buttons.addWidget(self.continuous_box)
        buttons.addWidget(self.headphones_box)
        buttons.addWidget(self.observe_box)
        buttons.addWidget(self.observe_button)
        buttons.addWidget(self.memory_button)
        buttons.addWidget(self.discord_button)
        buttons.addWidget(self.discord_box)
        buttons.addWidget(self.initiative_box)
        buttons.addWidget(self.unanswered_box)
        buttons.addWidget(self.shutdown_button)

        status = QHBoxLayout()
        status.addWidget(self.state_label)
        status.addWidget(self.llm_label)
        status.addWidget(QLabel("Modelo"))
        status.addWidget(self.model_box)
        status.addWidget(self.listen_label)
        status.addWidget(self.observe_label)
        status.addWidget(self.initiative_label)
        status.addWidget(self.discord_label)

        layout = QVBoxLayout()
        layout.addLayout(status)
        layout.addWidget(self.history)
        layout.addWidget(self.input)
        layout.addLayout(buttons)

        container = QWidget()
        container.setLayout(layout)
        self.setCentralWidget(container)

        self.send_button.clicked.connect(self._send)
        self.input.returnPressed.connect(self._send)
        self.cancel_button.clicked.connect(self._cancel)
        self.retry_button.clicked.connect(self._retry)
        self.avatar_button.clicked.connect(self._toggle_avatar)
        if self._on_toggle_avatar is None:
            self.avatar_button.setEnabled(False)
        self.voice_button.clicked.connect(self._open_voice)
        if self._on_voice_settings is None:
            self.voice_button.setEnabled(False)
        self.mute_box.toggled.connect(self._mute)
        if self._on_mute is None:
            self.mute_box.setEnabled(False)
        self.talk_button.pressed.connect(self._talk_press)
        self.talk_button.released.connect(self._talk_release)
        if self._on_talk_press is None:
            self.talk_button.setEnabled(False)
        self.mic_box.toggled.connect(self._mic_toggle)
        if self._on_mic_toggle is None:
            self.mic_box.setEnabled(False)
        self.continuous_box.toggled.connect(self._listen_mode)
        if self._on_listen_mode is None:
            self.continuous_box.setEnabled(False)
        self.headphones_box.toggled.connect(self._headphones)
        if self._on_headphones is None:
            self.headphones_box.setEnabled(False)
        self.observe_box.toggled.connect(self._observe_toggle)
        if self._on_observation_toggle is None:
            self.observe_box.setEnabled(False)
        self.observe_button.clicked.connect(self._open_observation)
        if self._on_observation_settings is None:
            self.observe_button.setEnabled(False)
        self.memory_button.clicked.connect(self._open_memory)
        if self._on_memory is None:
            self.memory_button.setEnabled(False)
        self.discord_button.clicked.connect(self._open_discord)
        if self._on_discord is None:
            self.discord_button.setEnabled(False)
        self.discord_box.toggled.connect(self._discord_toggle)
        if self._on_discord_toggle is None:
            self.discord_box.setEnabled(False)
        self.initiative_box.toggled.connect(self._initiative_toggle)
        if self._on_initiative_toggle is None:
            self.initiative_box.setEnabled(False)
        self.unanswered_box.currentIndexChanged.connect(self._unanswered_changed)
        if self._on_unanswered_mode is None:
            self.unanswered_box.setEnabled(False)
        self.model_box.currentIndexChanged.connect(self._model_changed)
        self.shutdown_button.clicked.connect(self._shutdown_all)
        if self._on_shutdown_all is None:
            self.shutdown_button.setEnabled(False)
        self.input.textEdited.connect(self._typing)
        bridge.speech_transcribed.connect(self.show_transcript)
        self.input.installEventFilter(self)

        bridge.user_message_shown.connect(self._show_user)
        bridge.response_started.connect(self._start_assistant)
        bridge.response_delta.connect(self._append_assistant)
        bridge.response_finished.connect(self._finish_assistant)
        bridge.state_changed.connect(self._show_state)
        bridge.llm_status_changed.connect(self._show_llm)
        bridge.error_occurred.connect(self._show_error)

    def _send(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        self.input.clear()
        logger.debug("UI: enviar mensaje")
        self._bridge.submit_user_text(text)

    def _cancel(self) -> None:
        logger.debug("UI: cancelar")
        self._on_cancel()

    def _retry(self) -> None:
        logger.debug("UI: reintentar")
        self._on_retry()

    def _toggle_avatar(self) -> None:
        if self._on_toggle_avatar is not None:
            self._on_toggle_avatar()

    def _open_voice(self) -> None:
        if self._on_voice_settings is not None:
            self._on_voice_settings()

    def _mute(self, muted: bool) -> None:
        if self._on_mute is not None:
            self._on_mute(muted)

    def _talk_press(self) -> None:
        if self._on_talk_press is not None:
            self._talk_held = True
            self.listen_label.setText("Micrófono: escuchando")
            self._on_talk_press()

    def _talk_release(self) -> None:
        if self._on_talk_release is not None and self._talk_held:
            self._talk_held = False
            self.listen_label.setText("Micrófono: activo")
            self._on_talk_release()

    def set_listen_mode(self, continuous: bool) -> None:
        self._continuous = continuous
        self.continuous_box.blockSignals(True)
        self.continuous_box.setChecked(continuous)
        self.continuous_box.blockSignals(False)
        self.talk_button.setEnabled(self._on_talk_press is not None and not continuous)
        self._refresh_mic_label(self.mic_box.isChecked())

    def _refresh_mic_label(self, enabled: bool) -> None:
        if not enabled:
            self.listen_label.setText("Micrófono: apagado")
        elif self._continuous:
            self.listen_label.setText("Micrófono: escucha continua")
        else:
            self.listen_label.setText("Micrófono: activo")

    def set_headphones_mode(self, enabled: bool) -> None:
        self.headphones_box.blockSignals(True)
        self.headphones_box.setChecked(enabled)
        self.headphones_box.blockSignals(False)

    def _headphones(self, enabled: bool) -> None:
        if self._on_headphones is not None:
            self._on_headphones(enabled)

    def _listen_mode(self, continuous: bool) -> None:
        self._continuous = continuous
        self.talk_button.setEnabled(self._on_talk_press is not None and not continuous)
        if continuous and not self.mic_box.isChecked():
            self.mic_box.setChecked(True)
        self._refresh_mic_label(self.mic_box.isChecked())
        if self._on_listen_mode is not None:
            self._on_listen_mode(continuous)

    def _mic_toggle(self, enabled: bool) -> None:
        self._refresh_mic_label(enabled)
        if self._on_mic_toggle is not None:
            self._on_mic_toggle(enabled)

    def _observe_toggle(self, enabled: bool) -> None:
        self.observe_label.setText("Pantalla: observando" if enabled else "Pantalla: apagada")
        if self._on_observation_toggle is not None:
            self._on_observation_toggle(enabled)

    def _open_observation(self) -> None:
        if self._on_observation_settings is not None:
            self._on_observation_settings()

    def _open_memory(self) -> None:
        if self._on_memory is not None:
            self._on_memory()

    def _open_discord(self) -> None:
        if self._on_discord is not None:
            self._on_discord()

    def _discord_toggle(self, enabled: bool) -> None:
        self.discord_label.setText("Discord: activo" if enabled else "Discord: apagado")
        if self._on_discord_toggle is not None:
            self._on_discord_toggle(enabled)

    def _shutdown_all(self) -> None:
        if self._on_shutdown_all is not None:
            self._on_shutdown_all()

    def _initiative_toggle(self, enabled: bool) -> None:
        self.initiative_label.setText("Iniciativa: activa" if enabled else "Iniciativa: apagada")
        if self._on_initiative_toggle is not None:
            self._on_initiative_toggle(enabled)

    def set_model_options(self, options: list[tuple[str, str, bool]], selected: str | None) -> None:
        self.model_box.blockSignals(True)
        self.model_box.clear()
        for quant, label, installed in options:
            text = label if installed else f"{label} (no instalado)"
            self.model_box.addItem(text, quant)
            index = self.model_box.count() - 1
            item = self.model_box.model().item(index)
            if item is not None:
                item.setEnabled(installed)
        if selected is not None:
            index = self.model_box.findData(selected)
            if index >= 0:
                self.model_box.setCurrentIndex(index)
        self.model_box.blockSignals(False)
        self.model_box.setEnabled(self._on_model_change is not None and self.model_box.count() > 0)

    def set_model_busy(self, busy: bool) -> None:
        self.model_box.setEnabled(not busy and self._on_model_change is not None)

    def select_model(self, quant: str) -> None:
        index = self.model_box.findData(quant)
        if index < 0:
            return
        self.model_box.blockSignals(True)
        self.model_box.setCurrentIndex(index)
        self.model_box.blockSignals(False)

    def _model_changed(self, _index: int) -> None:
        if self._on_model_change is None:
            return
        quant = self.model_box.currentData()
        if isinstance(quant, str):
            self._on_model_change(quant)

    def set_unanswered_mode(self, mode: str) -> None:
        index = self.unanswered_box.findData(mode)
        if index < 0:
            index = 0
        self.unanswered_box.blockSignals(True)
        self.unanswered_box.setCurrentIndex(index)
        self.unanswered_box.blockSignals(False)

    def _unanswered_changed(self, _index: int) -> None:
        if self._on_unanswered_mode is None:
            return
        mode = self.unanswered_box.currentData()
        if isinstance(mode, str):
            self._on_unanswered_mode(mode)

    def _typing(self, _text: str) -> None:
        if self._on_typing is not None:
            self._on_typing()

    def show_transcript(self, text: str) -> None:
        self.input.setText(text)
        self.input.setFocus()

    def eventFilter(self, watched, event) -> bool:  # noqa: ANN001, N802
        if watched is self.input and event.type() in {QEvent.Type.KeyPress, QEvent.Type.KeyRelease}:
            key_event = event
            if key_event.key() == Qt.Key.Key_F9 and not key_event.isAutoRepeat():
                if event.type() == QEvent.Type.KeyPress:
                    self._talk_press()
                else:
                    self._talk_release()
                return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_F9 and not event.isAutoRepeat():
            self._talk_press()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_F9 and not event.isAutoRepeat():
            self._talk_release()
            return
        super().keyReleaseEvent(event)

    def _show_user(self, text: str) -> None:
        self.history.append(f"[{_clock()}] Tú: {text}")

    def _start_assistant(self) -> None:
        self._assistant_open = True
        self.history.append(f"[{_clock()}] LocalCompanion: ")

    def _append_assistant(self, text: str) -> None:
        if not self._assistant_open:
            self._start_assistant()
        cursor = self.history.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(text)
        self.history.setTextCursor(cursor)

    def _finish_assistant(self, text: str, cancelled: bool) -> None:
        if cancelled:
            self.history.append("(respuesta cancelada)")
        elif not self._assistant_open and text:
            self.history.append(f"[{_clock()}] LocalCompanion: {text}")
        self._assistant_open = False

    def _show_state(self, state: str) -> None:
        self.state_label.setText(f"Estado: {state}")

    def _show_llm(self, available: bool, detail: str) -> None:
        if not available and detail == "cargando":
            label = "cargando"
        else:
            label = "conectado" if available else "desconectado"
        self.llm_label.setText(f"LLM: {label}")
        logger.debug("UI: estado LLM %s (%s)", label, detail)

    def _show_error(self, message: str) -> None:
        self.history.append(f"Error: {message}")
        self._assistant_open = False

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        logger.debug("UI: cierre de la ventana de chat")
        if self._on_close is not None:
            self._on_close()
        super().closeEvent(event)


def _clock() -> str:
    return datetime.now().strftime("%H:%M:%S")
