"""Importación y listado de archivos fuente de un proyecto."""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .preparation_dialog import PreparationDialog
from ui.error_messages import safe_error_message


SUPPORTED_EXTENSIONS = frozenset({".csv", ".xlsx", ".xlsm"})


class FilesPage(QWidget):
    source_file_selected = Signal(object)
    preparation_completed = Signal(object)

    def __init__(self, source_file_service, preparation_service=None, parent=None):
        super().__init__(parent)
        self.source_file_service = source_file_service
        self.preparation_service = preparation_service
        self.project = None
        self.current_source_file = None

        self.import_button = QPushButton("Importar archivo")
        self.import_button.setObjectName("primaryButton")
        self.prepare_button = QPushButton("Preparar archivo seleccionado")
        self.prepare_button.setEnabled(False)
        self.file_list = QListWidget()
        self.empty_state = QLabel("Selecciona un proyecto para consultar sus archivos.")
        self.empty_state.setObjectName("muted")
        self.message_label = QLabel()
        self.message_label.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(16)
        title = QLabel("Archivos fuente")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        toolbar = QFrame()
        toolbar.setObjectName("surface")
        toolbar_layout = QVBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(18, 18, 18, 18)
        toolbar_layout.addWidget(
            QLabel("Los originales se copian a un espacio administrado y no se modifican.")
        )
        toolbar_layout.addWidget(self.import_button)
        toolbar_layout.addWidget(self.prepare_button)
        layout.addWidget(toolbar)
        layout.addWidget(self.empty_state)
        layout.addWidget(self.file_list, 1)
        layout.addWidget(self.message_label)

        self.import_button.clicked.connect(self._choose_file)
        self.prepare_button.clicked.connect(self._open_preparation)
        self.file_list.itemClicked.connect(self._select_item)
        self._update_enabled_state()

    def set_project(self, project):
        self.project = project
        self.current_source_file = None
        self.refresh()
        self._update_enabled_state()

    def refresh(self):
        self.file_list.clear()
        if self.project is None:
            self.empty_state.setText("Selecciona un proyecto para consultar sus archivos.")
            self.empty_state.show()
            return
        source_files = self.source_file_service.list_source_files(self.project.id)
        self.empty_state.setVisible(not source_files)
        self.empty_state.setText("Este proyecto todavía no tiene archivos fuente.")
        for source_file in source_files:
            item = QListWidgetItem(
                f"{source_file.original_name}  ·  v{source_file.version}  ·  {source_file.size_bytes:,} bytes"
            )
            item.setData(Qt.ItemDataRole.UserRole, source_file.id)
            item.setToolTip(
                f"{source_file.original_name}\n"
                f"SHA-256: {source_file.sha256}\n"
                f"Registrado: {source_file.created_at}\n"
                f"Versión: {source_file.version}"
            )
            self.file_list.addItem(item)

    def import_source_file(self, path: Path):
        if self.project is None:
            raise ValueError("Selecciona un proyecto antes de importar archivos.")
        source = Path(path).expanduser()
        if source.suffix.casefold() not in SUPPORTED_EXTENSIONS:
            raise ValueError("La V1 admite archivos CSV, XLSX y XLSM.")
        registered = self.source_file_service.register_source_file(
            self.project.id,
            source,
        )
        self.message_label.setText(
            f"Archivo registrado y protegido: {registered.original_name} (v{registered.version})."
        )
        self.refresh()
        self.current_source_file = registered
        self.source_file_selected.emit(registered)
        self._update_enabled_state()
        return registered

    def _choose_file(self):
        if self.project is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar archivo fuente",
            "",
            "Archivos compatibles (*.csv *.xlsx *.xlsm)",
        )
        if not path:
            return
        try:
            self.import_source_file(Path(path))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(
                self,
                "No se pudo importar",
                safe_error_message(
                    exc,
                    "No se pudo leer el archivo. Verifica que exista y tengas permisos de acceso.",
                ),
            )

    def _select_item(self, item):
        source_file_id = item.data(Qt.ItemDataRole.UserRole)
        source_file = self.source_file_service.get_source_file(source_file_id)
        self.current_source_file = source_file
        self.source_file_selected.emit(source_file)
        self._update_enabled_state()

    def _open_preparation(self):
        if self.current_source_file is None:
            return
        if self.preparation_service is None:
            QMessageBox.information(
                self,
                "Preparación no disponible",
                "El servicio de preparación no está configurado.",
            )
            return
        dialog = PreparationDialog(
            self.preparation_service,
            self.source_file_service,
            self.current_source_file,
            self,
        )
        dialog.exec()
        if dialog.preparation_result is not None:
            preparation = dialog.preparation_result
            self.message_label.setText(
                f"Preparación de {self.current_source_file.original_name}: "
                f"{preparation.status.value}."
            )
            if preparation.ready_for_semantic_analysis:
                self.preparation_completed.emit(preparation)

    def _update_enabled_state(self):
        self.import_button.setEnabled(self.project is not None)
        self.prepare_button.setEnabled(
            self.current_source_file is not None and self.preparation_service is not None
        )
