"""Diálogo de ajustes de voz."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from localcompanion.core.application import Application
from localcompanion.voice.playback.audio_player import list_input_devices, list_output_devices
from localcompanion.voice.voice_installer import VoiceInstallError, detect_local_format
from localcompanion.voice.voice_library import VoiceLibraryError
from localcompanion.voice.voice_state import VoiceState, load_voice_state, save_voice_state

logger = logging.getLogger(__name__)


class VoiceSettingsDialog(QDialog):
    """Lista voces, permite probarlas e instalarlas. No sintetiza por su cuenta."""

    def __init__(self, application: Application, parent=None) -> None:
        super().__init__(parent)
        self._app = application
        self.setWindowTitle("Voz")
        self.resize(520, 560)

        self.voice_list = QListWidget()
        self.detail = QLabel("Selecciona una voz")
        self.detail.setWordWrap(True)
        self.preview_text = QLineEdit()
        self.preview_text.setPlaceholderText("Frase para probar la voz")
        self.rate = QDoubleSpinBox()
        self.rate.setRange(0.5, 2.0)
        self.rate.setSingleStep(0.1)
        self.volume = QDoubleSpinBox()
        self.volume.setRange(0.0, 1.0)
        self.volume.setSingleStep(0.05)
        self.device = QComboBox()
        self.input_device = QComboBox()
        self.install_key = QLineEdit()
        self.install_key.setPlaceholderText("Clave, por ejemplo es_ES-davefx-medium")
        self.accept_license = QCheckBox("He leído y acepto la licencia mostrada")

        preview_button = QPushButton("Vista previa")
        cancel_button = QPushButton("Cancelar audio")
        use_button = QPushButton("Usar esta voz")
        install_button = QPushButton("Instalar")
        import_button = QPushButton("Importar archivos")
        delete_button = QPushButton("Borrar")
        save_button = QPushButton("Guardar ajustes")

        layout = QVBoxLayout()
        layout.addWidget(self.voice_list)
        layout.addWidget(self.detail)
        layout.addWidget(self.preview_text)
        row = QHBoxLayout()
        row.addWidget(preview_button)
        row.addWidget(cancel_button)
        row.addWidget(use_button)
        layout.addLayout(row)
        layout.addWidget(QLabel("Velocidad"))
        layout.addWidget(self.rate)
        layout.addWidget(QLabel("Volumen"))
        layout.addWidget(self.volume)
        layout.addWidget(QLabel("Dispositivo de salida"))
        layout.addWidget(self.device)
        layout.addWidget(QLabel("Dispositivo de entrada"))
        layout.addWidget(self.input_device)
        layout.addWidget(self.install_key)
        layout.addWidget(self.accept_license)
        actions = QHBoxLayout()
        actions.addWidget(install_button)
        actions.addWidget(import_button)
        actions.addWidget(delete_button)
        layout.addLayout(actions)
        layout.addWidget(save_button)
        self.setLayout(layout)

        preview_button.clicked.connect(self._preview)
        cancel_button.clicked.connect(self._cancel_audio)
        use_button.clicked.connect(self._use_voice)
        install_button.clicked.connect(self._install)
        import_button.clicked.connect(self._import_local)
        delete_button.clicked.connect(self._delete)
        save_button.clicked.connect(self._save)
        self.voice_list.currentTextChanged.connect(self._show_detail)
        self._reload()

    def _reload(self) -> None:
        settings = self._app.settings
        library = self._app.voice_library
        if settings is None or library is None:
            return
        self.rate.setValue(settings.voice.speech_rate)
        self.volume.setValue(settings.voice.volume)
        self.device.clear()
        self.device.addItem("Predeterminado", None)
        for index, name in list_output_devices():
            self.device.addItem(name, index)
        if settings.voice.output_device is not None:
            found = self.device.findData(settings.voice.output_device)
            if found >= 0:
                self.device.setCurrentIndex(found)
        self.input_device.clear()
        self.input_device.addItem("Predeterminado", None)
        for index, name in list_input_devices():
            self.input_device.addItem(name, index)
        if settings.stt.input_device is not None:
            found_input = self.input_device.findData(settings.stt.input_device)
            if found_input >= 0:
                self.input_device.setCurrentIndex(found_input)
        self.voice_list.clear()
        for profile in library.list_voices():
            self.voice_list.addItem(profile.id)
        if settings.voice.active_voice_id:
            matches = self.voice_list.findItems(
                settings.voice.active_voice_id,
                Qt.MatchFlag.MatchExactly,
            )
            if matches:
                self.voice_list.setCurrentItem(matches[0])

    def _selected_id(self) -> str | None:
        item = self.voice_list.currentItem()
        return None if item is None else item.text()

    def _show_detail(self, voice_id: str) -> None:
        library = self._app.voice_library
        if library is None or not voice_id:
            return
        profile = library.get(voice_id)
        if profile is None:
            return
        source = profile.source_url or "importación local"
        self.detail.setText(
            f"{profile.name} · {profile.language} · {profile.engine} · "
            f"{profile.size_bytes} bytes\nLicencia: {profile.license}\n"
            f"Atribución: {profile.attribution}\nProcedencia: {source}"
        )

    def _preview(self) -> None:
        voice_id = self._selected_id()
        preview = self._app.voice_preview
        if voice_id is None or preview is None:
            return
        text = self.preview_text.text().strip()
        rate = self.rate.value()

        async def run() -> None:
            try:
                if text:
                    await preview.play_text(voice_id, text, speech_rate=rate)
                else:
                    await preview.play_sample(voice_id)
            except Exception as exc:
                logger.exception("Vista previa fallida")
                QMessageBox.warning(self, "Voz", str(exc))

        asyncio.create_task(run(), name="voice-preview")

    def _cancel_audio(self) -> None:
        if self._app.voice_preview is not None:
            self._app.voice_preview.cancel()
        if self._app.voice is not None:
            asyncio.create_task(self._app.voice.cancel(), name="voice-cancel")

    def _use_voice(self) -> None:
        voice_id = self._selected_id()
        if voice_id is None or self._app.voice is None or self._app.settings is None:
            return
        self._app.voice.active_voice_id = voice_id
        voice = self._app.settings.voice.model_copy(update={"active_voice_id": voice_id})
        self._app.settings = self._app.settings.model_copy(update={"voice": voice})
        self._save()

    def _install(self) -> None:
        key = self.install_key.text().strip()
        installer = self._app.voice_installer
        if not key or installer is None:
            return

        async def run() -> None:
            try:
                info = await installer.inspect_remote(key)
                answer = QMessageBox.question(
                    self,
                    "Licencia de la voz",
                    f"{info.name} ({info.language})\n"
                    f"Tamaño: {info.size_bytes} bytes\n"
                    f"Licencia: {info.license}\n\n{info.model_card}",
                )
                if answer != QMessageBox.StandardButton.Yes or not self.accept_license.isChecked():
                    QMessageBox.information(
                        self,
                        "Voz",
                        "La descarga no continúa sin aceptar la licencia",
                    )
                    return
                overwrite = False
                if self._app.voice_library and self._app.voice_library.get(key) is not None:
                    again = QMessageBox.question(self, "Voz", "La voz ya existe. ¿Sobrescribir?")
                    overwrite = again == QMessageBox.StandardButton.Yes
                    if not overwrite:
                        return
                await installer.download(key, license_accepted=True, overwrite=overwrite)
                self._reload()
            except (VoiceInstallError, Exception) as exc:
                logger.exception("Instalación de voz fallida")
                QMessageBox.warning(self, "Voz", str(exc))

        asyncio.create_task(run(), name="voice-install")

    def _import_local(self) -> None:
        installer = self._app.voice_installer
        if installer is None:
            return
        model, _filter = QFileDialog.getOpenFileName(self, "Modelo ONNX", "", "ONNX (*.onnx)")
        if not model:
            return
        config, _filter = QFileDialog.getOpenFileName(
            self, "Configuración", "", "JSON (*.onnx.json *.json)"
        )
        if not config:
            return
        try:
            detected = detect_local_format(Path(config))
            if detected.engine == "tiny_voca":
                self._import_tiny_voca(installer, Path(model), Path(config), detected.voices)
            else:
                installer.import_local(Path(model), Path(config))
            self._reload()
        except Exception as exc:
            logger.exception("Importación de voz fallida")
            QMessageBox.warning(self, "Voz", str(exc))

    def _import_tiny_voca(
        self, installer, model: Path, config: Path, voices: tuple[str, ...]
    ) -> None:
        labels = {"F2": "F2 (mujer)", "M2": "M2 (hombre)"}
        choices = [labels.get(voice, voice) for voice in voices]
        if len(voices) > 1:
            choices.append("Ambas")
        choice, accepted = QInputDialog.getItem(
            self,
            "Voz tiny-voca",
            "Elige la voz interna",
            choices,
            0,
            False,
        )
        if not accepted:
            return
        selected = list(voices) if choice == "Ambas" else [voices[choices.index(choice)]]
        library = self._app.voice_library
        for speaker in selected:
            voice_id = f"{model.name.removesuffix('.onnx')}-{speaker.lower()}"
            overwrite = False
            if library is not None and library.get(voice_id) is not None:
                again = QMessageBox.question(
                    self, "Voz", f"La voz {voice_id} ya existe. ¿Sobrescribir?"
                )
                overwrite = again == QMessageBox.StandardButton.Yes
                if not overwrite:
                    continue
            installer.import_local(
                model,
                config,
                voice_id=voice_id,
                overwrite=overwrite,
                internal_voice=speaker,
            )

    def _delete(self) -> None:
        voice_id = self._selected_id()
        library = self._app.voice_library
        if voice_id is None or library is None:
            return
        answer = QMessageBox.question(self, "Voz", f"¿Borrar la voz {voice_id}?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            library.delete(voice_id)
        except VoiceLibraryError as exc:
            QMessageBox.warning(self, "Voz", str(exc))
            return
        if self._app.voice is not None and self._app.voice.active_voice_id == voice_id:
            self._app.voice.active_voice_id = None
        self._reload()

    def _save(self) -> None:
        settings = self._app.settings
        if settings is None:
            return
        device = self.device.currentData()
        microphone = self.input_device.currentData()
        voice = settings.voice.model_copy(
            update={
                "speech_rate": self.rate.value(),
                "volume": self.volume.value(),
                "output_device": device,
                "active_voice_id": self._app.voice.active_voice_id if self._app.voice else None,
            }
        )
        stt = settings.stt.model_copy(update={"input_device": microphone})
        self._app.settings = settings.model_copy(update={"voice": voice, "stt": stt})
        if self._app.voice is not None:
            self._app.voice.speech_rate = voice.speech_rate
        if self._app.audio_player is not None:
            self._app.audio_player.volume = voice.volume
            self._app.audio_player.device = voice.output_device
        if self._app.speech is not None:
            self._app.speech.set_input_device(microphone)
        muted = self._app.voice.muted if self._app.voice is not None else False
        previous = load_voice_state()
        save_voice_state(
            VoiceState(
                active_voice_id=voice.active_voice_id,
                speech_rate=voice.speech_rate,
                volume=voice.volume,
                output_device=voice.output_device,
                input_device=microphone,
                listen_mode=previous.listen_mode,
                headphones_mode=previous.headphones_mode,
                muted=muted,
            )
        )
        logger.debug("Ajustes de voz guardados")
