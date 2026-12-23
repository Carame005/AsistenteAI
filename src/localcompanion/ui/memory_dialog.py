"""Diálogo para inspeccionar y editar recuerdos."""

from __future__ import annotations

import logging

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from localcompanion.memory.extraction import CATEGORIES
from localcompanion.memory.memory_manager import MemoryManager

logger = logging.getLogger(__name__)


class MemoryDialog(QDialog):
    """La ventana no decide qué recordar: solo muestra y edita."""

    def __init__(self, memory: MemoryManager, parent=None) -> None:
        super().__init__(parent)
        self._memory = memory
        self.setWindowTitle("Memoria")
        self.resize(460, 420)
        self.enabled_box = QCheckBox("Memoria activada")
        self.enabled_box.setChecked(memory.enabled)
        self.auto_box = QCheckBox("Aprender recuerdos de lo que digo")
        self.auto_box.setChecked(memory.auto_extract)
        self.auto_box.setToolTip(
            "Si está apagado, solo se guardan los recuerdos que pidas con «recuerda que» "
            "o los que escribas aquí."
        )
        self.list = QListWidget()
        self.text = QLineEdit()
        self.text.setPlaceholderText("Texto del recuerdo")
        self.kind = QComboBox()
        self.kind.addItems(["hecho", "inferencia"])
        self.category = QComboBox()
        self.category.addItems(list(CATEGORIES))
        add_button = QPushButton("Guardar")
        delete_button = QPushButton("Borrar")
        backup_button = QPushButton("Copia de seguridad")

        layout = QVBoxLayout()
        layout.addWidget(self.enabled_box)
        layout.addWidget(self.auto_box)
        layout.addWidget(self.list)
        layout.addWidget(self.text)
        layout.addWidget(self.kind)
        layout.addWidget(self.category)
        row = QHBoxLayout()
        row.addWidget(add_button)
        row.addWidget(delete_button)
        row.addWidget(backup_button)
        layout.addLayout(row)
        self.setLayout(layout)

        self.enabled_box.toggled.connect(self._toggle)
        self.auto_box.toggled.connect(self._toggle_auto)
        self.list.currentRowChanged.connect(self._select)
        add_button.clicked.connect(self._save)
        delete_button.clicked.connect(self._delete)
        backup_button.clicked.connect(self._backup)
        self._reload()

    def _reload(self) -> None:
        self.list.clear()
        for record in self._memory.list_memories():
            self.list.addItem(f"{record.id} · {record.category} · {record.kind} · {record.content}")

    def _selected_id(self) -> int | None:
        item = self.list.currentItem()
        if item is None:
            return None
        return int(item.text().split(" · ", 1)[0])

    def _select(self, _row: int) -> None:
        memory_id = self._selected_id()
        if memory_id is None:
            return
        for record in self._memory.list_memories():
            if record.id == memory_id:
                self.text.setText(record.content)
                self.kind.setCurrentText(record.kind)
                self.category.setCurrentText(record.category)
                return

    def _save(self) -> None:
        text = self.text.text().strip()
        if not text:
            return
        memory_id = self._selected_id()
        try:
            if memory_id is None:
                self._memory.add_memory(
                    text,
                    self.kind.currentText(),
                    category=self.category.currentText(),
                )
            else:
                self._memory.update_memory(
                    memory_id,
                    text,
                    self.kind.currentText(),
                    self.category.currentText(),
                )
        except ValueError as exc:
            QMessageBox.warning(self, "Memoria", str(exc))
            return
        self.text.clear()
        self._reload()
        logger.debug("Recuerdo guardado desde la interfaz")

    def _delete(self) -> None:
        memory_id = self._selected_id()
        if memory_id is None:
            return
        answer = QMessageBox.question(self, "Memoria", "¿Borrar este recuerdo?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._memory.delete_memory(memory_id)
        self.text.clear()
        self._reload()

    def _backup(self) -> None:
        try:
            path = self._memory.backup()
        except Exception:
            logger.exception("No se pudo copiar la memoria")
            QMessageBox.warning(
                self,
                "Memoria",
                "No se pudo crear la copia. La base de datos puede estar ocupada.",
            )
            return
        QMessageBox.information(self, "Memoria", f"Copia guardada en {path}")

    def _toggle(self, enabled: bool) -> None:
        self._memory.set_enabled(enabled)

    def _toggle_auto(self, enabled: bool) -> None:
        self._memory.set_auto_extract(enabled)
