"""Ajustes de observación de pantalla."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from localcompanion.core.application import Application
from localcompanion.perception.perception_state import (
    load_perception_state,
    save_perception_state,
)


class ObservationDialog(QDialog):
    """Exclusiones y capturas de depuración. No analiza la pantalla."""

    def __init__(self, application: Application, parent=None) -> None:
        super().__init__(parent)
        self._app = application
        self.setWindowTitle("Observación")
        self.excluded = QLineEdit()
        self.excluded.setPlaceholderText("Ejecutables separados por coma")
        self.save_box = QCheckBox("Guardar capturas para depuración")
        save_button = QPushButton("Guardar")
        delete_button = QPushButton("Borrar capturas guardadas")
        layout = QVBoxLayout()
        layout.addWidget(QLabel("Aplicaciones excluidas"))
        layout.addWidget(self.excluded)
        layout.addWidget(self.save_box)
        layout.addWidget(save_button)
        layout.addWidget(delete_button)
        self.setLayout(layout)
        watcher = application.screen_watcher
        if watcher is not None:
            self.excluded.setText(", ".join(watcher.excluded_applications))
            self.save_box.setChecked(watcher.save_screenshots)
        save_button.clicked.connect(self._save)
        delete_button.clicked.connect(self._delete)

    def _save(self) -> None:
        watcher = self._app.screen_watcher
        if watcher is None:
            return
        names = [item.strip() for item in self.excluded.text().split(",") if item.strip()]
        save = self.save_box.isChecked()
        if save and not watcher.save_screenshots:
            answer = QMessageBox.question(
                self,
                "Observación",
                "Se guardarán capturas en data/screenshots. ¿Activar?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.save_box.setChecked(False)
                save = False
        watcher.excluded_applications = names
        watcher.save_screenshots = save
        current = load_perception_state()
        save_perception_state(
            current.model_copy(
                update={
                    "excluded_applications": names,
                    "save_screenshots": save,
                    "screen_observation_enabled": watcher.enabled,
                }
            )
        )

    def _delete(self) -> None:
        if self._app.screen_watcher is not None:
            self._app.screen_watcher.delete_screenshots()
