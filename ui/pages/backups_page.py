"""Gestión de respaldos locales mediante el servicio de plataforma."""

import logging
import sqlite3
from dataclasses import replace
from datetime import datetime

from PySide6.QtCore import QRegularExpression, QThread, Qt, QTimer, Signal
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QLineEdit,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.ai.errors import AIGatewayError
from core.ai.ollama import OLLAMA_MODEL_NAME_PATTERN
from core.platform.backups import (
    BackupApprovalRequiredError,
    BackupIntegrityError,
    BackupRestoreError,
    BackupValidationError,
)
from core.platform.runtime_config import (
    ConfigCorruptionError,
    RuntimeConfig,
    RuntimeConfigStore,
)
from ui.table_style import configure_data_table
from ui.theme import PAGE_CONTENT_MARGINS, PAGE_SECTION_SPACING


logger = logging.getLogger(__name__)


class _BackupTask(QThread):
    succeeded = Signal(str, object)
    failed = Signal(str, str)

    def __init__(self, operation_name, operation, parent=None):
        super().__init__(parent)
        self.operation_name = operation_name
        self.operation = operation

    def run(self):
        try:
            result = self.operation()
        except (
            BackupApprovalRequiredError,
            BackupIntegrityError,
            BackupRestoreError,
            BackupValidationError,
            OSError,
            sqlite3.Error,
            ValueError,
        ) as exc:
            logger.warning(
                "Falló una operación de respaldos: operation=%s error_type=%s",
                self.operation_name,
                type(exc).__name__,
            )
            self.failed.emit(
                self.operation_name,
                self._safe_failure_message(exc),
            )
        except Exception as exc:
            logger.error(
                "Error inesperado en respaldos: operation=%s error_type=%s",
                self.operation_name,
                type(exc).__name__,
            )
            self.failed.emit(
                self.operation_name,
                "Ocurrió un error inesperado. Revisa el registro local e inténtalo nuevamente.",
            )
        else:
            self.succeeded.emit(self.operation_name, result)

    @staticmethod
    def _safe_failure_message(exc):
        if isinstance(exc, BackupApprovalRequiredError):
            return "Esta operación requiere aprobación explícita."
        if isinstance(exc, BackupIntegrityError):
            return "El respaldo no superó la verificación de integridad."
        if isinstance(exc, BackupRestoreError):
            return (
                "No se pudo completar la restauración. Se intentó recuperar "
                "el estado anterior; verifica los datos antes de continuar."
            )
        if isinstance(exc, BackupValidationError):
            return "La solicitud no superó las validaciones de seguridad."
        if isinstance(exc, (OSError, sqlite3.Error)):
            return (
                "No se pudo completar la operación por un problema de "
                "almacenamiento local. Verifica permisos y espacio disponible."
            )
        if isinstance(exc, ValueError):
            return "La operación contiene datos no válidos."
        return "No se pudo completar la operación. Revisa el registro local."


class _OllamaModelsTask(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, provider, parent=None):
        super().__init__(parent)
        self.provider = provider

    def run(self):
        try:
            models = self.provider.list_models()
        except AIGatewayError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            logger.error(
                "Ollama model catalog discovery failed error_type=%s",
                type(exc).__name__,
            )
            self.failed.emit(
                "No se pudo consultar el catálogo local. Verifica que Ollama esté iniciado."
            )
        else:
            self.succeeded.emit(models)


class BackupsPage(QWidget):
    """Lista, verifica, crea y restaura respaldos sin bloquear la interfaz."""

    restoration_completed = Signal(object)
    configuration_saved = Signal(object)

    def __init__(
        self,
        backup_service,
        config_store: RuntimeConfigStore,
        manual_backups_enabled=True,
        parent=None,
        *,
        ollama_provider=None,
    ):
        super().__init__(parent)
        self.backup_service = backup_service
        self.ollama_provider = ollama_provider
        self.config_store = config_store
        self.runtime_config = self.config_store.load()
        self.manual_backups_enabled = manual_backups_enabled
        self.entries = []
        self._task = None
        self._models_task = None
        self._pending_message = None
        self._refresh_after_task = False
        self._startup_backup_check_pending = True

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*PAGE_CONTENT_MARGINS)
        layout.setSpacing(PAGE_SECTION_SPACING)

        heading = QLabel("Respaldos locales")
        heading.setObjectName("sectionTitle")
        description = QLabel(
            "Los respaldos incluyen la base de datos y los archivos administrados. "
            "La integridad se verifica con SHA-256; restaurar reemplaza los datos actuales "
            "y crea primero una copia de seguridad."
        )
        description.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(description)

        security_heading = QLabel("Privacidad y seguridad")
        security_heading.setObjectName("sectionTitle")
        self.security_summary_label = QLabel(
            self._security_summary(self.runtime_config)
        )
        self.security_summary_label.setWordWrap(True)
        layout.addWidget(security_heading)
        layout.addWidget(self.security_summary_label)

        config_heading = QLabel("Programación y retención")
        config_heading.setObjectName("sectionTitle")
        config_form = QFormLayout()
        self.ai_model_combo = QComboBox()
        self.ai_model_combo.setAccessibleName("Modelo local de IA")
        self.ai_model_combo.setEditable(True)
        self.ai_model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.ai_model_input = self.ai_model_combo.lineEdit()
        self.ai_model_input.setText(self.runtime_config.ai_model)
        self.ai_model_input.setPlaceholderText("Nombre de un modelo Ollama ya descargado")
        model_pattern = QRegularExpression(
            rf"(?:{OLLAMA_MODEL_NAME_PATTERN})?"
        )
        self.ai_model_input.setValidator(
            QRegularExpressionValidator(model_pattern, self.ai_model_input)
        )
        model_controls = QWidget()
        model_controls_layout = QHBoxLayout(model_controls)
        model_controls_layout.setContentsMargins(0, 0, 0, 0)
        model_controls_layout.addWidget(self.ai_model_combo, 1)
        self.detect_models_button = QPushButton("Detectar modelos")
        self.detect_models_button.setAccessibleName(
            "Detectar modelos locales de Ollama"
        )
        self.detect_models_button.setToolTip(
            "Consulta el servicio local de Ollama. No envía datos de archivos."
        )
        self.detect_models_button.setEnabled(self._can_discover_models())
        model_controls_layout.addWidget(self.detect_models_button)
        config_form.addRow("Modelo local de IA", model_controls)
        self.model_discovery_status = QLabel(
            "Catálogo local sin consultar. Puedes escribir un identificador válido."
        )
        self.model_discovery_status.setWordWrap(True)
        self.model_discovery_status.setAccessibleName(
            "Estado de detección de modelos locales"
        )
        config_form.addRow("", self.model_discovery_status)
        ai_model_help = QLabel(
            "Se usa solo para propuestas de análisis. Una configuración de IA externa no autoriza transferencias."
        )
        ai_model_help.setWordWrap(True)
        config_form.addRow("", ai_model_help)
        self.backup_interval_input = QSpinBox()
        self.backup_interval_input.setRange(1, 168)
        self.backup_interval_input.setValue(
            self.runtime_config.backup_interval_hours
        )
        config_form.addRow(
            "Intervalo automático (horas)",
            self.backup_interval_input,
        )

        self.backup_retention_input = QSpinBox()
        self.backup_retention_input.setRange(1, 3650)
        self.backup_retention_input.setValue(
            self.runtime_config.backup_retention_days
        )
        config_form.addRow(
            "Retención de respaldos (días)",
            self.backup_retention_input,
        )

        self.save_config_button = QPushButton("Guardar configuración")
        self.config_status_label = QLabel(
            "Configuración cargada desde el almacenamiento local."
        )
        self.config_status_label.setWordWrap(True)
        self.config_status_label.setObjectName("muted")
        config_actions = QHBoxLayout()
        config_actions.addWidget(self.save_config_button)
        config_actions.addWidget(self.config_status_label, 1)
        layout.addWidget(config_heading)
        layout.addLayout(config_form)
        layout.addLayout(config_actions)

        toolbar = QHBoxLayout()
        self.create_button = QPushButton("Crear respaldo manual")
        self.create_button.setObjectName("primaryButton")
        self.refresh_button = QPushButton("Actualizar lista")
        toolbar.addWidget(self.create_button)
        toolbar.addStretch(1)
        toolbar.addWidget(self.refresh_button)
        layout.addLayout(toolbar)

        self.backup_table = QTableWidget(0, 5)
        configure_data_table(self.backup_table)
        self.backup_table.setHorizontalHeaderLabels(
            ("Fecha", "Tamaño", "Motivo", "Integridad", "Archivo")
        )
        self.backup_table.horizontalHeader().setStretchLastSection(True)
        self.backup_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.backup_table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )
        self.backup_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.backup_table, 1)

        actions = QHBoxLayout()
        self.verify_button = QPushButton("Verificar seleccionado")
        self.restore_button = QPushButton("Restaurar seleccionado")
        self.restore_button.setObjectName("primaryButton")
        actions.addWidget(self.verify_button)
        actions.addWidget(self.restore_button)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.status_label = QLabel("Cargando respaldos...")
        self.status_label.setWordWrap(True)
        self.status_label.setObjectName("muted")
        layout.addWidget(self.status_label)

        self.create_button.clicked.connect(self.create_backup)
        self.refresh_button.clicked.connect(self.refresh)
        self.save_config_button.clicked.connect(self.save_configuration)
        self.detect_models_button.clicked.connect(self.refresh_ai_models)
        self.verify_button.clicked.connect(self.verify_selected)
        self.restore_button.clicked.connect(self.restore_selected)
        self.backup_table.itemSelectionChanged.connect(self._update_action_state)
        self._set_busy(False)
        self.refresh()

    @property
    def models_in_progress(self) -> bool:
        return self._models_task is not None and self._models_task.isRunning()

    def _can_discover_models(self) -> bool:
        return (
            self.ollama_provider is not None
            and self.runtime_config.local_ai_enabled
            and self.runtime_config.ai_provider_id == "ollama"
        )

    def refresh_ai_models(self):
        if not self.runtime_config.local_ai_enabled:
            self.model_discovery_status.setText(
                "La IA local está desactivada en la configuración."
            )
            return None
        if self.runtime_config.ai_provider_id != "ollama":
            self.model_discovery_status.setText(
                "Selecciona Ollama como proveedor para consultar modelos locales."
            )
            return None
        if self.ollama_provider is None:
            self.model_discovery_status.setText(
                "La detección de modelos locales no está configurada."
            )
            return None
        if self.models_in_progress:
            return self._models_task

        task = _OllamaModelsTask(self.ollama_provider, self)
        self._models_task = task
        task.succeeded.connect(self._on_models_loaded)
        task.failed.connect(self._on_models_failed)
        task.finished.connect(self._on_models_finished)
        self.detect_models_button.setEnabled(False)
        self.model_discovery_status.setText("Consultando modelos locales de Ollama...")
        task.start()
        return task

    def _on_models_loaded(self, models):
        current_model = self.ai_model_input.text()
        self.ai_model_combo.blockSignals(True)
        self.ai_model_combo.clear()
        self.ai_model_combo.addItems(models)
        self.ai_model_combo.setCurrentText(current_model)
        self.ai_model_combo.blockSignals(False)

        if not models:
            self.model_discovery_status.setText(
                "Ollama está disponible, pero no hay modelos instalados."
            )
        elif current_model and current_model not in models:
            self.model_discovery_status.setText(
                f"Se encontraron {len(models)} modelos. El modelo guardado no aparece "
                "en el catálogo; selecciona uno disponible o corrige el identificador."
            )
        else:
            model_count = len(models)
            model_label = (
                "modelo local disponible."
                if model_count == 1
                else "modelos locales disponibles."
            )
            self.model_discovery_status.setText(
                f"{model_count} {model_label}"
            )

    def _on_models_failed(self, message):
        self.model_discovery_status.setText(message)

    def _on_models_finished(self):
        task = self._models_task
        self._models_task = None
        self.detect_models_button.setEnabled(self._can_discover_models())
        if task is not None:
            task.deleteLater()

    @staticmethod
    def _security_summary(config: RuntimeConfig) -> str:
        local_ai = "habilitada" if config.local_ai_enabled else "deshabilitada"
        if config.external_ai_enabled:
            external_ai = (
                "marcada como habilitada, pero el Gateway externo no está integrado"
            )
        else:
            external_ai = "desactivada"
        return "\n".join(
            (
                f"IA local: {local_ai}.",
                f"IA externa: {external_ai}.",
                "Toda transferencia externa requiere autorización por operación.",
                "Los registros son locales y las actualizaciones son manuales.",
                "Base de datos SQLite local de usuario único; almacenamiento administrado.",
            )
        )

    def save_configuration(self):
        if not self.ai_model_input.hasAcceptableInput():
            self.config_status_label.setText(
                "El identificador del modelo debe comenzar con una letra o número "
                "y contener solo letras, números, punto, guion, guion bajo, dos puntos o barra."
            )
            return

        try:
            current = self.config_store.load()
            updated = replace(
                current,
                ai_model=self.ai_model_input.text().strip(),
                backup_interval_hours=self.backup_interval_input.value(),
                backup_retention_days=self.backup_retention_input.value(),
            )
            self.config_store.save(updated)
        except (
            ConfigCorruptionError,
            OSError,
            sqlite3.Error,
            TypeError,
            ValueError,
        ) as exc:
            logger.warning(
                "No se pudo guardar la configuración runtime: error_type=%s",
                type(exc).__name__,
            )
            self.config_status_label.setText(
                "No se pudo guardar la configuración local. "
                "Verifica los permisos y el espacio disponible e inténtalo nuevamente."
            )
            return

        self.runtime_config = updated
        self.detect_models_button.setEnabled(self._can_discover_models())
        self.security_summary_label.setText(self._security_summary(updated))
        self.config_status_label.setText("Configuración guardada.")
        self.configuration_saved.emit(updated)

    def refresh(self):
        self.status_label.setText("Consultando respaldos e integridad...")
        self._start_task("list", self.backup_service.list_backup_entries)

    @property
    def operation_in_progress(self):
        return self._task is not None and self._task.isRunning()

    def create_backup(self):
        self._start_task(
            "create",
            lambda: self.backup_service.create_backup(reason="manual"),
        )

    def verify_selected(self):
        entry = self._selected_entry()
        if entry is None:
            return
        self._start_task(
            "verify",
            lambda: self.backup_service.verify_backup(entry.path),
        )

    def restore_selected(self):
        entry = self._selected_entry()
        if entry is None or not entry.valid:
            return
        response = QMessageBox.question(
            self,
            "Confirmar restauración",
            "La restauración reemplazará la base de datos y los archivos administrados "
            "actuales.\n\nSe creará un respaldo de seguridad antes de reemplazarlos. "
            "¿Deseas continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if response != QMessageBox.StandardButton.Yes:
            return
        self._start_task(
            "restore",
            lambda: self.backup_service.restore_backup(
                entry.path,
                approved=True,
            ),
        )

    def _start_task(self, operation_name, operation):
        if self._task is not None:
            return
        self._set_busy(True)
        task = _BackupTask(operation_name, operation, self)
        task.succeeded.connect(self._on_task_succeeded)
        task.failed.connect(self._on_task_failed)
        task.finished.connect(self._on_task_finished)
        self._task = task
        task.start()

    def _on_task_succeeded(self, operation_name, result):
        if operation_name == "list":
            self._show_entries(result)
            self.status_label.setText(
                f"{len(self.entries)} respaldo(s) disponible(s)."
            )
            if self._pending_message:
                self.status_label.setText(
                    f"{self.status_label.text()}\n{self._pending_message}"
                )
                self._pending_message = None
        elif operation_name == "create":
            self._pending_message = (
                f"Respaldo manual creado: {result.path.name}."
            )
            self._refresh_after_task = True
        elif operation_name == "verify":
            self._pending_message = (
                f"Respaldo íntegro. SHA-256: {result.backup.sha256}."
            )
            self._refresh_after_task = True
        elif operation_name == "restore":
            self._pending_message = (
                "Restauración completada. Respaldo de seguridad creado: "
                f"{result.safety_backup.path.name}."
            )
            self.restoration_completed.emit(result)
            self._refresh_after_task = True
        elif operation_name == "automatic" and result is not None:
            self._pending_message = (
                f"Respaldo automático creado: {result.path.name}."
            )
            self._refresh_after_task = True

    def _on_task_failed(self, operation_name, message):
        labels = {
            "list": "consultar los respaldos",
            "create": "crear el respaldo",
            "automatic": "crear el respaldo automático",
            "verify": "verificar el respaldo",
            "restore": "restaurar el respaldo",
        }
        self.status_label.setText(
            f"No se pudo {labels[operation_name]}: {message}"
        )

    def _on_task_finished(self):
        operation_name = self._task.operation_name
        self._task = None
        self._set_busy(False)
        if self._refresh_after_task:
            self._refresh_after_task = False
            QTimer.singleShot(0, self.refresh)
        elif (
            operation_name == "list"
            and self._startup_backup_check_pending
        ):
            QTimer.singleShot(0, self._check_automatic_backup)
        elif operation_name == "automatic":
            self._startup_backup_check_pending = False

    def _check_automatic_backup(self):
        self._start_task(
            "automatic",
            self.backup_service.create_automatic_backup_if_due,
        )

    def _show_entries(self, entries):
        self.entries = list(entries)
        self.backup_table.setRowCount(len(self.entries))
        for row, entry in enumerate(self.entries):
            date_label = self._format_date(entry.created_at)
            reason_label = self._format_reason(entry.reason)
            integrity_label = "Íntegro" if entry.valid else "No íntegro"
            values = (
                date_label,
                f"{entry.size_bytes:,} bytes",
                reason_label,
                integrity_label,
                entry.path.name,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, row)
                if column == 3 and not entry.valid:
                    item.setToolTip("El archivo no superó la verificación de integridad.")
                elif column == 4:
                    item.setToolTip("Archivo de respaldo almacenado localmente.")
                elif column == 3 and entry.backup is not None:
                    item.setToolTip(f"SHA-256: {entry.backup.sha256}")
                self.backup_table.setItem(row, column, item)
        if self.entries:
            self.backup_table.selectRow(0)
        self._update_action_state()

    def _selected_entry(self):
        row = self.backup_table.currentRow()
        if 0 <= row < len(self.entries):
            return self.entries[row]
        return None

    def _update_action_state(self):
        entry = self._selected_entry()
        can_select = entry is not None
        self.verify_button.setEnabled(can_select and self._task is None)
        self.restore_button.setEnabled(
            can_select and entry.valid and self._task is None
        )

    def _set_busy(self, busy):
        self.create_button.setEnabled(
            not busy and self.manual_backups_enabled
        )
        self.backup_interval_input.setEnabled(not busy)
        self.backup_retention_input.setEnabled(not busy)
        self.save_config_button.setEnabled(not busy)
        self.refresh_button.setEnabled(not busy)
        self.backup_table.setEnabled(not busy)
        if busy:
            self.verify_button.setEnabled(False)
            self.restore_button.setEnabled(False)
        else:
            self._update_action_state()

    @staticmethod
    def _format_date(value):
        if value is None:
            return "Desconocida"
        try:
            return datetime.fromisoformat(value).astimezone().strftime(
                "%Y-%m-%d %H:%M:%S"
            )
        except ValueError:
            return value

    @staticmethod
    def _format_reason(value):
        return {
            "manual": "Manual",
            "automatic": "Automático",
            "pre_restore": "Seguridad previa",
        }.get(value, "Desconocido")
