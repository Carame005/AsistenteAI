"""Diálogo para vincular Discord y dejar preparado el token del bot."""

from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QDialog, QLabel, QMessageBox, QPushButton, QVBoxLayout

from localcompanion.integrations.discord_policy import load_access
from localcompanion.users.discord_oauth import DiscordLinkError, link_owner_discord
from localcompanion.users.identity import IdentityStore
from localcompanion.users.permissions import can_link_discord
from localcompanion.users.secrets import (
    bot_token_configured,
    ensure_secret_slots,
    oauth_client_id,
)

logger = logging.getLogger(__name__)


class _LinkWorker(QThread):
    """La vinculación espera al navegador; no debe congelar la ventana."""

    linked = Signal(str)
    failed = Signal(str)

    def run(self) -> None:
        try:
            user_id = link_owner_discord()
        except DiscordLinkError as exc:
            self.failed.emit(str(exc))
        except Exception:
            logger.exception("Fallo inesperado al vincular Discord")
            self.failed.emit("No se pudo vincular la cuenta.")
        else:
            self.linked.emit(user_id)


class DiscordDialog(QDialog):
    """La vinculación usa OAuth2. No acepta un ID escrito a mano."""

    def __init__(self, store: IdentityStore, parent=None) -> None:
        super().__init__(parent)
        self._store = store
        self._worker: _LinkWorker | None = None
        ensure_secret_slots()
        self.setWindowTitle("Discord")
        self.resize(460, 280)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.link_button = QPushButton("Vincular Discord")
        close_button = QPushButton("Cerrar")
        layout = QVBoxLayout()
        layout.addWidget(self.status)
        layout.addWidget(self.link_button)
        layout.addWidget(close_button)
        self.setLayout(layout)
        self.link_button.clicked.connect(self._link)
        close_button.clicked.connect(self.accept)
        self._refresh()

    def _refresh(self) -> None:
        owner = self._store.owner()
        linked = owner.platform_accounts.get("discord", "")
        client_id = oauth_client_id()
        if not client_id:
            client = "falta. Cópialo del portal de Discord, en OAuth2, a data/discord_client_id.txt"
        elif not client_id.isdigit():
            client = "no es válido. Tiene que ser el número de la aplicación"
        else:
            client = "configurado"
        bot = (
            "preparado"
            if bot_token_configured()
            else "aún no está; guárdalo luego en data/discord_bot_token.txt"
        )
        linked_text = linked if linked else "sin vincular"
        channel_count = len(load_access().channel_ids)
        channels = (
            str(channel_count)
            if channel_count
            else "ninguno. Añade el ID del canal en data/discord_channels.json"
        )
        self.status.setText(
            "La cuenta se vincula cuando Discord confirma quién eres. "
            "No hace falta escribir el ID de tu cuenta.\n"
            "El Client ID es el de la aplicación, en el portal de Discord, pestaña OAuth2.\n"
            "En el portal, la redirección es http://127.0.0.1:8765/callback.\n"
            f"Propietario: {owner.display_name} ({owner.internal_id}).\n"
            f"Discord vinculado: {linked_text}.\n"
            f"Client ID: {client}.\n"
            f"Token del bot: {bot}.\n"
            "La casilla «Discord activo» enciende o apaga el bot. "
            "Si está apagada, no responde en Discord.\n"
            f"Canales autorizados: {channels}.\n"
            "En un servidor solo responde si le mencionan. No pegues el token en el chat."
        )

    def _link(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        if not can_link_discord(self._store.owner()):
            QMessageBox.warning(self, "Discord", "Solo el propietario puede vincular Discord.")
            return
        if not oauth_client_id():
            QMessageBox.warning(
                self,
                "Discord",
                "Falta el Client ID de la aplicación. "
                "Cópialo del portal de Discord, en OAuth2, "
                "y guárdalo en data/discord_client_id.txt.",
            )
            return
        self.link_button.setEnabled(False)
        self.status.setText("Esperando la autorización de Discord en el navegador...")
        worker = _LinkWorker(self)
        worker.linked.connect(self._on_linked)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(self._on_finished)
        self._worker = worker
        worker.start()

    def _on_linked(self, user_id: str) -> None:
        try:
            self._store.link_discord(user_id, verified=True)
        except ValueError as exc:
            QMessageBox.warning(self, "Discord", str(exc))
        self._refresh()

    def _on_failed(self, message: str) -> None:
        logger.warning("No se pudo vincular Discord")
        QMessageBox.warning(self, "Discord", message)
        self._refresh()

    def _on_finished(self) -> None:
        self.link_button.setEnabled(True)
        self._worker = None
