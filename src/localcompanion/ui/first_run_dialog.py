"""Asistente opcional del primer arranque."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from PySide6.QtWidgets import (
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWizard,
    QWizardPage,
)

from localcompanion.core.application import Application
from localcompanion.ui.voice_settings import VoiceSettingsDialog

logger = logging.getLogger(__name__)

FIRST_RUN_MARKER = Path("data/first_run_done")


def first_run_pending(path: Path = FIRST_RUN_MARKER) -> bool:
    return not path.is_file()


def mark_first_run_done(path: Path = FIRST_RUN_MARKER) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("ok\n", encoding="utf-8")
    logger.info("Configuración inicial marcada como hecha")


class FirstRunDialog(QWizard):
    """Pasos omitibles. No descarga nada sin una acción del usuario."""

    def __init__(self, application: Application, parent=None) -> None:
        super().__init__(parent)
        self._app = application
        self.setWindowTitle("Primer uso")
        self.setOption(QWizard.WizardOption.NoCancelButtonOnLastPage, False)
        self.addPage(_LlmPage(application))
        self.addPage(_VoicePage(application))
        self.addPage(_MicPage())
        self.addPage(_PrivacyPage())
        self.finished.connect(self._mark_done)

    def _mark_done(self, _result: int) -> None:
        mark_first_run_done()


class _LlmPage(QWizardPage):
    def __init__(self, application: Application) -> None:
        super().__init__()
        self._app = application
        self.setTitle("Modelo local")
        self.status = QLabel("Comprueba si el servidor del modelo responde.")
        self.status.setWordWrap(True)
        button = QPushButton("Comprobar")
        button.clicked.connect(self._check)
        layout = QVBoxLayout()
        layout.addWidget(self.status)
        layout.addWidget(button)
        self.setLayout(layout)

    def _check(self) -> None:
        conversation = self._app.conversation
        if conversation is None:
            self.status.setText("La conversación no está disponible.")
            return

        async def run() -> None:
            await conversation.check_health()
            available = conversation.llm_available
            if available:
                self.status.setText("El modelo local responde.")
            else:
                self.status.setText(
                    "El modelo no responde. Puedes seguir y arrancar el servidor después."
                )

        asyncio.create_task(run(), name="first-run-llm")


class _VoicePage(QWizardPage):
    def __init__(self, application: Application) -> None:
        super().__init__()
        self._app = application
        self.setTitle("Voz")
        label = QLabel(
            "Puedes elegir o instalar una voz ahora. Si lo omites, el chat sigue disponible."
        )
        label.setWordWrap(True)
        button = QPushButton("Abrir voces")
        button.clicked.connect(self._open)
        layout = QVBoxLayout()
        layout.addWidget(label)
        layout.addWidget(button)
        self.setLayout(layout)

    def _open(self) -> None:
        VoiceSettingsDialog(self._app, self).exec()


class _MicPage(QWizardPage):
    def __init__(self) -> None:
        super().__init__()
        self.setTitle("Micrófono")
        label = QLabel(
            "El micrófono es opcional y viene apagado. "
            "La primera vez que lo actives se descargará el modelo de transcripción a models/stt. "
            "Puedes omitir este paso."
        )
        label.setWordWrap(True)
        layout = QVBoxLayout()
        layout.addWidget(label)
        self.setLayout(layout)


class _PrivacyPage(QWizardPage):
    def __init__(self) -> None:
        super().__init__()
        self.setTitle("Privacidad")
        label = QLabel(
            "La observación de pantalla y la iniciativa empiezan desactivadas. "
            "Tú las activas desde la ventana cuando quieras. "
            "No se guardan capturas salvo que lo pidas. "
            "Puedes pausar la aplicación en cualquier momento."
        )
        label.setWordWrap(True)
        layout = QVBoxLayout()
        layout.addWidget(label)
        self.setLayout(layout)


async def show_first_run(application: Application, parent=None) -> None:
    """Muestra el asistente sin un bucle Qt anidado, que rompe qasync."""
    if not first_run_pending():
        return
    dialog = FirstRunDialog(application, parent)
    closed = asyncio.Event()
    dialog.finished.connect(lambda _result: closed.set())
    dialog.show()
    await closed.wait()
    if first_run_pending():
        mark_first_run_done()
