"""Workspace para configurar, ejecutar y revisar análisis auditados."""

import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.analytics.models import (
    AnalysisRequest,
    FilterCondition,
    FilterOperator,
    MetricDefinition,
    MetricOperation,
)
from core.analytics.workflow import WorkflowStatus


OPERATION_LABELS = {
    "Suma": MetricOperation.SUM,
    "Conteo": MetricOperation.COUNT,
    "Promedio": MetricOperation.AVERAGE,
    "Mínimo": MetricOperation.MIN,
    "Máximo": MetricOperation.MAX,
}
FILTER_OPERATOR_LABELS = {
    "Es igual a": FilterOperator.EQUALS,
    "Es diferente de": FilterOperator.NOT_EQUALS,
    "Contiene": FilterOperator.CONTAINS,
    "Está vacío": FilterOperator.IS_EMPTY,
    "No está vacío": FilterOperator.IS_NOT_EMPTY,
}


class AnalysisPage(QWidget):
    """Configura métricas y agrupación; nunca expone como verificado un resultado no auditado."""

    analysis_completed = Signal(object)
    analysis_attempted = Signal(object, object)

    def __init__(self, analysis_workflow, parent=None):
        super().__init__(parent)
        self.analysis_workflow = analysis_workflow
        self.preparation = None
        self.last_result = None
        self.last_request = None
        self._mappings = {}
        self._columns = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(14)

        title = QLabel("Configurar análisis")
        title.setObjectName("sectionTitle")
        description = QLabel(
            "Selecciona las agrupaciones y métricas. Los cálculos se ejecutan con el motor determinista "
            "y pasan por una auditoría independiente antes de mostrarse como verificados."
        )
        description.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(description)

        self.source_label = QLabel("No hay un dataset preparado.")
        self.source_label.setObjectName("muted")
        layout.addWidget(self.source_label)

        grouping = QWidget()
        grouping_layout = QFormLayout(grouping)
        self.group_combo = QComboBox()
        self.group_combo.addItem("Sin agrupación", None)
        self.grand_total_check = QCheckBox("Incluir total general")
        grouping_layout.addRow("Agrupar por", self.group_combo)
        grouping_layout.addRow("", self.grand_total_check)
        layout.addWidget(grouping)

        metric_heading = QHBoxLayout()
        metric_heading.addWidget(QLabel("Métricas"))
        metric_heading.addStretch(1)
        self.add_metric_button = QPushButton("Agregar métrica")
        metric_heading.addWidget(self.add_metric_button)
        layout.addLayout(metric_heading)

        self.metric_table = QTableWidget(0, 4)
        self.metric_table.setHorizontalHeaderLabels(
            ("Nombre", "Columna", "Operación", "Acción")
        )
        self.metric_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.metric_table)

        filter_heading = QHBoxLayout()
        filter_heading.addWidget(QLabel("Filtros"))
        filter_heading.addStretch(1)
        self.add_filter_button = QPushButton("Agregar filtro")
        filter_heading.addWidget(self.add_filter_button)
        layout.addLayout(filter_heading)
        self.filter_table = QTableWidget(0, 4)
        self.filter_table.setHorizontalHeaderLabels(
            ("Columna", "Condición", "Valor", "Acción")
        )
        self.filter_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.filter_table)

        self.run_button = QPushButton("Ejecutar análisis y auditoría")
        self.run_button.setObjectName("primaryButton")
        self.run_button.setEnabled(False)
        layout.addWidget(self.run_button)

        self.status_label = QLabel("Prepara un archivo desde la sección Datos para comenzar.")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        self.coverage_label = QLabel("Cobertura: sin ejecución")
        self.coverage_label.setObjectName("muted")
        layout.addWidget(self.coverage_label)
        self.audit_label = QLabel("Auditoría: no ejecutada")
        self.audit_label.setWordWrap(True)
        layout.addWidget(self.audit_label)

        layout.addWidget(QLabel("Resultados"))
        self.result_table = QTableWidget(0, 0)
        self.result_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.result_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.result_table, 1)

        self.warnings_label = QLabel()
        self.warnings_label.setWordWrap(True)
        layout.addWidget(self.warnings_label)

        self.add_metric_button.clicked.connect(self.add_metric)
        self.add_filter_button.clicked.connect(self.add_filter)
        self.run_button.clicked.connect(self.run_analysis)
        self.group_combo.currentIndexChanged.connect(self._update_grand_total_state)

    def set_preparation(self, preparation):
        """Recibe exclusivamente el resultado de preparación generado en Datos."""
        self.preparation = preparation
        self.analysis_completed.emit(None)
        self.last_result = None
        self.last_request = None
        self.result_table.clear()
        self.result_table.setRowCount(0)
        self.result_table.setColumnCount(0)
        self.warnings_label.clear()
        self.coverage_label.setText("Cobertura: sin ejecución")
        self.audit_label.setText("Auditoría: no ejecutada")
        self.metric_table.setRowCount(0)
        self.filter_table.setRowCount(0)
        self.group_combo.clear()
        self.group_combo.addItem("Sin agrupación", None)
        self._mappings = {}
        self._columns = {}

        if (
            preparation is None
            or not getattr(preparation, "ready_for_semantic_analysis", False)
            or preparation.dataset is None
            or preparation.mapping_validation is None
            or not preparation.mapping_validation.valid
        ):
            self.source_label.setText("No hay un dataset preparado y validado.")
            self.status_label.setText(
                "Completa la selección de hoja, encabezado y mappings confirmados en Datos."
            )
            self.run_button.setEnabled(False)
            return

        self._mappings = {
            mapping.column_id: mapping for mapping in preparation.column_mappings
        }
        self._columns = {
            column.id: column for column in preparation.dataset.columns
        }
        dimensions = [
            mapping for mapping in preparation.column_mappings
            if mapping.role in {"dimension", "identifier"}
        ]
        for mapping in dimensions:
            column = self._columns[mapping.column_id]
            self.group_combo.addItem(
                f"{mapping.semantic_name} · {column.display_label}",
                mapping.column_id,
            )

        self.source_label.setText(
            f"Fuente: {preparation.source_name} · Hoja: {preparation.dataset.sheet_name} · "
            f"{preparation.dataset.row_count} filas · {len(preparation.dataset.columns)} columnas"
        )
        self.status_label.setText("Dataset preparado. Configura al menos una métrica.")
        self.run_button.setEnabled(True)
        self.add_metric()

    def add_metric(self):
        if self.preparation is None or self.preparation.dataset is None:
            return
        row = self.metric_table.rowCount()
        self.metric_table.insertRow(row)

        default_label = "Total" if row == 0 else f"Métrica {row + 1}"
        label_input = QLineEdit(default_label)
        self.metric_table.setCellWidget(row, 0, label_input)

        column_combo = QComboBox()
        operation_combo = QComboBox()
        operation_combo.addItems(OPERATION_LABELS.keys())
        self.metric_table.setCellWidget(row, 1, column_combo)
        self.metric_table.setCellWidget(row, 2, operation_combo)

        remove_button = QPushButton("Quitar")
        remove_button.clicked.connect(
            lambda checked=False, button=remove_button: self._remove_metric_button(button)
        )
        self.metric_table.setCellWidget(row, 3, remove_button)
        operation_combo.currentTextChanged.connect(
            lambda value, combo=operation_combo: self._populate_metric_columns(
                self._metric_row(combo), value
            )
        )
        self._populate_metric_columns(row, operation_combo.currentText())

    def _metric_row(self, widget):
        for row in range(self.metric_table.rowCount()):
            if self.metric_table.cellWidget(row, 2) is widget:
                return row
        return -1

    def add_filter(self):
        if self.preparation is None or self.preparation.dataset is None:
            return
        row = self.filter_table.rowCount()
        self.filter_table.insertRow(row)

        column_combo = QComboBox()
        column_combo.addItem("Seleccionar columna", None)
        for mapping in self.preparation.column_mappings:
            if mapping.role == "ignore":
                continue
            column = self._columns[mapping.column_id]
            column_combo.addItem(
                f"{mapping.semantic_name} · {column.display_label}",
                mapping.column_id,
            )
        self.filter_table.setCellWidget(row, 0, column_combo)

        operator_combo = QComboBox()
        self.filter_table.setCellWidget(row, 1, operator_combo)
        column_combo.currentIndexChanged.connect(
            lambda index, combo=column_combo: self._populate_filter_operators(
                self._filter_row(combo), combo.currentData()
            )
        )
        self._populate_filter_operators(row, None)
        self.filter_table.setCellWidget(row, 2, QLineEdit())

        remove_button = QPushButton("Quitar")
        remove_button.clicked.connect(
            lambda checked=False, button=remove_button: self._remove_filter_button(button)
        )
        self.filter_table.setCellWidget(row, 3, remove_button)

    def _filter_row(self, widget):
        for row in range(self.filter_table.rowCount()):
            if self.filter_table.cellWidget(row, 0) is widget:
                return row
        return -1

    def _populate_filter_operators(self, row, column_id):
        if not 0 <= row < self.filter_table.rowCount():
            return
        operator_combo = self.filter_table.cellWidget(row, 1)
        operator_combo.blockSignals(True)
        current = operator_combo.currentText()
        operator_combo.clear()
        if column_id is None:
            operator_combo.addItem("Selecciona una columna", None)
        else:
            mapping = self._mappings[column_id]
            supported = (
                FILTER_OPERATOR_LABELS
                if mapping.semantic_type in {"text", "identifier", "payment_status"}
                else {
                    label: operator
                    for label, operator in FILTER_OPERATOR_LABELS.items()
                    if operator is not FilterOperator.CONTAINS
                }
            )
            for label, operator in supported.items():
                operator_combo.addItem(label, operator)
            index = operator_combo.findText(current)
            if index >= 0:
                operator_combo.setCurrentIndex(index)
        operator_combo.blockSignals(False)

    def _remove_filter_button(self, button):
        for row in range(self.filter_table.rowCount()):
            if self.filter_table.cellWidget(row, 3) is button:
                self.filter_table.removeRow(row)
                return

    def _remove_metric_button(self, button):
        for row in range(self.metric_table.rowCount()):
            if self.metric_table.cellWidget(row, 3) is button:
                self.metric_table.removeRow(row)
                return

    def _populate_metric_columns(self, row, operation_label):
        if not 0 <= row < self.metric_table.rowCount():
            return
        combo = self.metric_table.cellWidget(row, 1)
        if combo is None:
            return
        current = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        operation = OPERATION_LABELS[operation_label]
        if operation is MetricOperation.COUNT:
            combo.addItem("Contar filas", None)
            candidates = [
                mapping for mapping in self.preparation.column_mappings
                if mapping.role != "ignore"
            ]
        else:
            candidates = [
                mapping for mapping in self.preparation.column_mappings
                if mapping.role == "measure"
                and mapping.semantic_type in {"number", "currency", "percentage"}
            ]
        for mapping in candidates:
            column = self._columns[mapping.column_id]
            combo.addItem(
                f"{mapping.semantic_name} · {column.display_label}",
                mapping.column_id,
            )
        if current is not None:
            index = combo.findData(current)
            if index >= 0:
                combo.setCurrentIndex(index)
        combo.blockSignals(False)

    def _update_grand_total_state(self):
        self.grand_total_check.setEnabled(self.group_combo.currentData() is not None)
        if not self.grand_total_check.isEnabled():
            self.grand_total_check.setChecked(False)

    @staticmethod
    def _metric_name(label, index):
        normalized = re.sub(r"[^a-zA-Z0-9]+", "_", label.strip()).strip("_").lower()
        if not normalized or not normalized[0].isalpha():
            normalized = f"metric_{index + 1}"
        return normalized

    def _build_request(self):
        if self.preparation is None:
            raise ValueError("Primero debes preparar y confirmar un dataset.")
        metrics = []
        metric_names = set()
        for row in range(self.metric_table.rowCount()):
            label_input = self.metric_table.cellWidget(row, 0)
            column_combo = self.metric_table.cellWidget(row, 1)
            operation_combo = self.metric_table.cellWidget(row, 2)
            label = label_input.text().strip()
            if not label:
                raise ValueError(f"La métrica de la fila {row + 1} necesita un nombre.")
            operation = OPERATION_LABELS[operation_combo.currentText()]
            column_id = column_combo.currentData()
            metric_name = self._metric_name(label, row)
            if metric_name in metric_names:
                raise ValueError("Cada métrica debe tener un nombre diferente.")
            metric_names.add(metric_name)
            if operation is not MetricOperation.COUNT and column_id is None:
                raise ValueError(
                    f"La operación {operation_combo.currentText()} requiere una columna numérica "
                    "mapeada como medida."
                )
            metrics.append(
                MetricDefinition(
                    name=metric_name,
                    label=label,
                    operation=operation,
                    column_id=column_id,
                )
            )
        if not metrics:
            raise ValueError("Agrega al menos una métrica para ejecutar el análisis.")
        filters = []
        for row in range(self.filter_table.rowCount()):
            column_combo = self.filter_table.cellWidget(row, 0)
            operator_combo = self.filter_table.cellWidget(row, 1)
            value_input = self.filter_table.cellWidget(row, 2)
            column_id = column_combo.currentData()
            if column_id is None:
                raise ValueError(f"Selecciona una columna para el filtro {row + 1}.")
            operator_label = operator_combo.currentText()
            operator = FILTER_OPERATOR_LABELS.get(operator_label)
            if operator is None:
                raise ValueError(f"Selecciona una condición válida para el filtro {row + 1}.")
            raw_value = value_input.text().strip()
            if operator in {FilterOperator.IS_EMPTY, FilterOperator.IS_NOT_EMPTY}:
                value = None
            elif not raw_value:
                raise ValueError(f"El filtro {row + 1} necesita un valor.")
            else:
                mapping = self._mappings[column_id]
                if mapping.semantic_type == "boolean":
                    normalized = raw_value.casefold()
                    if normalized not in {"true", "false"}:
                        raise ValueError("Los filtros booleanos requieren true o false.")
                    value = normalized == "true"
                else:
                    value = raw_value
            filters.append(FilterCondition(column_id, operator, value))

        group_id = self.group_combo.currentData()
        return AnalysisRequest(
            group_by=(group_id,) if group_id else (),
            metrics=tuple(metrics),
            include_grand_total=self.grand_total_check.isChecked(),
            filters=tuple(filters),
        )

    def run_analysis(self):
        """Ejecuta análisis + auditoría; resultados fallidos nunca quedan visibles como verificados."""
        self.last_result = None
        self.analysis_completed.emit(None)
        self.result_table.clear()
        self.result_table.setRowCount(0)
        self.result_table.setColumnCount(0)
        self.audit_label.setText("Auditoría: no ejecutada")
        self.coverage_label.setText("Cobertura: ejecución pendiente")
        self.warnings_label.clear()
        try:
            request = self._build_request()
        except ValueError as exc:
            self.status_label.setText(str(exc))
            return None

        self.audit_label.setText("Auditoría: pendiente de verificación")
        self.run_button.setEnabled(False)
        self.last_request = request
        try:
            result = self.analysis_workflow.execute(self.preparation, request)
            self.analysis_attempted.emit(result, request)
        except Exception as exc:
            self.status_label.setText(f"No se pudo completar el análisis: {exc}")
            self.run_button.setEnabled(True)
            return None
        finally:
            self.run_button.setEnabled(True)

        self.last_result = result
        if result.status in {WorkflowStatus.ANALYSIS_FAILED, WorkflowStatus.PREPARATION_REQUIRED}:
            self.status_label.setText(result.error or "El análisis no pudo ejecutarse.")
            self.audit_label.setText("Auditoría: no ejecutada")
            self.warnings_label.setText("\n".join(result.warnings))
            return result
        if result.status is WorkflowStatus.AUDIT_FAILED or not result.reportable:
            self.status_label.setText(result.error or "El resultado no superó la auditoría.")
            self.audit_label.setText("Auditoría: fallida o no verificada")
            if result.audit_report is not None:
                findings = [
                    finding.message for finding in result.audit_report.findings
                ]
                self.warnings_label.setText("\n".join(findings or result.warnings))
            return result

        self._render_result(result, request)
        self.audit_label.setText(
            "Auditoría: verificada"
            if result.audit_report.verified
            else "Auditoría: no verificada"
        )
        self.status_label.setText(
            "Análisis completado con advertencias."
            if result.status is WorkflowStatus.COMPLETED_WITH_WARNINGS
            else "Análisis completado y auditado correctamente."
        )
        self.warnings_label.setText("\n".join(result.warnings))
        self.analysis_completed.emit(result)
        return result

    def _render_result(self, workflow_result, request):
        analysis = workflow_result.analysis_result
        group_id = self.group_combo.currentData()
        headers = []
        if group_id:
            headers.append(self._mappings[group_id].semantic_name)
        headers.extend(metric.label for metric in request.metrics)
        headers.append("Filas fuente")
        self.result_table.setColumnCount(len(headers))
        self.result_table.setHorizontalHeaderLabels(headers)
        self.result_table.setRowCount(len(analysis.records))

        for row_index, record in enumerate(analysis.records):
            dimensions = dict(record.dimensions)
            column_index = 0
            if group_id:
                self.result_table.setItem(
                    row_index,
                    column_index,
                    QTableWidgetItem(
                        "Total general"
                        if record.is_grand_total
                        else str(dimensions.get(group_id, ""))
                    ),
                )
                column_index += 1
            for metric in record.metrics:
                value = metric.value
                rendered = "—" if value is None else str(value)
                if metric.currency:
                    rendered = f"{rendered} {metric.currency}"
                item = QTableWidgetItem(rendered)
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.result_table.setItem(row_index, column_index, item)
                column_index += 1
            self.result_table.setItem(
                row_index,
                column_index,
                QTableWidgetItem(str(len(record.source_row_numbers))),
            )

        self.coverage_label.setText(
            f"Cobertura: {analysis.included_row_count} filas incluidas de "
            f"{analysis.total_row_count} · {analysis.excluded_row_count} excluidas · "
            f"política {analysis.calculation_policy_version}"
        )
