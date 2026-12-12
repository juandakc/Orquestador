"""Pantalla inicial para cargar información sin exponer conceptos internos de proyectos."""

import sqlite3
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


class _FileDropZone(QLabel):
    """Zona de carga accesible que acepta archivos locales arrastrados."""

    files_dropped = Signal(list)

    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        self.setAcceptDrops(True)
        self.setObjectName("fileDropZone")
        self.setMinimumHeight(150)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setAccessibleName("Zona para arrastrar un archivo Excel o CSV")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(
            url.isLocalFile() for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()
            return
        event.ignore()

    def dropEvent(self, event):
        paths = [
            Path(url.toLocalFile())
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()
            return
        event.ignore()


class FilesPage(QWidget):
    """Entrada principal: el usuario carga archivos; la app crea el espacio interno."""

    project_created = Signal(object)
    source_file_selected = Signal(object)
    preparation_completed = Signal(object)
    preparation_opened = Signal()
    preparation_closed = Signal()
    preparation_stage_changed = Signal(int)
    preparation_state_changed = Signal()

    def __init__(
        self,
        source_file_service,
        preparation_service=None,
        project_service=None,
        parent=None,
    ):
        super().__init__(parent)
        self.source_file_service = source_file_service
        self.preparation_service = preparation_service
        self.project_service = project_service
        self.project = None
        self.current_source_file = None
        self.preparation_dialog = None

        self.drop_zone = _FileDropZone(
            "Arrastra aquí tu archivo Excel o CSV"
        )
        self.import_button = QPushButton("Seleccionar archivo")
        self.import_button.setObjectName("primaryButton")
        self.prepare_button = QPushButton("Revisar información")
        self.prepare_button.setEnabled(False)
        self.file_list = QListWidget()
        self.file_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.empty_state = QLabel(
            "Tus archivos aparecerán aquí después de cargarlos."
        )
        self.empty_state.setObjectName("muted")
        self.message_label = QLabel()
        self.message_label.setWordWrap(True)
        self.files_heading = QLabel("Archivos cargados")
        self.files_heading.setObjectName("sectionTitle")
        self.files_heading.hide()
        self.empty_state.hide()
        self.file_list.hide()

        self.content_layout = QVBoxLayout(self)
        self.content_layout.setContentsMargins(28, 30, 28, 28)
        self.content_layout.setSpacing(16)
        layout = self.content_layout

        title = QLabel("¿Qué información deseas analizar?")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)
        description = QLabel(
            "Carga un archivo de Excel o CSV para comenzar. "
            "Orquestador revisará su estructura antes de analizarlo."
        )
        description.setObjectName("muted")
        description.setWordWrap(True)
        layout.addWidget(description)

        self.upload_surface = QFrame()
        self.upload_surface.setObjectName("surface")
        upload_surface = self.upload_surface
        upload_layout = QVBoxLayout(upload_surface)
        upload_layout.setContentsMargins(20, 20, 20, 20)
        upload_layout.setSpacing(12)
        upload_layout.addWidget(self.drop_zone)
        upload_layout.addWidget(
            self.import_button, alignment=Qt.AlignmentFlag.AlignHCenter
        )
        layout.addWidget(upload_surface)

        layout.addWidget(self.files_heading)
        layout.addWidget(self.empty_state)
        layout.addWidget(self.file_list, 1)
        layout.addWidget(self.message_label)

        self.drop_zone.files_dropped.connect(self._import_dropped_paths)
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
            self.files_heading.hide()
            self.empty_state.hide()
            self.file_list.hide()
            return

        source_files = self.source_file_service.list_source_files(self.project.id)
        self.files_heading.setVisible(bool(source_files))
        self.empty_state.setVisible(not source_files)
        self.empty_state.setText("Todavía no hay archivos cargados.")
        self.file_list.setVisible(bool(source_files))
        for source_file in source_files:
            item = QListWidgetItem(
                f"{source_file.original_name}  ·  {source_file.size_bytes:,} bytes"
            )
            item.setData(Qt.ItemDataRole.UserRole, source_file.id)
            item.setToolTip(
                f"{source_file.original_name}\n"
                f"SHA-256: {source_file.sha256}\n"
                f"Registrado: {source_file.created_at}"
            )
            self.file_list.addItem(item)

    def _ensure_internal_project(self, source: Path):
        if self.project is not None:
            return self.project
        if self.project_service is None:
            raise ValueError("No está disponible el almacenamiento del trabajo.")
        generated_name = f"Análisis - {source.stem}"[:120].strip()
        project = self.project_service.create_project(generated_name)
        self.project = project
        self.project_created.emit(project)
        return project

    def import_source_file(self, path: Path):
        self._discard_preparation_panel()
        source = Path(path).expanduser()
        if source.suffix.casefold() not in SUPPORTED_EXTENSIONS:
            raise ValueError("La V1 admite archivos CSV, XLSX y XLSM.")
        if not source.is_file():
            raise FileNotFoundError("No se encontró el archivo seleccionado.")

        project = self._ensure_internal_project(source)
        registered = self.source_file_service.register_source_file(
            project.id,
            source,
        )
        self.message_label.setText(
            f"Archivo cargado y protegido: {registered.original_name}."
        )
        self.refresh()
        self.current_source_file = registered
        self.source_file_selected.emit(registered)
        self._update_enabled_state()
        return registered

    def _choose_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Cargar información",
            "",
            "Archivos compatibles (*.xlsx *.xlsm *.csv)",
        )
        if not path:
            return
        self._import_paths([Path(path)])

    def _import_dropped_paths(self, paths):
        return self._import_paths(paths)

    def _import_paths(self, paths):
        if len(paths) > 1:
            QMessageBox.information(
                self,
                "Carga un archivo a la vez",
                "El análisis actual trabaja con una fuente seleccionada. "
                "Los archivos no se combinarán automáticamente.",
            )
            return []

        imported = []
        for path in paths:
            try:
                imported.append(self.import_source_file(path))
            except (OSError, ValueError, sqlite3.Error) as exc:
                QMessageBox.warning(
                    self,
                    "No se pudo cargar el archivo",
                    safe_error_message(
                        exc,
                        "No se pudo leer el archivo. Verifica que exista y tengas permisos de acceso.",
                    ),
                )
                break
        return imported

    def _select_item(self, item):
        source_file_id = item.data(Qt.ItemDataRole.UserRole)
        source_file = self.source_file_service.get_source_file(source_file_id)
        self._discard_preparation_panel()
        self.current_source_file = source_file
        self.source_file_selected.emit(source_file)
        self._update_enabled_state()

    def _discard_preparation_panel(self):
        if self.preparation_dialog is None:
            return
        self.content_layout.removeWidget(self.preparation_dialog)
        self.preparation_dialog.deleteLater()
        self.preparation_dialog = None
        self._show_upload_view()

    def _show_preparation_view(self):
        self.upload_surface.hide()
        self.files_heading.hide()
        self.empty_state.hide()
        self.file_list.hide()
        self.message_label.hide()
        self.preparation_dialog.show()
        self.preparation_opened.emit()

    def _show_upload_view(self):
        if self.preparation_dialog is not None:
            self.preparation_dialog.hide()
        self.upload_surface.show()
        self.message_label.show()
        self.refresh()
        self.preparation_closed.emit()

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
        if (
            self.preparation_dialog is None
            or self.preparation_dialog.source_file.id != self.current_source_file.id
        ):
            self._discard_preparation_panel()
            dialog = PreparationDialog(
                self.preparation_service,
                self.source_file_service,
                self.current_source_file,
                self,
            )
            dialog.setWindowFlags(Qt.WindowType.Widget)
            dialog.preparation_ready.connect(self._on_preparation_ready)
            dialog.back_requested.connect(self._show_upload_view)
            dialog.stage_changed.connect(self.preparation_stage_changed)
            dialog.state_changed.connect(self.preparation_state_changed)
            self.content_layout.addWidget(dialog, 1)
            self.preparation_dialog = dialog
        self._show_preparation_view()

    def _on_preparation_ready(self, preparation):
        self.message_label.setText(
            f"Información revisada: {self.current_source_file.original_name}."
        )
        self._show_upload_view()
        self.preparation_completed.emit(preparation)

    def _update_enabled_state(self):
        self.import_button.setEnabled(True)
        self.drop_zone.setEnabled(True)
        self.prepare_button.setEnabled(
            self.current_source_file is not None
            and self.preparation_service is not None
        )
