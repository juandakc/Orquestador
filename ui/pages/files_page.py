"""Importación y listado de archivos fuente de un proyecto."""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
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
from ui.theme import (
    CONTROL_SPACING,
    PAGE_CONTENT_MARGINS,
    PAGE_SECTION_SPACING,
    SURFACE_CONTENT_MARGINS,
)


SUPPORTED_EXTENSIONS = frozenset({".csv", ".xlsx", ".xlsm", ".xls"})


class _FileDropZone(QLabel):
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
    project_created = Signal(object)
    source_file_selected = Signal(object)
    preparation_completed = Signal(object)

    def __init__(
        self,
        source_file_service,
        preparation_service=None,
        project_service=None,
        parent=None,
        *,
        ai_interpreter=None,
    ):
        super().__init__(parent)
        self.source_file_service = source_file_service
        self.preparation_service = preparation_service
        self.project_service = project_service
        self.ai_interpreter = ai_interpreter
        self.project = None
        self.current_source_file = None

        self.drop_zone = _FileDropZone("Arrastra aquí tu archivo Excel o CSV")
        self.import_button = QPushButton("Seleccionar archivo")
        self.import_button.setObjectName("primaryButton")
        self.prepare_button = QPushButton("Revisar información")
        self.prepare_button.setEnabled(False)
        self.file_list = QListWidget()
        self.empty_state = QLabel("Tus archivos aparecerán aquí después de cargarlos.")
        self.empty_state.setObjectName("muted")
        self.message_label = QLabel()
        self.message_label.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*PAGE_CONTENT_MARGINS)
        layout.setSpacing(PAGE_SECTION_SPACING)
        title = QLabel("¿Qué información deseas analizar?")
        title.setObjectName("sectionTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(title)
        description = QLabel(
            "Carga un archivo de Excel o CSV para comenzar. "
            "Orquestador revisará su estructura antes de analizarlo."
        )
        description.setObjectName("muted")
        description.setWordWrap(True)
        description.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(description)

        toolbar = QFrame()
        toolbar.setObjectName("surface")
        toolbar.setMaximumWidth(760)
        toolbar_layout = QVBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(*SURFACE_CONTENT_MARGINS)
        toolbar_layout.setSpacing(CONTROL_SPACING)
        toolbar_layout.addWidget(self.drop_zone)
        toolbar_layout.addWidget(
            self.import_button, alignment=Qt.AlignmentFlag.AlignHCenter
        )
        format_label = QLabel("Formatos admitidos: CSV, XLS, XLSX y XLSM")
        format_label.setObjectName("muted")
        format_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        toolbar_layout.addWidget(format_label)
        toolbar_layout.addWidget(self.prepare_button)

        toolbar_row = QHBoxLayout()
        toolbar_row.addStretch(1)
        toolbar_row.addWidget(toolbar)
        toolbar_row.addStretch(1)
        layout.addLayout(toolbar_row)
        layout.addWidget(self.empty_state)
        layout.addWidget(self.file_list, 1)
        layout.addWidget(self.message_label)
        layout.addStretch(1)

        self.import_button.clicked.connect(self._choose_file)
        self.drop_zone.files_dropped.connect(self._import_dropped_paths)
        self.prepare_button.clicked.connect(self._open_preparation)
        self.file_list.itemClicked.connect(self._select_item)
        self._update_enabled_state()

    def set_project(self, project):
        self.project = project
        self.current_source_file = None
        self.refresh()
        self._update_enabled_state()

    def select_source_file(self, source_file_id):
        self.current_source_file = None
        for row in range(self.file_list.count()):
            item = self.file_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == source_file_id:
                self.file_list.setCurrentItem(item)
                self.current_source_file = self.source_file_service.get_source_file(
                    source_file_id
                )
                break
        self._update_enabled_state()
        return self.current_source_file

    def refresh(self):
        self.file_list.clear()
        if self.project is None:
            self.empty_state.setText("Todavía no hay archivos cargados.")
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
        source = Path(path).expanduser()
        if source.suffix.casefold() not in SUPPORTED_EXTENSIONS:
            raise ValueError("La V1 admite archivos CSV, XLSX y XLSM.")
        if not source.is_file():
            raise FileNotFoundError("No se encontró el archivo seleccionado.")
        if self.project is None:
            if self.project_service is None:
                raise ValueError("No está disponible el almacenamiento del trabajo.")
            generated_name = f"Análisis - {source.stem}"[:120].strip()
            self.project = self.project_service.create_project(generated_name)
            self.project_created.emit(self.project)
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
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Cargar información",
            "",
            "Archivos compatibles (*.csv *.xls *.xlsx *.xlsm)",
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

    def _import_dropped_paths(self, paths):
        if len(paths) > 1:
            QMessageBox.information(
                self,
                "Carga un archivo a la vez",
                "El análisis actual trabaja con una fuente seleccionada. "
                "Los archivos no se combinarán automáticamente.",
            )
            return []
        for path in paths:
            try:
                return [self.import_source_file(Path(path))]
            except (OSError, ValueError) as exc:
                QMessageBox.warning(
                    self,
                    "No se pudo cargar el archivo",
                    safe_error_message(
                        exc,
                        "No se pudo leer el archivo. Verifica que exista y tengas permisos de acceso.",
                    ),
                )
        return []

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
            ai_interpreter=self.ai_interpreter,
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
        self.import_button.setEnabled(True)
        self.drop_zone.setEnabled(True)
        self.prepare_button.setEnabled(
            self.current_source_file is not None and self.preparation_service is not None
        )
