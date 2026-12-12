"""Diálogo guiado para inspeccionar y preparar una fuente tabular."""

import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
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
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.ingestion.preparation import PreparationStatus
from core.ingestion.semantic_mapping import ColumnMapping
from ui.table_style import configure_data_table
from ui.error_messages import safe_error_message


SEMANTIC_TYPE_OPTIONS = (
    ("Texto", "text"),
    ("Número", "number"),
    ("Fecha", "date"),
    ("Fecha y hora", "datetime"),
    ("Moneda", "currency"),
    ("Porcentaje", "percentage"),
    ("Sí / No", "boolean"),
    ("Identificador", "identifier"),
    ("Estado de pago", "payment_status"),
    ("Sin definir", "unknown"),
)
ROLE_OPTIONS = (
    ("Categoría", "dimension"),
    ("Valor", "measure"),
    ("Identificador", "identifier"),
    ("No usar", "ignore"),
)


class PreparationDialog(QDialog):
    """Panel embebible para confirmar hoja, encabezado y semántica."""

    preparation_ready = Signal(object)
    back_requested = Signal()
    stage_changed = Signal(int)
    state_changed = Signal()

    def __init__(self, preparation_service, source_file_service, source_file, parent=None):
        super().__init__(parent)
        self.preparation_service = preparation_service
        self.source_file_service = source_file_service
        self.source_file = source_file
        self.preparation_result = None
        self._sheet_metadata = {}
        self._preview_matches_selection = False
        self.review_stage = 1

        self.setWindowTitle(f"Preparar datos · {source_file.original_name}")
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
        layout.setSpacing(12)

        self.status_label = QLabel("Revisando el archivo...")
        self.status_label.setWordWrap(True)
        self.inspect_button = QPushButton("Inspeccionar archivo")
        self.inspect_button.hide()
        self.inspect_button.setObjectName("primaryButton")
        self.sheet_combo = QComboBox()
        self.sheet_combo.setPlaceholderText("Selecciona una hoja")
        self.header_row_spin = QSpinBox()
        self.header_row_spin.setRange(0, 1)
        self.header_row_spin.setValue(0)
        self.header_hint_label = QLabel(
            "Revisa la fila sugerida antes de generar la vista previa."
        )
        self.header_hint_label.setWordWrap(True)
        self.build_button = QPushButton("Vista previa")
        self.build_button.setEnabled(False)
        self.profile_label = QLabel("Aún no hay una vista previa.")
        self.profile_label.setWordWrap(True)
        self.quality_list = QListWidget()
        self.mapping_table = QTableWidget(0, 5)
        configure_data_table(self.mapping_table)
        self.mapping_table.setHorizontalHeaderLabels(
            ("Columna", "Nombre en el análisis", "Tipo de dato", "Uso", "Moneda")
        )
        self.mapping_table.horizontalHeader().setStretchLastSection(True)
        self.confirm_all_checkbox = QCheckBox(
            "Confirmo que las columnas están correctamente identificadas"
        )
        self.confirm_all_checkbox.setEnabled(False)
        self.validate_button = QPushButton("Confirmar y continuar")
        self.validate_button.setObjectName("primaryButton")
        self.validate_button.setEnabled(False)
        self.close_button = QPushButton("Volver")

        layout.addWidget(QLabel("Revisar archivo"))
        layout.addWidget(self.status_label)
        layout.addWidget(self.inspect_button)

        selection = QWidget()
        self.selection_panel = selection
        selection_layout = QFormLayout(selection)
        selection_layout.addRow("Hoja", self.sheet_combo)
        selection_layout.addRow("Fila sugerida", self.header_row_spin)
        selection_layout.addRow("", self.header_hint_label)
        selection_layout.addRow("", self.build_button)
        layout.addWidget(selection)

        self.preview_heading = QLabel("Vista previa y calidad")
        self.mapping_heading = QLabel("Confirmar significado de las columnas")
        layout.addWidget(self.preview_heading)
        layout.addWidget(self.profile_label)
        layout.addWidget(self.quality_list, 1)
        layout.addWidget(self.mapping_heading)
        layout.addWidget(self.mapping_table, 2)
        layout.addWidget(self.confirm_all_checkbox)
        self._set_review_stage(1)

        self.scroll_area.setWidget(content)
        outer_layout.addWidget(self.scroll_area, 1)

        actions = QHBoxLayout()
        actions.addWidget(self.validate_button)
        actions.addStretch(1)
        actions.addWidget(self.close_button)
        outer_layout.addLayout(actions)
        self.validate_button.hide()
        self.close_button.hide()
        self.build_button.hide()

        self.inspect_button.clicked.connect(self.inspect_source)
        self.sheet_combo.currentIndexChanged.connect(self._on_sheet_changed)
        self.header_row_spin.valueChanged.connect(self._on_header_changed)
        self.build_button.clicked.connect(self.build_dataset)
        self.validate_button.clicked.connect(self.validate_mappings)
        self.close_button.clicked.connect(self._request_back)
        self.sheet_combo.currentIndexChanged.connect(
            lambda *_: self.state_changed.emit()
        )
        self.header_row_spin.valueChanged.connect(
            lambda *_: self.state_changed.emit()
        )
        self.confirm_all_checkbox.toggled.connect(
            lambda *_: self.state_changed.emit()
        )
        self.inspect_source()

    def _request_back(self):
        self.hide()
        self.back_requested.emit()

    @property
    def can_build_dataset(self):
        return (
            self.review_stage == 1
            and self.sheet_combo.currentData() is not None
            and self.header_row_spin.value() >= 1
            and self.build_button.isEnabled()
        )

    @property
    def can_validate_mappings(self):
        return (
            self.review_stage == 2
            and self._preview_matches_selection
            and self.preparation_result is not None
            and self.preparation_result.dataset is not None
            and self.confirm_all_checkbox.isEnabled()
            and self.confirm_all_checkbox.isChecked()
        )

    def _set_review_stage(self, stage):
        self.review_stage = stage
        structure_visible = stage == 1
        self.selection_panel.setVisible(structure_visible)
        self.build_button.hide()
        self.preview_heading.setVisible(not structure_visible)
        self.profile_label.setVisible(not structure_visible)
        self.quality_list.setVisible(not structure_visible)
        self.mapping_heading.setVisible(not structure_visible)
        self.mapping_table.setVisible(not structure_visible)
        self.confirm_all_checkbox.setVisible(not structure_visible)
        self.state_changed.emit()
        self.stage_changed.emit(stage)

    def return_to_structure_review(self):
        if self.review_stage == 2:
            self._set_review_stage(1)
            self.status_label.setText(
                "Revisa nuevamente la hoja y la fila de encabezado antes de continuar."
            )

    def inspect_source(self):
        """Lee la fuente administrada y muestra hojas/candidatos sin elegirlos."""
        self._preview_matches_selection = False
        self._set_review_stage(1)
        self.validate_button.setEnabled(False)
        self.confirm_all_checkbox.setChecked(False)
        self.confirm_all_checkbox.setEnabled(False)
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
        self.sheet_combo.setCurrentIndex(
            0 if len(self.preparation_result.sheets) == 1 else -1
        )
        self.sheet_combo.blockSignals(False)
        self.header_row_spin.setMaximum(
            max((sheet.row_count for sheet in self.preparation_result.sheets), default=1)
        )
        self.header_row_spin.setValue(1)
        self.build_button.setEnabled(False)
        self.validate_button.setEnabled(False)
        self.mapping_table.setRowCount(0)
        self.profile_label.setText("Selecciona una hoja y una fila de encabezado.")
        self.quality_list.clear()
        if len(self.preparation_result.sheets) == 1:
            self._on_sheet_changed(0)
        self.status_label.setText(
            f"Archivo inspeccionado: {self.preparation_result.source_name}. "
            "Revisa la hoja y la fila sugeridas antes de generar la vista previa."
        )
        return self.preparation_result

    def _on_header_changed(self, value):
        self._preview_matches_selection = False
        self.validate_button.setEnabled(False)
        self.confirm_all_checkbox.setChecked(False)
        self.confirm_all_checkbox.setEnabled(False)
        self.mapping_table.setRowCount(0)
        self.profile_label.setText("Genera de nuevo la vista previa para revisar estas columnas.")

    def _on_sheet_changed(self, index):
        self._preview_matches_selection = False
        self.validate_button.setEnabled(False)
        self.confirm_all_checkbox.setChecked(False)
        self.confirm_all_checkbox.setEnabled(False)
        self.mapping_table.setRowCount(0)
        self.profile_label.setText("Genera la vista previa de la hoja seleccionada.")
        sheet_name = self.sheet_combo.itemData(index) if index >= 0 else None
        sheet = self._sheet_metadata.get(sheet_name)
        self.header_row_spin.setValue(1)
        if sheet is None:
            self.header_hint_label.setText(
                "La fila de encabezado debe seleccionarse explícitamente."
            )
            self.build_button.setEnabled(False)
            return

        self.header_row_spin.setMaximum(max(sheet.row_count, 1))
        detection = sheet.header_detection
        if detection.candidates:
            self.header_row_spin.setValue(detection.candidates[0].row_number)
        candidates = ", ".join(
            f"fila {candidate.row_number} (puntuación {candidate.score:.2f})"
            for candidate in detection.candidates[:5]
        )
        suggestion = (
            f"Candidatos sugeridos: {candidates}. "
            if candidates
            else "No se detectaron candidatos; puedes indicar una fila manualmente. "
        )
        self.header_hint_label.setText(suggestion + detection.reason)
        self.build_button.setEnabled(True)

    def build_dataset(self):
        """Construye el dataset solo después de una selección explícita."""
        sheet_name = self.sheet_combo.currentData()
        header_row = self.header_row_spin.value()
        if not sheet_name:
            self.status_label.setText("Selecciona la hoja que contiene la información.")
            return None
        if header_row < 1:
            self.status_label.setText("Indica la fila donde comienzan los encabezados.")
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
                "No se pudo generar la vista previa: "
                + safe_error_message(
                    exc,
                    "Verifica la disponibilidad del archivo y vuelve a intentarlo.",
                )
            )
            return None

        if self.preparation_result.dataset is None:
            self.status_label.setText(
                "No se pudo generar la vista previa. Revisa la hoja y la fila seleccionadas."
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
        self._preview_matches_selection = True
        self._set_review_stage(2)
        self.confirm_all_checkbox.setChecked(False)
        self.confirm_all_checkbox.setEnabled(True)
        self.validate_button.setEnabled(True)
        self.status_label.setText(
            "Vista previa lista. Revisa las columnas y confirma cómo deben interpretarse."
        )
        self.state_changed.emit()
        return self.preparation_result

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
        profiles = {profile.column_id: profile for profile in self.preparation_result.profile.columns}
        self.mapping_table.setRowCount(len(dataset.columns))
        for row, column in enumerate(dataset.columns):
            profile = profiles[column.id]
            self.mapping_table.setItem(
                row, 0, QTableWidgetItem(column.display_label)
            )
            name_input = QLineEdit(
                self._suggest_semantic_name(column.display_label, column.id)
            )
            self.mapping_table.setCellWidget(row, 1, name_input)

            type_combo = QComboBox()
            for label, value in SEMANTIC_TYPE_OPTIONS:
                type_combo.addItem(label, value)
            type_combo.setCurrentIndex(
                type_combo.findData(self._suggest_type(profile.dominant_type))
            )
            self.mapping_table.setCellWidget(row, 2, type_combo)

            role_combo = QComboBox()
            for label, value in ROLE_OPTIONS:
                role_combo.addItem(label, value)
            suggested_role = (
                "measure" if profile.dominant_type == "numeric" else "dimension"
            )
            role_combo.setCurrentIndex(role_combo.findData(suggested_role))
            self.mapping_table.setCellWidget(row, 3, role_combo)
            currency_input = QLineEdit()
            self.mapping_table.setCellWidget(row, 4, currency_input)
            name_input.textChanged.connect(self._invalidate_mapping_confirmation)
            type_combo.currentIndexChanged.connect(
                self._invalidate_mapping_confirmation
            )
            role_combo.currentIndexChanged.connect(
                self._invalidate_mapping_confirmation
            )
            currency_input.textChanged.connect(
                self._invalidate_mapping_confirmation
            )
        self.mapping_table.resizeColumnsToContents()

    def _invalidate_mapping_confirmation(self, *_):
        if self.confirm_all_checkbox.isChecked():
            self.confirm_all_checkbox.setChecked(False)
            self.status_label.setText(
                "Cambiaste una asignación. Confirma las columnas de nuevo."
            )

    def validate_mappings(self):
        """Valida mappings únicamente cuando cada decisión fue confirmada."""
        if (
            not self._preview_matches_selection
            or self.preparation_result is None
            or self.preparation_result.dataset is None
        ):
            self.status_label.setText("Genera de nuevo la vista previa después de cambiar la hoja o el encabezado.")
            return None
        if not self.confirm_all_checkbox.isChecked():
            self.status_label.setText("Confirma las asignaciones de las columnas antes de continuar.")
            return None

        mappings = []
        for row, column in enumerate(self.preparation_result.dataset.columns):
            name_input = self.mapping_table.cellWidget(row, 1)
            type_combo = self.mapping_table.cellWidget(row, 2)
            role_combo = self.mapping_table.cellWidget(row, 3)
            currency_input = self.mapping_table.cellWidget(row, 4)
            role = role_combo.currentData()
            semantic_type = type_combo.currentData()
            semantic_name = None if role == "ignore" else name_input.text().strip()
            if role == "ignore":
                semantic_type = "unknown"
                currency = None
            else:
                currency = currency_input.text().strip() or None
            mappings.append(
                ColumnMapping(
                    column_id=column.id,
                    semantic_name=semantic_name,
                    semantic_type=semantic_type,
                    role=role,
                    confirmed_by_user=self.confirm_all_checkbox.isChecked(),
                    currency=currency,
                )
            )

        try:
            path = self.source_file_service.path_for(self.source_file)
            self.preparation_result = self.preparation_service.prepare(
                path,
                selected_sheet_name=self.preparation_result.selected_sheet_name,
                header_row_number=self.preparation_result.header_row_number,
                column_mappings=tuple(mappings),
                expected_sha256=self.source_file.sha256,
                source_display_name=self.source_file.original_name,
            )
        except (OSError, ValueError) as exc:
            self.status_label.setText(
                "No se pudieron confirmar las columnas: "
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
        if self.preparation_result.ready_for_semantic_analysis:
            self.status_label.setText(
                "Columnas confirmadas. Ya puedes continuar."
            )
            self.preparation_ready.emit(self.preparation_result)
        else:
            self.status_label.setText(
                "Hay columnas por revisar. Corrige los avisos y vuelve a confirmar."
            )
        return self.preparation_result
