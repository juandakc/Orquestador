"""Diálogo guiado para inspeccionar y preparar una fuente tabular."""

import logging
import re
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QGroupBox,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.ai import AIDataInterpretation, CancellationToken
from core.ai.errors import AIGatewayError
from core.ingestion.preparation import PreparationStatus
from core.ingestion.semantic_mapping import (
    ColumnMapping,
    ColumnRelationship,
    SemanticMappingSuggester,
)
from ui.table_style import configure_data_table
from ui.error_messages import safe_error_message
from ui.theme import CONTROL_SPACING, DIALOG_CONTENT_MARGINS


logger = logging.getLogger(__name__)
_ACTIVE_INTERPRETATION_WORKERS = set()


SEMANTIC_TYPES = (
    "text",
    "number",
    "date",
    "datetime",
    "currency",
    "percentage",
    "boolean",
    "identifier",
    "payment_status",
    "unknown",
)
ROLES = ("dimension", "measure", "identifier", "ignore")


class _InterpretationWorkerSignals(QObject):
    succeeded = Signal(int, object)
    failed = Signal(int, str)
    finished = Signal(int)


class _InterpretationWorker(QRunnable):
    def __init__(
        self,
        interpreter,
        dataset,
        profile,
        generation,
        cancellation,
    ):
        super().__init__()
        self.interpreter = interpreter
        self.dataset = dataset
        self.profile = profile
        self.generation = generation
        self.cancellation = cancellation
        self.signals = _InterpretationWorkerSignals()

    @Slot()
    def run(self):
        try:
            result = self.interpreter.interpret(
                self.dataset,
                self.profile,
                cancellation=self.cancellation,
            )
        except (AIGatewayError, ValueError) as exc:
            if not self.cancellation.cancelled:
                self.signals.failed.emit(self.generation, str(exc))
        except Exception as exc:
            logger.error(
                "Unexpected data interpretation failure error_type=%s",
                type(exc).__name__,
            )
            if not self.cancellation.cancelled:
                self.signals.failed.emit(
                    self.generation,
                    "Ocurrió un error inesperado al interpretar el archivo.",
                )
        else:
            if not self.cancellation.cancelled:
                self.signals.succeeded.emit(self.generation, result)
        finally:
            try:
                if not self.cancellation.cancelled:
                    self.signals.finished.emit(self.generation)
            finally:
                _ACTIVE_INTERPRETATION_WORKERS.discard(self)


class PreparationDialog(QDialog):
    """Permite confirmar hoja, encabezado y semántica sin alterar la fuente."""

    preparation_completed = Signal(object)
    draft_changed = Signal()
    interpretation_finished = Signal(object)

    def __init__(
        self,
        preparation_service,
        source_file_service,
        source_file,
        parent=None,
        *,
        embedded=False,
        ai_interpreter=None,
    ):
        super().__init__(parent)
        self.embedded = embedded
        self.preparation_service = preparation_service
        self.source_file_service = source_file_service
        self.source_file = source_file
        self.ai_interpreter = ai_interpreter
        self.preparation_result = None
        self._sheet_metadata = {}
        self._mapping_suggestions = ()
        self._data_interpretation = None
        self._interpretation_summary = ""
        self._interpretation_source = None
        self._interpretation_warnings = ()
        self._column_relationships = ()
        self._interpretation_pending = False
        self._interpretation_generation = 0
        self._interpretation_cancellation = None
        self._interpretation_tasks = {}
        self._restore_in_progress = False
        self._header_confirmed = False
        self._preview_selection = None
        self._setting_selection = False
        self._has_pending_mappings = False

        self.setWindowTitle(f"Revisar archivo · {source_file.original_name}")
        if embedded:
            self.setWindowFlags(Qt.WindowType.Widget)
            self.setMinimumSize(0, 0)
        else:
            self.setMinimumSize(760, 560)
            self.resize(980, 720)

        outer_layout = QVBoxLayout(self)
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName("preparationScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.scroll_area.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(28, 22, 28, 24)
        layout.setSpacing(12)

        self.review_heading = QLabel("¿Esta es la información que deseas analizar?")
        self.review_heading.setObjectName("sectionTitle")
        self.description_label = QLabel(
            "Orquestador detectó la estructura del archivo y propone automáticamente "
            "cómo interpretar tus datos."
        )
        self.description_label.setObjectName("muted")
        self.description_label.setWordWrap(True)
        layout.addWidget(self.review_heading)
        layout.addWidget(self.description_label)

        self.file_summary = QLabel()
        self.file_summary.setObjectName("fileSummary")
        self.file_summary.setWordWrap(True)
        self.file_summary.setText(
            f"{self.source_file.original_name}\nArchivo listo para revisar"
        )
        layout.addWidget(self.file_summary)

        self.sheet_summary = QLabel("Hoja: pendiente de inspección")
        self.sheet_summary.setObjectName("muted")
        layout.addWidget(self.sheet_summary)
        self.sheet_combo = QComboBox()
        self.sheet_combo.setAccessibleName("Hoja del archivo")
        self.sheet_combo.setPlaceholderText("Selecciona una hoja")
        self.sheet_combo.hide()
        layout.addWidget(self.sheet_combo)

        self.preview_heading = QLabel("Vista previa")
        self.preview_heading.setObjectName("sectionTitle")
        layout.addWidget(self.preview_heading)
        self.preview_table = QTableWidget(0, 0)
        configure_data_table(self.preview_table)
        self.preview_table.setAccessibleName("Vista previa de los datos del archivo")
        self.preview_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.preview_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.preview_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.preview_table.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.preview_table.setMinimumHeight(190)
        self.preview_table.setMaximumHeight(300)
        layout.addWidget(self.preview_table)

        self.header_ambiguity_label = QLabel()
        self.header_ambiguity_label.setWordWrap(True)
        self.header_ambiguity_label.setObjectName("workflowWarning")
        self.header_ambiguity_label.hide()
        layout.addWidget(self.header_ambiguity_label)
        self.header_confirmation = QCheckBox()
        self.header_confirmation.hide()
        layout.addWidget(self.header_confirmation)
        self.change_header_button = QPushButton("Cambiar fila de encabezados")
        self.change_header_button.hide()
        layout.addWidget(self.change_header_button, alignment=Qt.AlignmentFlag.AlignLeft)

        self.ambiguous_section = QWidget()
        ambiguous_layout = QVBoxLayout(self.ambiguous_section)
        ambiguous_layout.setContentsMargins(0, 4, 0, 4)
        ambiguous_layout.setSpacing(8)
        self.ambiguous_mapping_label = QLabel("Necesitamos confirmar algunos datos")
        self.ambiguous_mapping_label.setObjectName("sectionTitle")
        ambiguous_layout.addWidget(self.ambiguous_mapping_label)
        self.ambiguous_instructions = QLabel(
            "La IA no pudo resolver estas dudas con la evidencia disponible. "
            "Responde solo las preguntas señaladas."
        )
        self.ambiguous_instructions.setObjectName("muted")
        self.ambiguous_instructions.setWordWrap(True)
        ambiguous_layout.addWidget(self.ambiguous_instructions)
        self.ambiguous_fields_widget = QWidget()
        self.ambiguous_fields_layout = QVBoxLayout(self.ambiguous_fields_widget)
        self.ambiguous_fields_layout.setContentsMargins(0, 0, 0, 0)
        self.ambiguous_fields_layout.setSpacing(6)
        ambiguous_layout.addWidget(self.ambiguous_fields_widget)
        self._ambiguous_controls = {}
        self.ambiguous_section.hide()
        layout.addWidget(self.ambiguous_section)

        self.interpretation_label = QLabel(
            "Carga un archivo para revisar su estructura."
        )
        self.interpretation_label.setWordWrap(True)
        self.interpretation_label.setObjectName("workflowStatus")
        layout.addWidget(self.interpretation_label)
        self.interpretation_summary_label = QLabel()
        self.interpretation_summary_label.setObjectName("muted")
        self.interpretation_summary_label.setWordWrap(True)
        self.interpretation_summary_label.hide()
        layout.addWidget(self.interpretation_summary_label)

        self.advanced_toggle = QPushButton("Opciones avanzadas")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setObjectName("advancedToggle")
        layout.addWidget(self.advanced_toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        self.advanced_panel = QGroupBox()
        self.advanced_panel.setTitle("")
        self.advanced_panel.hide()
        advanced_layout = QVBoxLayout(self.advanced_panel)
        advanced_layout.setContentsMargins(12, 12, 12, 12)
        advanced_layout.setSpacing(CONTROL_SPACING)

        self.status_label = QLabel("Inspecciona el archivo para revisar sus hojas.")
        self.status_label.setWordWrap(True)
        self.inspect_button = QPushButton("Inspeccionar archivo")
        self.inspect_button.setObjectName("primaryButton")
        self.header_row_spin = QSpinBox()
        self.header_row_spin.setRange(0, 1)
        self.header_row_spin.setValue(0)
        self.header_hint_label = QLabel(
            "La fila de encabezado debe seleccionarse explícitamente."
        )
        self.header_hint_label.setWordWrap(True)
        self.build_button = QPushButton("Construir dataset")
        self.build_button.setEnabled(False)
        self.profile_label = QLabel("Todavía no se ha construido un dataset.")
        self.profile_label.setWordWrap(True)
        self.quality_list = QListWidget()
        self.mapping_table = QTableWidget(0, 6)
        configure_data_table(self.mapping_table)
        self.mapping_table.setHorizontalHeaderLabels(
            ("Columna fuente", "Nombre semántico", "Tipo", "Rol", "Moneda ISO", "Confirmar")
        )
        self.mapping_table.horizontalHeader().setStretchLastSection(True)
        self.mapping_table.setMaximumHeight(320)
        self.validate_button = QPushButton("Confirmar mappings")
        self.validate_button.setObjectName("primaryButton")
        self.validate_button.setEnabled(False)
        self.close_button = QPushButton("Volver a archivos" if embedded else "Cerrar")

        selection = QWidget()
        selection_layout = QFormLayout(selection)
        selection_layout.addRow("Fila de encabezado", self.header_row_spin)
        selection_layout.addRow("", self.header_hint_label)
        selection_layout.addRow("", self.build_button)
        advanced_layout.addWidget(self.status_label)
        advanced_layout.addWidget(self.inspect_button)
        advanced_layout.addWidget(selection)
        advanced_layout.addWidget(self.profile_label)
        advanced_layout.addWidget(self.quality_list)
        advanced_layout.addWidget(self.mapping_table)
        advanced_layout.addWidget(self.validate_button)
        layout.addWidget(self.advanced_panel)
        layout.addStretch(1)

        self.scroll_area.setWidget(content)
        outer_layout.addWidget(self.scroll_area, 1)

        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(self.close_button)
        if embedded:
            self.close_button.hide()
        outer_layout.addLayout(actions)

        if embedded:
            self.inspect_button.hide()
            self.build_button.hide()
            self.validate_button.hide()

        self.inspect_button.clicked.connect(self.inspect_source)
        self.sheet_combo.currentIndexChanged.connect(self._on_sheet_changed)
        self.build_button.clicked.connect(self.build_dataset)
        self.validate_button.clicked.connect(self.validate_mappings)
        self.close_button.clicked.connect(self.accept)
        self.header_row_spin.valueChanged.connect(self._on_header_changed)
        self.header_confirmation.toggled.connect(self._on_header_confirmation_changed)
        self.change_header_button.clicked.connect(self._toggle_header_selection)
        self.advanced_toggle.toggled.connect(self._toggle_advanced)
        self.sheet_combo.currentIndexChanged.connect(self._emit_draft_changed)

    def closeEvent(self, event):
        self._cancel_interpretation()
        super().closeEvent(event)

    def inspect_source(self):
        """Inspecciona la fuente y prepara una vista previa de la mejor propuesta."""
        try:
            path = self.source_file_service.path_for(self.source_file)
            self.preparation_result = self.preparation_service.prepare(
                path,
                expected_sha256=self.source_file.sha256,
                source_display_name=self.source_file.original_name,
            )
        except (OSError, ValueError) as exc:
            self.status_label.setText(
                "No se pudo inspeccionar el archivo: "
                + safe_error_message(
                    exc,
                    "Verifica que el archivo siga disponible y tengas permisos de lectura.",
                )
            )
            return None

        self.sheet_combo.blockSignals(True)
        self.sheet_combo.clear()
        self._sheet_metadata.clear()
        for sheet in self.preparation_result.sheets:
            self._sheet_metadata[sheet.name] = sheet
            self.sheet_combo.addItem(
                f"{sheet.name} · {sheet.row_count} filas · {sheet.column_count} columnas",
                sheet.name,
            )
        self.sheet_combo.setVisible(self.sheet_combo.count() > 1)
        recommended_sheet = max(
            self.preparation_result.sheets,
            key=lambda sheet: (
                sheet.visibility == "visible",
                max(
                    (candidate.score for candidate in sheet.header_detection.candidates),
                    default=0,
                ),
                sheet.row_count,
                sheet.column_count,
            ),
            default=None,
        )
        selected_index = (
            self.sheet_combo.findData(recommended_sheet.name)
            if recommended_sheet is not None
            else -1
        )
        self.sheet_combo.setCurrentIndex(selected_index)
        self.sheet_combo.blockSignals(False)
        self.quality_list.clear()
        self.file_summary.setText(
            f"{self._format_icon(self.source_file.original_name)}  "
            f"{self.source_file.original_name}\n"
            "La estructura se revisará sin modificar el archivo original."
        )
        if recommended_sheet is None:
            self.sheet_summary.setText("No se detectaron hojas con datos.")
            self._clear_preview()
            self.status_label.setText("No se detectó una hoja tabular.")
            self.interpretation_label.setText(
                "Encontramos información que necesita revisión."
            )
            self._header_confirmed = False
            self.draft_changed.emit()
            return self.preparation_result

        self._apply_sheet_selection(recommended_sheet.name)
        self.draft_changed.emit()
        return self.preparation_result

    def _on_sheet_changed(self, index):
        sheet_name = self.sheet_combo.itemData(index) if index >= 0 else None
        self._apply_sheet_selection(sheet_name)

    def _apply_sheet_selection(self, sheet_name):
        sheet = self._sheet_metadata.get(sheet_name)
        self._cancel_interpretation()
        self._clear_preview()
        self.mapping_table.setRowCount(0)
        self._mapping_suggestions = ()
        self.validate_button.setEnabled(False)
        if sheet is None:
            self.sheet_summary.setText("Selecciona una hoja para revisar.")
            self.header_confirmation.hide()
            self.change_header_button.hide()
            return

        self.sheet_summary.setText(
            f"Hoja: {sheet.name} · {sheet.row_count} filas · {sheet.column_count} columnas"
        )
        detection = sheet.header_detection
        recommended_row = detection.recommended_row_number or 0
        self._setting_selection = True
        self.header_row_spin.blockSignals(True)
        self.header_row_spin.setMaximum(max(sheet.row_count, 1))
        self.header_row_spin.setValue(recommended_row)
        self.header_row_spin.blockSignals(False)
        self._setting_selection = False
        self._header_confirmed = (
            recommended_row > 0
            and detection.confidence == "high"
            and not detection.ambiguous
        )
        requires_header_confirmation = (
            recommended_row > 0 and not self._header_confirmed
        )
        self.header_confirmation.setText(
            f"Usar la fila {recommended_row} como encabezado"
            if recommended_row > 0
            else "Confirmo la fila seleccionada como encabezado"
        )
        self.header_confirmation.blockSignals(True)
        self.header_confirmation.setChecked(self._header_confirmed)
        self.header_confirmation.blockSignals(False)
        self.header_confirmation.setVisible(requires_header_confirmation)
        self.header_ambiguity_label.setVisible(requires_header_confirmation)
        if requires_header_confirmation:
            self.header_ambiguity_label.setText(
                "No estamos completamente seguros de que esta sea la fila de encabezados."
            )
        self.change_header_button.setVisible(recommended_row > 0)
        candidates = ", ".join(
            f"fila {candidate.row_number}"
            for candidate in detection.candidates[:5]
        )
        self.header_hint_label.setText(
            f"Filas candidatas: {candidates or 'ninguna'}. {detection.reason}"
        )
        if recommended_row > 0:
            self.build_dataset()
        else:
            self.status_label.setText(
                "No se detectó una fila de encabezados. Elige una en opciones avanzadas."
            )
            self.interpretation_label.setText(
                "Encontramos información que necesita revisión."
            )
        self._emit_draft_changed()

    def _on_header_changed(self, value):
        if self._setting_selection:
            return
        self._header_confirmed = value > 0
        if self.header_confirmation.isVisible():
            self.header_confirmation.setChecked(self._header_confirmed)
        self.build_dataset()

    def _on_header_confirmation_changed(self, checked):
        self._header_confirmed = bool(checked)
        self._refresh_interpretation_state()
        self._emit_draft_changed()

    def _toggle_header_selection(self):
        self.advanced_toggle.setChecked(True)
        self.header_row_spin.setFocus()

    def _toggle_advanced(self, expanded):
        self.advanced_panel.setVisible(expanded)
        self.advanced_toggle.setText(
            "Ocultar opciones avanzadas" if expanded else "Opciones avanzadas"
        )

    @staticmethod
    def _format_icon(file_name):
        suffix = Path(file_name).suffix.casefold()
        return "XLS" if suffix in {".xls", ".xlsx", ".xlsm"} else "CSV"

    def _clear_preview(self):
        self.preview_table.clear()
        self.preview_table.setRowCount(0)
        self.preview_table.setColumnCount(0)
        self._preview_selection = None

    @property
    def can_continue(self):
        result = self.preparation_result
        if (
            self._interpretation_pending
            or result is None
            or result.dataset is None
            or self._preview_selection
            != (result.dataset.sheet_name, result.dataset.header_row_number)
            or not self._header_confirmed
        ):
            return False
        mappings = self._collect_mappings(approve_suggestions=True)
        return self.preparation_service.validate_mappings(
            result.dataset,
            mappings,
        ).valid

    @property
    def interpretation_pending(self):
        return self._interpretation_pending

    def pending_confirmations(self):
        pending = []
        result = self.preparation_result
        if result is None or result.dataset is None:
            return ()
        if not self.header_confirmation.isHidden() and not self._header_confirmed:
            pending.append("Confirmar la fila de encabezados")
        for controls in self._ambiguous_controls.values():
            if not controls["widget"].isHidden():
                row = controls["row"]
                column = result.dataset.columns[row]
                pending.append(
                    f"{column.display_label}: {self._mapping_suggestions[row].reason}"
                )
        return tuple(pending)

    def _collect_mappings(self, *, approve_suggestions=False):
        mappings = []
        if self.preparation_result is None or self.preparation_result.dataset is None:
            return ()
        for row, column in enumerate(self.preparation_result.dataset.columns):
            name_input = self.mapping_table.cellWidget(row, 1)
            type_combo = self.mapping_table.cellWidget(row, 2)
            role_combo = self.mapping_table.cellWidget(row, 3)
            currency_input = self.mapping_table.cellWidget(row, 4)
            confirmation = self.mapping_table.cellWidget(row, 5)
            suggestion = self._mapping_suggestions[row]
            role = role_combo.currentText()
            semantic_name = None if role == "ignore" else name_input.text().strip()
            semantic_type = "unknown" if role == "ignore" else type_combo.currentText()
            currency = (
                None
                if role == "ignore"
                else currency_input.text().strip() or None
            )
            unchanged_suggestion = (
                semantic_name == suggestion.mapping.semantic_name
                and semantic_type == suggestion.mapping.semantic_type
                and role == suggestion.mapping.role
                and currency == suggestion.mapping.currency
            )
            automatic = bool(
                (approve_suggestions or suggestion.mapping.decision_source == "ai")
                and not suggestion.requires_confirmation
                and suggestion.mapping.approved_automatically
                and unchanged_suggestion
                and not confirmation.isChecked()
            )
            user_adjusted = not unchanged_suggestion
            mappings.append(
                ColumnMapping(
                    column_id=column.id,
                    semantic_name=semantic_name,
                    semantic_type=semantic_type,
                    role=role,
                    confirmed_by_user=confirmation.isChecked(),
                    currency=currency,
                    approved_automatically=automatic,
                    decision_source=(
                        suggestion.mapping.decision_source
                        if automatic
                        else "user"
                    ),
                    interpretation=(
                        "Interpretación ajustada por el usuario."
                        if user_adjusted and confirmation.isChecked()
                        else suggestion.mapping.interpretation
                    ),
                    evidence=(
                        ("Ajuste confirmado por el usuario.",)
                        if user_adjusted and confirmation.isChecked()
                        else suggestion.mapping.evidence
                    ),
                    confidence=(
                        "unknown"
                        if user_adjusted and confirmation.isChecked()
                        else suggestion.mapping.confidence
                    ),
                    warnings=(
                        ()
                        if user_adjusted and confirmation.isChecked()
                        else suggestion.mapping.warnings
                    ),
                    ambiguities=(
                        ()
                        if confirmation.isChecked()
                        else suggestion.mapping.ambiguities
                    ),
                    related_column_ids=(
                        ()
                        if user_adjusted and confirmation.isChecked()
                        else suggestion.mapping.related_column_ids
                    ),
                )
            )
        return tuple(mappings)

    def _on_mapping_changed(self, *_):
        self._refresh_ambiguous_mappings()
        self._refresh_interpretation_state()

    def _mapping_selections_valid(self):
        result = self.preparation_result
        if result is None or result.dataset is None or not self._mapping_suggestions:
            return False
        return self.preparation_service.validate_mappings(
            result.dataset,
            self._collect_mappings(approve_suggestions=True),
        ).valid

    def build_dataset(self):
        """Construye el dataset, muestra su vista previa e inicia interpretación automática."""
        self._cancel_interpretation()
        self._data_interpretation = None
        self._interpretation_summary = ""
        self._interpretation_source = None
        self._interpretation_warnings = ()
        self._column_relationships = ()
        self.interpretation_summary_label.clear()
        self.interpretation_summary_label.hide()
        self._clear_preview()
        self.mapping_table.setRowCount(0)
        self._mapping_suggestions = ()
        self._emit_draft_changed()
        sheet_name = self.sheet_combo.currentData()
        header_row = self.header_row_spin.value()
        if not sheet_name:
            self.status_label.setText("Selecciona explícitamente una hoja.")
            return None
        if header_row < 1:
            self.status_label.setText("Indica una fila de encabezado mayor que cero.")
            return None

        try:
            path = self.source_file_service.path_for(self.source_file)
            self.preparation_result = self.preparation_service.prepare(
                path,
                selected_sheet_name=sheet_name,
                header_row_number=header_row,
                expected_sha256=self.source_file.sha256,
                source_display_name=self.source_file.original_name,
            )
        except (OSError, ValueError) as exc:
            self.status_label.setText(
                "No se pudo construir el dataset: "
                + safe_error_message(
                    exc,
                    "Verifica la disponibilidad del archivo y vuelve a intentarlo.",
                )
            )
            return None

        if self.preparation_result.dataset is None:
            self.status_label.setText(
                "No se construyó el dataset. Revisa la hoja y la fila seleccionadas."
            )
            return self.preparation_result

        self.profile_label.setText(
            f"{self.preparation_result.dataset.row_count} filas · "
            f"{len(self.preparation_result.dataset.columns)} columnas · "
            f"{self.preparation_result.dataset.blank_row_count} filas vacías conservadas · "
            f"Hoja: {sheet_name} · Encabezado: {header_row}"
        )
        self._show_quality_findings()
        self._build_mapping_table()
        self._render_preview()
        self._preview_selection = (sheet_name, header_row)
        self.validate_button.setEnabled(True)
        self.status_label.setText(
            "Vista previa actualizada para la hoja y encabezado seleccionados."
        )
        self.file_summary.setText(
            f"{self._format_icon(self.source_file.original_name)}  "
            f"{self.source_file.original_name}\n"
            f"{self._sheet_metadata[sheet_name].row_count} filas · "
            f"{len(self.preparation_result.dataset.columns)} columnas"
        )
        self._refresh_ambiguous_mappings()
        self._set_rules_interpretation()
        if not self._restore_in_progress:
            self._start_ai_interpretation()
        self._refresh_interpretation_state()
        self.draft_changed.emit()
        return self.preparation_result

    def _cancel_interpretation(self):
        self._interpretation_generation += 1
        self._interpretation_pending = False
        if self._interpretation_cancellation is not None:
            self._interpretation_cancellation.cancel()
            self._interpretation_cancellation = None

    def _set_rules_interpretation(self, warning=None):
        result = self.preparation_result
        if result is None or result.dataset is None:
            return
        counts = {}
        labels = {
            "measure": "medidas",
            "dimension": "campos descriptivos",
            "identifier": "identificadores",
        }
        for suggestion in self._mapping_suggestions:
            label = labels.get(suggestion.mapping.role, "otros campos")
            counts[label] = counts.get(label, 0) + 1
        summary_parts = [
            f"{count} {label}"
            for label, count in counts.items()
        ]
        self._interpretation_summary = (
            f"Revisión automática basada en encabezados y valores: "
            f"{', '.join(summary_parts)}."
            if summary_parts
            else "No se pudo resumir la estructura del archivo."
        )
        self._interpretation_source = "rules"
        if warning:
            self._interpretation_warnings = (warning,)
        elif self.ai_interpreter is None:
            self._interpretation_warnings = (
                "La IA local no está configurada; se usaron reglas y perfiles deterministas.",
            )
        else:
            self._interpretation_warnings = ()
        self._column_relationships = ()
        self._show_interpretation_summary()

    def _start_ai_interpretation(self):
        if self.ai_interpreter is None:
            self._refresh_interpretation_state()
            return
        try:
            configured = self.ai_interpreter.is_configured()
        except Exception as exc:
            logger.error(
                "Could not read AI configuration error_type=%s",
                type(exc).__name__,
            )
            self._set_rules_interpretation(
                "No se pudo leer la configuración de IA local; "
                "se conservaron las propuestas deterministas."
            )
            return
        if not configured:
            self._interpretation_warnings = (
                "La IA local no está configurada; se usaron reglas y perfiles deterministas.",
            )
            self._show_interpretation_summary()
            self._refresh_interpretation_state()
            return

        result = self.preparation_result
        if result is None or result.dataset is None or result.profile is None:
            return
        self._interpretation_pending = True
        self.interpretation_summary_label.hide()
        self._interpretation_cancellation = CancellationToken()
        generation = self._interpretation_generation
        worker = _InterpretationWorker(
            self.ai_interpreter,
            result.dataset,
            result.profile,
            generation,
            self._interpretation_cancellation,
        )
        worker.signals.succeeded.connect(self._apply_ai_interpretation)
        worker.signals.failed.connect(self._ai_interpretation_failed)
        worker.signals.finished.connect(self._interpretation_task_finished)
        self._interpretation_tasks[generation] = worker
        _ACTIVE_INTERPRETATION_WORKERS.add(worker)
        self.interpretation_label.setText(
            "Orquestador está interpretando una muestra del archivo."
        )
        self.interpretation_label.setProperty("status", "working")
        self.interpretation_label.show()
        self.draft_changed.emit()
        QThreadPool.globalInstance().start(worker)

    def _apply_ai_interpretation(self, generation, interpretation):
        if (
            generation != self._interpretation_generation
            or not isinstance(interpretation, AIDataInterpretation)
        ):
            return
        if len(interpretation.suggestions) != self.mapping_table.rowCount():
            self._ai_interpretation_failed(
                generation,
                "La IA no interpretó todas las columnas del archivo.",
            )
            return
        self._data_interpretation = interpretation
        self._mapping_suggestions = interpretation.suggestions
        self._interpretation_summary = interpretation.summary
        self._interpretation_source = "ai"
        self._interpretation_warnings = interpretation.warnings
        self._column_relationships = interpretation.relationships
        for row, suggestion in enumerate(self._mapping_suggestions):
            mapping = suggestion.mapping
            name_input = self.mapping_table.cellWidget(row, 1)
            type_combo = self.mapping_table.cellWidget(row, 2)
            role_combo = self.mapping_table.cellWidget(row, 3)
            currency_input = self.mapping_table.cellWidget(row, 4)
            confirmation = self.mapping_table.cellWidget(row, 5)
            for widget in (
                name_input,
                type_combo,
                role_combo,
                currency_input,
                confirmation,
            ):
                widget.blockSignals(True)
            name_input.setText(mapping.semantic_name or "")
            type_combo.setCurrentText(mapping.semantic_type)
            role_combo.setCurrentText(mapping.role)
            currency_input.setText(mapping.currency or "")
            confirmation.setChecked(False)
            confirmation.setText(
                "Revisar" if suggestion.requires_confirmation else "IA validada"
            )
            confirmation.setToolTip(suggestion.reason)
            for widget in (
                name_input,
                type_combo,
                role_combo,
                currency_input,
                confirmation,
            ):
                widget.blockSignals(False)
        self._interpretation_pending = False
        self._build_ambiguous_controls()
        self._refresh_ambiguous_mappings()
        self._show_interpretation_summary()
        self._refresh_interpretation_state()
        self.interpretation_finished.emit(interpretation)
        self.draft_changed.emit()

    def _ai_interpretation_failed(self, generation, error_message):
        if generation != self._interpretation_generation:
            return
        safe_reason = safe_error_message(
            error_message,
            "No se pudo completar la interpretación con IA local.",
        )
        self._interpretation_pending = False
        self._set_rules_interpretation(
            f"No se pudo completar la interpretación con IA local ({safe_reason}); "
            "se conservaron las propuestas deterministas."
        )
        self._refresh_ambiguous_mappings()
        self._refresh_interpretation_state()
        self.interpretation_finished.emit(None)
        self.draft_changed.emit()

    def _interpretation_task_finished(self, generation):
        self._interpretation_tasks.pop(generation, None)

    def _show_interpretation_summary(self):
        if not self._interpretation_summary:
            self.interpretation_summary_label.clear()
            self.interpretation_summary_label.hide()
            return
        details = [self._interpretation_summary]
        if self._column_relationships:
            relations = "; ".join(
                f"{item.source_column_id} ↔ {item.target_column_id}: {item.meaning}"
                for item in self._column_relationships[:3]
            )
            details.append(f"Relaciones posibles: {relations}.")
        if self._interpretation_warnings:
            details.append(self._interpretation_warnings[0])
        self.interpretation_summary_label.setText(" ".join(details))
        self.interpretation_summary_label.show()

    def _render_preview(self):
        dataset = self.preparation_result.dataset
        columns = dataset.columns
        preview_rows = dataset.rows[:8]
        self.preview_table.setColumnCount(len(columns))
        self.preview_table.setHorizontalHeaderLabels(
            [column.display_label for column in columns]
        )
        self.preview_table.setRowCount(len(preview_rows))
        for row_index, row in enumerate(preview_rows):
            for column_index, value in enumerate(row.values):
                if column_index >= len(columns):
                    break
                if isinstance(value, (date, datetime)):
                    text = value.strftime("%d-%m-%Y")
                elif value is None:
                    text = ""
                else:
                    text = str(value)
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.preview_table.setItem(row_index, column_index, item)
        self.preview_table.resizeColumnsToContents()

    def _refresh_ambiguous_mappings(self):
        pending = False
        for column_id, controls in self._ambiguous_controls.items():
            row = controls["row"]
            mapping_confirmation = self.mapping_table.cellWidget(row, 5)
            is_pending = not mapping_confirmation.isChecked()
            controls["widget"].setVisible(is_pending)
            choice = controls["choice"]
            if choice.currentData() != "advanced":
                option = self._current_interpretation_option(
                    row,
                    self._mapping_suggestions[row].mapping,
                )
                option_index = choice.findData(option)
                if option_index >= 0 and choice.currentIndex() != option_index:
                    choice.blockSignals(True)
                    choice.setCurrentIndex(option_index)
                    choice.blockSignals(False)
            controls["confirmation"].blockSignals(True)
            controls["confirmation"].setChecked(not is_pending)
            controls["confirmation"].blockSignals(False)
            pending = pending or is_pending
        self._has_pending_mappings = pending
        self.ambiguous_section.setVisible(pending)

    def _refresh_interpretation_state(self):
        result = self.preparation_result
        pending_decision = (
            self._interpretation_pending
            or not self._header_confirmed
            or self._has_pending_mappings
        )
        if self._interpretation_pending:
            text = "Orquestador está interpretando una muestra del archivo."
            self.interpretation_label.setProperty("status", "working")
        elif result is None or result.dataset is None:
            text = "Encontramos información que necesita revisión."
            self.interpretation_label.setProperty("status", "warning")
        elif result.quality_report and any(
            finding.severity.casefold() == "error"
            for finding in result.quality_report.findings
        ):
            text = "Encontramos información que necesita revisión."
            self.interpretation_label.setProperty("status", "warning")
        elif pending_decision or not self._mapping_selections_valid():
            text = "Revisión pendiente."
            self.interpretation_label.setProperty("status", "warning")
        elif self._interpretation_source == "ai":
            text = "Archivo comprendido correctamente."
            self.interpretation_label.setProperty("status", "success")
        else:
            text = "Interpretación preliminar lista; la IA local no está configurada."
            self.interpretation_label.setProperty("status", "warning")
        self.interpretation_label.setText(text)
        self.interpretation_label.setVisible(
            self._interpretation_pending
            or result is None
            or result.dataset is None
            or not pending_decision
        )
        self.interpretation_label.style().unpolish(self.interpretation_label)
        self.interpretation_label.style().polish(self.interpretation_label)
        self.draft_changed.emit()

    def _show_quality_findings(self):
        self.quality_list.clear()
        for warning in self.preparation_result.warnings:
            self.quality_list.addItem(f"Advertencia: {warning}")
        report = self.preparation_result.quality_report
        if report is not None:
            for finding in report.findings:
                rows = (
                    f" · filas: {', '.join(map(str, finding.row_numbers[:10]))}"
                    if finding.row_numbers
                    else ""
                )
                self.quality_list.addItem(
                    f"{finding.severity.upper()}: {finding.message}{rows}"
                )
        if self.quality_list.count() == 0:
            self.quality_list.addItem("No se detectaron hallazgos de calidad.")

    @staticmethod
    def _suggest_semantic_name(label, column_id):
        normalized = re.sub(r"[^a-zA-Z0-9]+", "_", str(label).strip()).strip("_").lower()
        if not normalized or not normalized[0].isalpha():
            normalized = f"campo_{column_id[-4:]}"
        return normalized

    @staticmethod
    def _suggest_type(dominant_type):
        return {
            "numeric": "number",
            "text": "text",
            "date": "date",
            "datetime": "datetime",
            "boolean": "boolean",
        }.get(dominant_type, "unknown")

    def _build_mapping_table(self):
        dataset = self.preparation_result.dataset
        self._mapping_suggestions = SemanticMappingSuggester.suggest(
            dataset,
            self.preparation_result.profile,
        )
        self.mapping_table.setRowCount(len(dataset.columns))
        for row, (column, suggestion) in enumerate(
            zip(dataset.columns, self._mapping_suggestions)
        ):
            mapping = suggestion.mapping
            self.mapping_table.setItem(
                row, 0, QTableWidgetItem(column.display_label)
            )
            name_input = QLineEdit(
                mapping.semantic_name or ""
            )
            self.mapping_table.setCellWidget(row, 1, name_input)

            type_combo = QComboBox()
            type_combo.addItems(SEMANTIC_TYPES)
            type_combo.setCurrentText(mapping.semantic_type)
            self.mapping_table.setCellWidget(row, 2, type_combo)

            role_combo = QComboBox()
            role_combo.addItems(ROLES)
            role_combo.setCurrentText(mapping.role)
            self.mapping_table.setCellWidget(row, 3, role_combo)
            currency_input = QLineEdit()
            confirmation_text = (
                "Revisar"
                if suggestion.requires_confirmation
                else (
                    "IA validada"
                    if mapping.decision_source == "ai"
                    else "Regla validada"
                )
            )
            confirmation = QCheckBox(confirmation_text)
            confirmation.setToolTip(suggestion.reason)
            self.mapping_table.setCellWidget(row, 4, currency_input)
            self.mapping_table.setCellWidget(row, 5, confirmation)
            name_input.textChanged.connect(self._on_mapping_changed)
            type_combo.currentTextChanged.connect(self._on_mapping_changed)
            role_combo.currentTextChanged.connect(self._on_mapping_changed)
            currency_input.textChanged.connect(self._on_mapping_changed)
            confirmation.toggled.connect(self._on_mapping_changed)
        self.mapping_table.resizeColumnsToContents()
        self._build_ambiguous_controls()

    def _build_ambiguous_controls(self):
        while self.ambiguous_fields_layout.count():
            item = self.ambiguous_fields_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._ambiguous_controls.clear()
        self._has_pending_mappings = False
        if self.preparation_result is None or self.preparation_result.dataset is None:
            return

        dataset = self.preparation_result.dataset
        for row, (column, suggestion) in enumerate(
            zip(dataset.columns, self._mapping_suggestions)
        ):
            if not suggestion.requires_confirmation:
                continue
            row_widget = QFrame()
            row_widget.setObjectName("surface")
            row_layout = QVBoxLayout(row_widget)
            row_layout.setContentsMargins(10, 8, 10, 8)
            row_layout.setSpacing(4)

            original_label = QLabel(column.display_label)
            original_label.setObjectName("sectionTitle")
            row_layout.addWidget(original_label)
            proposal_label = QLabel(
                f"Propuesta: {suggestion.interpretation} · "
                f"Confianza {suggestion.confidence}"
            )
            proposal_label.setWordWrap(True)
            row_layout.addWidget(proposal_label)
            reason_label = QLabel(suggestion.reason)
            reason_label.setObjectName("muted")
            reason_label.setWordWrap(True)
            row_layout.addWidget(reason_label)
            if suggestion.mapping.evidence:
                evidence_label = QLabel(
                    "Evidencia: " + "; ".join(suggestion.mapping.evidence[:3])
                )
                evidence_label.setObjectName("muted")
                evidence_label.setWordWrap(True)
                row_layout.addWidget(evidence_label)

            choice_row = QHBoxLayout()
            choice = QComboBox()
            choice.setAccessibleName(
                f"Interpretación propuesta para {column.display_label}"
            )
            choice.addItem(suggestion.interpretation, "suggested")
            choice.addItem("Mantener como texto", "text")
            choice.addItem("Ignorar en el análisis", "ignore")
            choice.addItem("Cambiar detalles en Opciones avanzadas", "advanced")
            choice_row.addWidget(choice, 1)
            confirmation = QCheckBox("Confirmar interpretación")
            confirmation.setAccessibleName(
                f"Confirmar interpretación de {column.display_label}"
            )
            choice_row.addWidget(confirmation)
            row_layout.addLayout(choice_row)
            self.ambiguous_fields_layout.addWidget(row_widget)

            mapping = self._mapping_suggestions[row].mapping
            selected_option = self._current_interpretation_option(row, mapping)
            option_index = choice.findData(selected_option)
            if option_index >= 0:
                choice.setCurrentIndex(option_index)
            table_confirmation = self.mapping_table.cellWidget(row, 5)
            confirmation.setChecked(table_confirmation.isChecked())
            choice.currentIndexChanged.connect(
                lambda index, column_id=column.id, control=choice:
                self._apply_ambiguous_interpretation(column_id, control, index)
            )
            confirmation.toggled.connect(
                lambda checked, target=table_confirmation:
                target.setChecked(checked)
            )
            self._ambiguous_controls[column.id] = {
                "row": row,
                "widget": row_widget,
                "choice": choice,
                "proposal": proposal_label,
                "confirmation": confirmation,
            }

    def _current_interpretation_option(self, row, suggestion):
        role = self.mapping_table.cellWidget(row, 3).currentText()
        semantic_type = self.mapping_table.cellWidget(row, 2).currentText()
        if role == "ignore":
            return "ignore"
        if (
            semantic_type == "text"
            and role == "dimension"
            and self.mapping_table.cellWidget(row, 1).text()
            == (suggestion.semantic_name or "")
        ):
            return "text"
        if (
            semantic_type == suggestion.semantic_type
            and role == suggestion.role
            and self.mapping_table.cellWidget(row, 1).text()
            == (suggestion.semantic_name or "")
        ):
            return "suggested"
        return "advanced"

    def _apply_ambiguous_interpretation(self, column_id, choice, index):
        result = self.preparation_result
        if result is None or result.dataset is None:
            return
        row = next(
            (
                index
                for index, column in enumerate(result.dataset.columns)
                if column.id == column_id
            ),
            None,
        )
        if row is None:
            return
        selected = choice.itemData(index)
        suggestion = self._mapping_suggestions[row].mapping
        name_input = self.mapping_table.cellWidget(row, 1)
        type_combo = self.mapping_table.cellWidget(row, 2)
        role_combo = self.mapping_table.cellWidget(row, 3)
        currency_input = self.mapping_table.cellWidget(row, 4)
        confirmation = self.mapping_table.cellWidget(row, 5)

        if selected == "advanced":
            confirmation.setChecked(False)
            self.advanced_toggle.setChecked(True)
            name_input.setFocus()
            return

        for widget in (
            name_input,
            type_combo,
            role_combo,
            currency_input,
            confirmation,
        ):
            widget.blockSignals(True)
        if selected == "text":
            name_input.setText(suggestion.semantic_name or f"columna_{row + 1}")
            type_combo.setCurrentText("text")
            role_combo.setCurrentText("dimension")
            currency_input.clear()
        elif selected == "ignore":
            name_input.clear()
            type_combo.setCurrentText("unknown")
            role_combo.setCurrentText("ignore")
            currency_input.clear()
        else:
            name_input.setText(suggestion.semantic_name or "")
            type_combo.setCurrentText(suggestion.semantic_type)
            role_combo.setCurrentText(suggestion.role)
            currency_input.setText(suggestion.currency or "")
        confirmation.setChecked(False)
        for widget in (
            name_input,
            type_combo,
            role_combo,
            currency_input,
            confirmation,
        ):
            widget.blockSignals(False)
        self._on_mapping_changed()

    def confirm_interpretation(self):
        if not self.can_continue:
            self.status_label.setText(
                "Confirma la fila de encabezados y resuelve las columnas señaladas antes de continuar."
            )
            return None
        return self.validate_mappings(approve_suggestions=True)

    def validate_mappings(self, *, approve_suggestions=False):
        """Valida las interpretaciones automáticas y las decisiones humanas."""
        if self.preparation_result is None or self.preparation_result.dataset is None:
            self.status_label.setText("Primero debes construir el dataset.")
            return None

        mappings = self._collect_mappings(approve_suggestions=approve_suggestions)
        try:
            path = self.source_file_service.path_for(self.source_file)
            self.preparation_result = self.preparation_service.prepare(
                path,
                selected_sheet_name=self.preparation_result.selected_sheet_name,
                header_row_number=self.preparation_result.header_row_number,
                column_mappings=mappings,
                interpretation_summary=self._interpretation_summary,
                interpretation_source=self._interpretation_source,
                interpretation_warnings=self._interpretation_warnings,
                column_relationships=self._column_relationships,
                expected_sha256=self.source_file.sha256,
                source_display_name=self.source_file.original_name,
            )
        except (OSError, ValueError) as exc:
            self.status_label.setText(
                "No se pudieron validar los mappings: "
                + safe_error_message(
                    exc,
                    "Revisa las asignaciones de columnas e inténtalo nuevamente.",
                )
            )
            return None

        validation = self.preparation_result.mapping_validation
        self.quality_list.clear()
        if validation is not None:
            for error in validation.errors:
                self.quality_list.addItem(f"Error: {error}")
            for warning in validation.warnings:
                self.quality_list.addItem(f"Advertencia: {warning}")
        if self.preparation_result.status is PreparationStatus.READY_FOR_SEMANTIC_ANALYSIS:
            self.status_label.setText(
                "Preparación completada. La interpretación y los datos fueron validados."
            )
            self.preparation_completed.emit(self.preparation_result)
        else:
            self.status_label.setText(
                "La preparación no está lista. Corrige los errores y vuelve a confirmar."
            )
        self._refresh_interpretation_state()
        self.draft_changed.emit()
        return self.preparation_result

    def draft_state(self):
        mappings = []
        if self.preparation_result is not None:
            dataset = self.preparation_result.dataset
            for row, column in enumerate(dataset.columns if dataset is not None else ()):
                name_input = self.mapping_table.cellWidget(row, 1)
                type_combo = self.mapping_table.cellWidget(row, 2)
                role_combo = self.mapping_table.cellWidget(row, 3)
                currency_input = self.mapping_table.cellWidget(row, 4)
                confirmation = self.mapping_table.cellWidget(row, 5)
                if (
                    name_input is None
                    or type_combo is None
                    or role_combo is None
                    or currency_input is None
                    or confirmation is None
                    or row >= len(self._mapping_suggestions)
                ):
                    continue
                mappings.append(
                    {
                        "column_id": column.id,
                        "semantic_name": name_input.text(),
                        "semantic_type": type_combo.currentText(),
                        "role": role_combo.currentText(),
                        "currency": currency_input.text(),
                        "confirmed": confirmation.isChecked(),
                        "approved_automatically": (
                            self._mapping_suggestions[row].mapping.approved_automatically
                        ),
                        "decision_source": self._mapping_suggestions[row].mapping.decision_source,
                        "interpretation": self._mapping_suggestions[row].mapping.interpretation,
                        "evidence": list(self._mapping_suggestions[row].mapping.evidence),
                        "confidence": self._mapping_suggestions[row].mapping.confidence,
                        "warnings": list(self._mapping_suggestions[row].mapping.warnings),
                        "ambiguities": list(self._mapping_suggestions[row].mapping.ambiguities),
                        "related_column_ids": list(
                            self._mapping_suggestions[row].mapping.related_column_ids
                        ),
                    }
                )
        return {
            "sheet_name": (
                self.preparation_result.selected_sheet_name
                if self.preparation_result is not None
                else self.sheet_combo.currentData()
            ),
            "header_row": self.header_row_spin.value(),
            "header_confirmed": self._header_confirmed,
            "mappings": mappings,
            "interpretation_summary": self._interpretation_summary,
            "interpretation_source": self._interpretation_source,
            "interpretation_warnings": list(self._interpretation_warnings),
            "column_relationships": [
                {
                    "source_column_id": relation.source_column_id,
                    "target_column_id": relation.target_column_id,
                    "meaning": relation.meaning,
                    "evidence": list(relation.evidence),
                    "confidence": relation.confidence,
                }
                for relation in self._column_relationships
            ],
        }

    def restore_draft_state(self, state):
        if not isinstance(state, dict):
            return None
        self._restore_in_progress = True
        try:
            self.inspect_source()
            sheet_name = state.get("sheet_name")
            if not isinstance(sheet_name, str):
                return None
            sheet_index = self.sheet_combo.findData(sheet_name)
            if sheet_index < 0:
                return None
            self.sheet_combo.blockSignals(True)
            self.sheet_combo.setCurrentIndex(sheet_index)
            self.sheet_combo.blockSignals(False)
            header_row = state.get("header_row")
            if not isinstance(header_row, int) or header_row < 1:
                return None
            self.header_row_spin.blockSignals(True)
            self.header_row_spin.setValue(header_row)
            self.header_row_spin.blockSignals(False)
            result = self.build_dataset()
            if result is None or result.dataset is None:
                return result
            header_confirmed = state.get("header_confirmed")
            if isinstance(header_confirmed, bool):
                self._header_confirmed = header_confirmed
                self.header_confirmation.blockSignals(True)
                self.header_confirmation.setChecked(header_confirmed)
                self.header_confirmation.blockSignals(False)
            raw_mappings = state.get("mappings")
            mapping_state = {
                item.get("column_id"): item
                for item in raw_mappings
                if isinstance(item, dict) and isinstance(item.get("column_id"), str)
            } if isinstance(raw_mappings, list) else {}
            self._restore_interpretation_state(state, result, mapping_state)
            self._refresh_ambiguous_mappings()
            self._refresh_interpretation_state()
            if mapping_state:
                result = self.validate_mappings(approve_suggestions=True)
            elif self._interpretation_source != "ai":
                self._start_ai_interpretation()
            return result
        finally:
            self._restore_in_progress = False

    def _restore_interpretation_state(self, state, result, mapping_state):
        suggestions = list(self._mapping_suggestions)
        if result.dataset is None:
            return
        for row, column in enumerate(result.dataset.columns):
            item = mapping_state.get(column.id)
            if item is None or row >= len(suggestions):
                continue
            original = suggestions[row]
            semantic_type = item.get("semantic_type")
            role = item.get("role")
            if semantic_type not in SEMANTIC_TYPES or role not in ROLES:
                continue
            confirmed = item.get("confirmed", False)
            automatic = item.get(
                "approved_automatically",
                original.mapping.approved_automatically,
            )
            decision_source = item.get(
                "decision_source",
                original.mapping.decision_source,
            )
            if (
                type(confirmed) is not bool
                or type(automatic) is not bool
                or decision_source not in {"user", "rules", "ai"}
            ):
                continue
            evidence = self._restored_string_tuple(
                item.get("evidence"),
                original.mapping.evidence,
            )
            warnings = self._restored_string_tuple(
                item.get("warnings"),
                original.mapping.warnings,
            )
            ambiguities = self._restored_string_tuple(
                item.get("ambiguities"),
                original.mapping.ambiguities,
            )
            related_ids = self._restored_string_tuple(
                item.get("related_column_ids"),
                original.mapping.related_column_ids,
            )
            interpretation = item.get(
                "interpretation",
                original.mapping.interpretation,
            )
            confidence = item.get("confidence", original.mapping.confidence)
            if (
                not isinstance(interpretation, str)
                or confidence not in {"unknown", "low", "medium", "high", "baja", "media", "alta"}
            ):
                continue
            semantic_name = item.get("semantic_name")
            currency = item.get("currency")
            if semantic_name is not None and not isinstance(semantic_name, str):
                continue
            if currency == "":
                currency = None
            if currency is not None and not isinstance(currency, str):
                continue
            mapping = replace(
                original.mapping,
                semantic_name=semantic_name,
                semantic_type=semantic_type,
                role=role,
                confirmed_by_user=confirmed,
                currency=currency,
                approved_automatically=automatic,
                decision_source=decision_source,
                interpretation=interpretation,
                evidence=evidence,
                confidence=confidence,
                warnings=warnings,
                ambiguities=ambiguities,
                related_column_ids=related_ids,
            )
            reason = "; ".join(ambiguities) or original.reason
            suggestions[row] = replace(
                original,
                mapping=mapping,
                requires_confirmation=not mapping.approved,
                reason=reason,
                interpretation=interpretation,
                confidence=confidence,
            )
            self.mapping_table.cellWidget(row, 1).setText(semantic_name or "")
            self.mapping_table.cellWidget(row, 2).setCurrentText(semantic_type)
            self.mapping_table.cellWidget(row, 3).setCurrentText(role)
            self.mapping_table.cellWidget(row, 4).setText(currency or "")
            self.mapping_table.cellWidget(row, 5).setChecked(confirmed)
        self._mapping_suggestions = tuple(suggestions)
        self._build_ambiguous_controls()

        summary = state.get("interpretation_summary")
        source = state.get("interpretation_source")
        if isinstance(summary, str) and summary.strip() and source in {"ai", "rules", "manual"}:
            self._interpretation_summary = summary[:500]
            self._interpretation_source = source
        raw_warnings = state.get("interpretation_warnings")
        if isinstance(raw_warnings, list) and all(
            isinstance(item, str) and item.strip() for item in raw_warnings
        ):
            self._interpretation_warnings = tuple(raw_warnings[:20])
        self._column_relationships = self._restore_relationships(
            state.get("column_relationships"),
            {column.id for column in result.dataset.columns},
        )
        self._show_interpretation_summary()

    @staticmethod
    def _restored_string_tuple(value, fallback):
        if not isinstance(value, list) or any(
            not isinstance(item, str) or not item.strip() for item in value
        ):
            return fallback
        return tuple(value)

    @staticmethod
    def _restore_relationships(raw, known_column_ids):
        if not isinstance(raw, list):
            return ()
        relationships = []
        for item in raw[:100]:
            if not isinstance(item, dict):
                continue
            source = item.get("source_column_id")
            target = item.get("target_column_id")
            meaning = item.get("meaning")
            evidence = item.get("evidence")
            confidence = item.get("confidence")
            if (
                not isinstance(source, str)
                or not isinstance(target, str)
                or source not in known_column_ids
                or target not in known_column_ids
                or source == target
                or not isinstance(meaning, str)
                or not meaning.strip()
                or not isinstance(evidence, list)
                or not evidence
                or any(not isinstance(value, str) or not value.strip() for value in evidence)
                or not isinstance(confidence, str)
                or confidence not in {"low", "medium", "high"}
            ):
                continue
            relationships.append(
                ColumnRelationship(
                    source,
                    target,
                    meaning,
                    tuple(evidence),
                    confidence,
                )
            )
        return tuple(relationships)

    def _emit_draft_changed(self, *_):
        self.draft_changed.emit()
