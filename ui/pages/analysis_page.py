"""Workspace para configurar, ejecutar y revisar análisis auditados."""

import logging
import re

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.ai.analysis_planner import AIAnalysisPlan, AnalysisPlanNotExecutableError
from core.ai.contracts import CancellationToken
from core.ai.errors import AIGatewayError
from core.analytics.capabilities import (
    AnalysisCapabilityStatus,
    get_analysis_capability,
    get_analysis_capability_catalog,
)
from core.analytics.models import (
    AnalysisRequest,
    FilterCondition,
    FilterOperator,
    MetricDefinition,
    MetricOperation,
)
from core.analytics.workflow import WorkflowStatus
from ui.table_style import configure_data_table
from ui.theme import PAGE_CONTENT_MARGINS, PAGE_SECTION_SPACING


logger = logging.getLogger(__name__)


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


class _AnalysisPlanTask(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        planner,
        preparation,
        business_request: str,
        cancellation: CancellationToken,
        parent=None,
    ):
        super().__init__(parent)
        self.planner = planner
        self.preparation = preparation
        self.business_request = business_request
        self.cancellation = cancellation

    def run(self):
        try:
            plan = self.planner.propose(
                self.preparation,
                self.business_request,
                cancellation=self.cancellation,
            )
        except (AIGatewayError, ValueError) as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            logger.error(
                "Unexpected analysis planning failure error_type=%s",
                type(exc).__name__,
            )
            self.failed.emit("Ocurrió un error inesperado al preparar el plan.")
        else:
            self.succeeded.emit(plan)


class _AnalysisExecutionTask(QThread):
    succeeded = Signal(object)
    failed = Signal()

    def __init__(self, workflow, preparation, request, parent=None):
        super().__init__(parent)
        self.workflow = workflow
        self.preparation = preparation
        self.request = request

    def run(self):
        try:
            result = self.workflow.execute(self.preparation, self.request)
        except Exception as exc:
            logger.error(
                "Analysis execution failed error_type=%s",
                type(exc).__name__,
            )
            self.failed.emit()
        else:
            self.succeeded.emit(result)


class AnalysisPage(QWidget):
    """Configura métricas y agrupación; nunca expone como verificado un resultado no auditado."""

    analysis_completed = Signal(object)
    analysis_attempted = Signal(object, object)
    analysis_failed = Signal()
    plan_ready = Signal(object)
    plan_failed = Signal(str)
    draft_changed = Signal()

    def __init__(self, analysis_workflow, parent=None, *, ai_planner=None):
        super().__init__(parent)
        self.analysis_workflow = analysis_workflow
        self.ai_planner = ai_planner
        self.preparation = None
        self.last_result = None
        self.last_request = None
        self.ai_plan: AIAnalysisPlan | None = None
        self._plan_task: _AnalysisPlanTask | None = None
        self._plan_cancellation: CancellationToken | None = None
        self._plan_generation = 0
        self._execution_task: _AnalysisExecutionTask | None = None
        self._mappings = {}
        self._columns = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*PAGE_CONTENT_MARGINS)
        layout.setSpacing(PAGE_SECTION_SPACING)

        self.analysis_title = QLabel("Define el análisis")
        self.analysis_title.setObjectName("sectionTitle")
        self.analysis_description = QLabel(
            "Describe el resultado que buscas. Orquestador preparará una propuesta "
            "para revisar antes de ejecutar los cálculos."
        )
        self.analysis_description.setWordWrap(True)
        layout.addWidget(self.analysis_title)
        layout.addWidget(self.analysis_description)

        self.configuration_panel = QWidget()
        configuration_layout = QVBoxLayout(self.configuration_panel)
        configuration_layout.setContentsMargins(0, 0, 0, 0)
        configuration_layout.setSpacing(PAGE_SECTION_SPACING)

        self.source_label = QLabel("No hay un dataset preparado.")
        self.source_label.setObjectName("muted")
        configuration_layout.addWidget(self.source_label)

        plan_box = QGroupBox("Describe lo que necesitas")
        plan_layout = QVBoxLayout(plan_box)
        plan_description = QLabel(
            "Puedes describirlo con tus propias palabras. La propuesta se revisa antes "
            "de ejecutar los cálculos y la auditoría."
        )
        plan_description.setWordWrap(True)
        plan_layout.addWidget(plan_description)
        self.capability_catalog_label = QLabel(
            self._capability_catalog_summary()
        )
        self.capability_catalog_label.setWordWrap(True)
        self.capability_catalog_label.setObjectName("muted")
        plan_layout.addWidget(self.capability_catalog_label)
        self.capability_catalog_label.hide()
        self.plan_request_input = QPlainTextEdit()
        self.plan_request_input.setAccessibleName("Solicitud de análisis")
        self.plan_request_input.setPlaceholderText(
            "Ej.: comparar los pagos recibidos por vendedor durante el mes."
        )
        self.plan_request_label = QLabel("¿Qué necesitas saber?")
        self.plan_request_label.setBuddy(self.plan_request_input)
        self.plan_request_input.setMaximumHeight(110)
        plan_layout.addWidget(self.plan_request_label)
        plan_layout.addWidget(self.plan_request_input)
        plan_actions = QHBoxLayout()
        self.generate_plan_button = QPushButton("Preparar propuesta")
        self.approve_plan_button = QPushButton("Aprobar y ejecutar")
        self.approve_plan_button.setObjectName("primaryButton")
        self.generate_plan_button.setEnabled(False)
        self.approve_plan_button.setEnabled(False)
        plan_actions.addWidget(self.generate_plan_button)
        plan_actions.addWidget(self.approve_plan_button)
        self.generate_plan_button.hide()
        self.approve_plan_button.hide()
        plan_layout.addLayout(plan_actions)
        self.plan_status_label = QLabel(
            "La propuesta usa el proveedor local configurado. También puedes definir "
            "el análisis manualmente en las opciones avanzadas."
        )
        self.plan_status_label.setWordWrap(True)
        plan_layout.addWidget(self.plan_status_label)
        self.plan_preview = QPlainTextEdit()
        self.plan_preview.setReadOnly(True)
        self.plan_preview.setMaximumHeight(180)
        self.plan_preview.setPlaceholderText("La propuesta revisable aparecerá aquí.")
        plan_layout.addWidget(self.plan_preview)
        self.plan_preview.hide()
        configuration_layout.addWidget(plan_box)

        self.advanced_box = QGroupBox()
        advanced_layout = QVBoxLayout(self.advanced_box)
        self.advanced_toggle = QToolButton()
        self.advanced_toggle.setText("Mostrar opciones avanzadas")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        advanced_layout.addWidget(self.advanced_toggle)
        self.advanced_content = QWidget()
        self.advanced_content.hide()
        advanced_content_layout = QVBoxLayout(self.advanced_content)
        advanced_content_layout.setContentsMargins(0, 0, 0, 0)
        advanced_content_layout.setSpacing(PAGE_SECTION_SPACING)
        grouping = QWidget()
        grouping_layout = QFormLayout(grouping)
        self.group_combo = QComboBox()
        self.group_combo.addItem("Sin agrupación", None)
        self.grand_total_check = QCheckBox("Incluir total general")
        grouping_layout.addRow("Agrupar por", self.group_combo)
        grouping_layout.addRow("", self.grand_total_check)
        advanced_content_layout.addWidget(grouping)

        metric_heading_widget = QWidget()
        metric_heading = QHBoxLayout(metric_heading_widget)
        metric_heading.addWidget(QLabel("Métricas"))
        metric_heading.addStretch(1)
        self.add_metric_button = QPushButton("Agregar métrica")
        metric_heading.addWidget(self.add_metric_button)
        advanced_content_layout.addWidget(metric_heading_widget)

        self.metric_table = QTableWidget(0, 4)
        configure_data_table(self.metric_table)
        self.metric_table.setHorizontalHeaderLabels(
            ("Nombre", "Columna", "Operación", "Acción")
        )
        self.metric_table.horizontalHeader().setStretchLastSection(True)
        advanced_content_layout.addWidget(self.metric_table)

        filter_heading_widget = QWidget()
        filter_heading = QHBoxLayout(filter_heading_widget)
        filter_heading.addWidget(QLabel("Filtros"))
        filter_heading.addStretch(1)
        self.add_filter_button = QPushButton("Agregar filtro")
        filter_heading.addWidget(self.add_filter_button)
        advanced_content_layout.addWidget(filter_heading_widget)
        self.filter_table = QTableWidget(0, 4)
        configure_data_table(self.filter_table)
        self.filter_table.setHorizontalHeaderLabels(
            ("Columna", "Condición", "Valor", "Acción")
        )
        self.filter_table.horizontalHeader().setStretchLastSection(True)
        advanced_content_layout.addWidget(self.filter_table)

        self.run_button = QPushButton("Ejecutar análisis y auditoría")
        self.run_button.setObjectName("primaryButton")
        self.run_button.setEnabled(False)
        advanced_content_layout.addWidget(self.run_button)
        advanced_layout.addWidget(self.advanced_content)
        self.advanced_toggle.toggled.connect(self.advanced_content.setVisible)
        self.advanced_toggle.toggled.connect(
            lambda expanded: self.advanced_toggle.setText(
                "Ocultar opciones avanzadas"
                if expanded
                else "Mostrar opciones avanzadas"
            )
        )
        configuration_layout.addWidget(self.advanced_box)

        self.status_label = QLabel("Prepara y confirma los datos para comenzar.")
        self.status_label.setWordWrap(True)
        configuration_layout.addWidget(self.status_label)
        layout.addWidget(self.configuration_panel, 1)

        self.results_panel = QWidget()
        results_layout = QVBoxLayout(self.results_panel)
        results_layout.setContentsMargins(0, 0, 0, 0)
        results_layout.setSpacing(PAGE_SECTION_SPACING)
        self.coverage_label = QLabel("Cobertura: sin ejecución")
        self.coverage_label.setObjectName("muted")
        results_layout.addWidget(self.coverage_label)
        self.audit_label = QLabel("Auditoría: no ejecutada")
        self.audit_label.setWordWrap(True)
        results_layout.addWidget(self.audit_label)

        results_layout.addWidget(QLabel("Resultados"))
        self.result_table = QTableWidget(0, 0)
        configure_data_table(self.result_table)
        self.result_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.result_table.horizontalHeader().setStretchLastSection(True)
        results_layout.addWidget(self.result_table, 1)

        self.warnings_label = QLabel()
        self.warnings_label.setWordWrap(True)
        results_layout.addWidget(self.warnings_label)
        layout.addWidget(self.results_panel, 1)
        self.results_panel.hide()

        self.add_metric_button.clicked.connect(self.add_metric)
        self.add_filter_button.clicked.connect(self.add_filter)
        self.run_button.clicked.connect(self.run_analysis)
        self.generate_plan_button.clicked.connect(self.propose_ai_plan)
        self.approve_plan_button.clicked.connect(self.approve_ai_plan)
        self.plan_request_input.textChanged.connect(self._invalidate_ai_plan)
        self.plan_request_input.textChanged.connect(self._emit_draft_changed)
        self.group_combo.currentIndexChanged.connect(self._update_grand_total_state)
        self.group_combo.currentIndexChanged.connect(self._emit_draft_changed)
        self.grand_total_check.toggled.connect(self._emit_draft_changed)
        self.set_stage_mode("configuration")

    def set_stage_mode(self, mode):
        show_results = mode == "results"
        self.analysis_title.setText(
            "Resultados del análisis" if show_results else "Define el análisis"
        )
        self.analysis_description.setVisible(not show_results)
        self.configuration_panel.setVisible(not show_results)
        self.results_panel.setVisible(show_results)
        if mode == "plan":
            self.analysis_title.setText("Revisa el plan")
            self.analysis_description.setVisible(True)
            self.configuration_panel.setVisible(True)
            self.results_panel.setVisible(False)

    def set_preparation(self, preparation):
        """Recibe exclusivamente una preparación validada para análisis."""
        self._plan_generation += 1
        if self._plan_cancellation is not None:
            self._plan_cancellation.cancel()
        self._clear_ai_plan()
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
                "Completa la selección de hoja, encabezado y mappings confirmados en Revisar."
            )
            self.run_button.setEnabled(False)
            self._update_plan_button_state()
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
        self._update_plan_button_state()
        self.draft_changed.emit()

    @property
    def planning_in_progress(self) -> bool:
        return self._plan_task is not None and self._plan_task.isRunning()

    @property
    def analysis_in_progress(self) -> bool:
        return (
            self._execution_task is not None
            and self._execution_task.isRunning()
        )

    def manual_plan_ready(self) -> bool:
        if self.preparation is None or self.metric_table.rowCount() == 0:
            return False
        try:
            self._build_request()
        except (ValueError, KeyError):
            return False
        return True

    @staticmethod
    def _capability_catalog_summary() -> str:
        capabilities = get_analysis_capability_catalog()
        available = [
            item.identifier
            for item in capabilities
            if item.status is AnalysisCapabilityStatus.AVAILABLE
        ]
        planned = [
            item.identifier
            for item in capabilities
            if item.status is AnalysisCapabilityStatus.PLANNED
        ]
        independently_audited = [
            item.identifier
            for item in capabilities
            if item.independently_audited
        ]
        unsupported = [
            item.identifier
            for item in capabilities
            if item.status is AnalysisCapabilityStatus.UNSUPPORTED
        ]
        return (
            "Disponibles para ejecución determinista: "
            + ", ".join(available)
            + ". Con auditoría independiente: "
            + ", ".join(independently_audited)
            + ". Propuestas futuras (no ejecutables): "
            + ", ".join(planned)
            + ". No soportado: "
            + ", ".join(unsupported)
            + "."
        )

    def _update_plan_button_state(self):
        prepared = (
            self.preparation is not None
            and getattr(self.preparation, "ready_for_semantic_analysis", False)
            and self.preparation.dataset is not None
        )
        self.generate_plan_button.setEnabled(
            self.ai_planner is not None
            and prepared
            and not self.planning_in_progress
        )

    def _clear_ai_plan(self):
        self.ai_plan = None
        self.approve_plan_button.setEnabled(False)
        self.plan_preview.clear()
        self.plan_preview.hide()

    def _invalidate_ai_plan(self):
        if self._plan_task is not None:
            self._plan_generation += 1
            if self._plan_cancellation is not None:
                self._plan_cancellation.cancel()
            self.plan_status_label.setText(
                "La solicitud cambió; se descartará la propuesta en curso."
            )
        if self.ai_plan is not None:
            self._clear_ai_plan()
            self.plan_status_label.setText(
                "La solicitud cambió. Genera y revisa una nueva propuesta."
            )

    def propose_ai_plan(self):
        if self.ai_planner is None:
            self.plan_status_label.setText(
                "La planificación con IA no está disponible en este contexto."
            )
            return None
        if self.preparation is None or not self.preparation.ready_for_semantic_analysis:
            self.plan_status_label.setText(
                "Confirma la preparación y los mappings antes de solicitar un plan."
            )
            return None
        if self._plan_task is not None:
            self.plan_status_label.setText(
                "Espera a que termine la solicitud de planificación actual."
            )
            return None
        business_request = self.plan_request_input.toPlainText().strip()
        if not business_request:
            self.plan_status_label.setText("Escribe la solicitud empresarial que deseas analizar.")
            return None

        self._clear_ai_plan()
        self._plan_generation += 1
        generation = self._plan_generation
        cancellation = CancellationToken()
        task = _AnalysisPlanTask(
            self.ai_planner,
            self.preparation,
            business_request,
            cancellation,
            self,
        )
        self._plan_cancellation = cancellation
        self._plan_task = task
        task.succeeded.connect(
            lambda plan: self._on_plan_succeeded(generation, task, plan)
        )
        task.failed.connect(
            lambda message: self._on_plan_failed(generation, task, message)
        )
        task.finished.connect(lambda: self._on_plan_finished(task))
        self.plan_status_label.setText(
            "Solicitando una propuesta local. No se transfieren filas del dataset."
        )
        self.generate_plan_button.setEnabled(False)
        task.start()
        return task

    def _on_plan_succeeded(self, generation, task, plan):
        if (
            generation != self._plan_generation
            or task is not self._plan_task
            or self.preparation is not task.preparation
        ):
            return
        if not isinstance(plan, AIAnalysisPlan):
            self._on_plan_failed(
                generation,
                task,
                "El planificador devolvió una respuesta inválida.",
            )
            return
        self.ai_plan = plan
        self.plan_preview.setPlainText(self._format_plan(plan))
        self.plan_preview.show()
        self.approve_plan_button.setEnabled(plan.is_executable)
        if plan.clarification_questions:
            self.plan_status_label.setText(
                "Responde las preguntas de aclaración y solicita una nueva propuesta; este plan no se ejecutará."
            )
        elif plan.blocking_capabilities:
            self.plan_status_label.setText(
                "La propuesta incluye capacidades futuras. No se ejecutarán ni se sustituirán silenciosamente."
            )
        else:
            self.plan_status_label.setText(
                "Revisa la propuesta. El motor determinista solo se ejecutará al aprobarla explícitamente."
            )
        self.plan_ready.emit(plan)

    def _on_plan_failed(self, generation, task, message):
        if generation != self._plan_generation or task is not self._plan_task:
            return
        self._clear_ai_plan()
        self.plan_status_label.setText(
            f"No se pudo proponer el plan: {message}"
        )
        self.plan_failed.emit(message)

    def _on_plan_finished(self, task):
        if self._plan_task is task:
            self._plan_task = None
            self._plan_cancellation = None
        self._update_plan_button_state()

    def _format_plan(self, plan: AIAnalysisPlan) -> str:
        lines = [
            f"Fuente propuesta: {plan.source_id}",
            "Columnas seleccionadas: "
            + (
                ", ".join(
                    self._format_column_label(column_id)
                    for column_id in plan.selected_column_ids
                )
                or "ninguna"
            ),
            "Dimensiones: "
            + (
                ", ".join(
                    self._format_column_label(column_id)
                    for column_id in plan.dimensions
                )
                or "ninguna"
            ),
            "Indicadores:",
        ]
        lines.extend(
            f"- {item.label}: {item.operation.value}"
            f"({self._format_column_label(item.column_id) if item.column_id else 'filas'})"
            f" [{item.name}]"
            for item in plan.indicators
        )
        lines.append(
            "Filtros: "
            + (
                "; ".join(
                    f"{self._format_column_label(item.column_id)} "
                    f"{item.operator.value} {item.value!r}"
                    for item in plan.filters
                )
                or "ninguno"
            )
        )
        lines.append(
            "Períodos: "
            + (
                "; ".join(
                    f"{self._format_column_label(item.column_id)} {item.granularity} "
                    f"{item.start_date or 'inicio abierto'}–{item.end_date or 'fin abierto'}"
                    for item in plan.periods
                )
                or "ninguno"
            )
        )
        lines.append(
            "Comparaciones: "
            + (
                "; ".join(
                    (
                        f"{item.kind} por {self._format_column_label(item.dimension_id)}"
                        if item.kind == "by_dimension"
                        else (
                            f"{item.kind} en "
                            f"{self._format_column_label(item.date_column_id)}: "
                            f"{item.baseline_start_date}–{item.baseline_end_date} vs "
                            f"{item.comparison_start_date}–{item.comparison_end_date}"
                        )
                    )
                    for item in plan.comparisons
                )
                or "ninguna"
            )
        )
        lines.append(
            "Visualizaciones: "
            + (
                "; ".join(
                    f"{item.kind}: dimensiones "
                    f"[{', '.join(self._format_column_label(value) for value in item.dimension_ids)}], "
                    f"indicadores [{', '.join(item.indicator_names)}]"
                    for item in plan.visualizations
                )
                or "ninguna"
            )
        )
        lines.append("Estructura propuesta: " + ", ".join(plan.report_structure))
        lines.append("Supuestos: " + ("; ".join(plan.assumptions) or "ninguno"))
        lines.append(
            "Preguntas de aclaración: "
            + ("; ".join(plan.clarification_questions) or "ninguna")
        )
        if plan.blocking_capabilities:
            lines.append("Capacidades propuestas no ejecutables:")
            lines.extend(
                f"- {identifier} ({get_analysis_capability(identifier).status.value})"
                for identifier in plan.blocking_capabilities
            )
        return "\n".join(lines)

    def _format_column_label(self, column_id: str) -> str:
        column = self._columns.get(column_id)
        if column is None:
            return column_id
        return f"{column.display_label} ({column_id})"

    def approve_ai_plan(self):
        plan = self.ai_plan
        if not isinstance(plan, AIAnalysisPlan) or not plan.is_executable:
            self.plan_status_label.setText(
                "El plan no puede ejecutarse hasta resolver aclaraciones y capacidades no disponibles."
            )
            return None
        try:
            request = plan.to_analysis_request()
        except AnalysisPlanNotExecutableError as exc:
            self.plan_status_label.setText(str(exc))
            return None
        self.approve_plan_button.setEnabled(False)
        self.plan_status_label.setText(
            "Plan aprobado. Ejecutando el motor determinista y la auditoría independiente."
        )
        return self.run_analysis(request=request)

    def approve_ai_plan_async(self):
        plan = self.ai_plan
        if not isinstance(plan, AIAnalysisPlan) or not plan.is_executable:
            self.plan_status_label.setText(
                "El plan no puede ejecutarse hasta resolver aclaraciones y capacidades no disponibles."
            )
            return None
        try:
            request = plan.to_analysis_request()
        except AnalysisPlanNotExecutableError as exc:
            self.plan_status_label.setText(str(exc))
            return None
        self.approve_plan_button.setEnabled(False)
        self.plan_status_label.setText(
            "Plan aprobado. Ejecutando el motor determinista y la auditoría independiente."
        )
        return self.run_analysis_async(request=request)

    def add_metric(self):
        if self.preparation is None or self.preparation.dataset is None:
            return
        row = self.metric_table.rowCount()
        self.metric_table.insertRow(row)

        default_label = "Total" if row == 0 else f"Métrica {row + 1}"
        label_input = QLineEdit(default_label)
        label_input.textChanged.connect(self._emit_draft_changed)
        self.metric_table.setCellWidget(row, 0, label_input)

        column_combo = QComboBox()
        operation_combo = QComboBox()
        operation_combo.addItems(OPERATION_LABELS.keys())
        column_combo.currentIndexChanged.connect(self._emit_draft_changed)
        operation_combo.currentTextChanged.connect(self._emit_draft_changed)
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
        self.draft_changed.emit()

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
        column_combo.currentIndexChanged.connect(self._emit_draft_changed)
        self.filter_table.setCellWidget(row, 0, column_combo)

        operator_combo = QComboBox()
        operator_combo.currentTextChanged.connect(self._emit_draft_changed)
        self.filter_table.setCellWidget(row, 1, operator_combo)
        column_combo.currentIndexChanged.connect(
            lambda index, combo=column_combo: self._populate_filter_operators(
                self._filter_row(combo), combo.currentData()
            )
        )
        self._populate_filter_operators(row, None)
        value_input = QLineEdit()
        value_input.textChanged.connect(self._emit_draft_changed)
        self.filter_table.setCellWidget(row, 2, value_input)

        remove_button = QPushButton("Quitar")
        remove_button.clicked.connect(
            lambda checked=False, button=remove_button: self._remove_filter_button(button)
        )
        self.filter_table.setCellWidget(row, 3, remove_button)
        self.draft_changed.emit()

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
                self.draft_changed.emit()
                return

    def _remove_metric_button(self, button):
        for row in range(self.metric_table.rowCount()):
            if self.metric_table.cellWidget(row, 3) is button:
                self.metric_table.removeRow(row)
                self.draft_changed.emit()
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

    def draft_state(self):
        metrics = []
        for row in range(self.metric_table.rowCount()):
            label = self.metric_table.cellWidget(row, 0)
            column = self.metric_table.cellWidget(row, 1)
            operation = self.metric_table.cellWidget(row, 2)
            metrics.append(
                {
                    "name": label.text(),
                    "column_id": column.currentData(),
                    "operation": operation.currentText(),
                }
            )
        filters = []
        for row in range(self.filter_table.rowCount()):
            column = self.filter_table.cellWidget(row, 0)
            operator = self.filter_table.cellWidget(row, 1)
            value = self.filter_table.cellWidget(row, 2)
            filters.append(
                {
                    "column_id": column.currentData(),
                    "operator": operator.currentText(),
                    "value": value.text(),
                }
            )
        return {
            "request": self.plan_request_input.toPlainText(),
            "group_by": self.group_combo.currentData(),
            "grand_total": self.grand_total_check.isChecked(),
            "metrics": metrics,
            "filters": filters,
        }

    def restore_draft_state(self, state):
        if not isinstance(state, dict):
            return
        request = state.get("request")
        if isinstance(request, str) and len(request) <= 10000:
            self.plan_request_input.setPlainText(request)
        group_index = self.group_combo.findData(state.get("group_by"))
        if group_index >= 0:
            self.group_combo.setCurrentIndex(group_index)
        self.grand_total_check.setChecked(bool(state.get("grand_total", False)))
        if self.preparation is None or self.preparation.dataset is None:
            return

        self.metric_table.setRowCount(0)
        raw_metrics = state.get("metrics")
        if isinstance(raw_metrics, list):
            for item in raw_metrics[:50]:
                if not isinstance(item, dict):
                    continue
                self.add_metric()
                row = self.metric_table.rowCount() - 1
                self.metric_table.cellWidget(row, 0).setText(
                    str(item.get("name", ""))[:120]
                )
                operation = self.metric_table.cellWidget(row, 2)
                operation.setCurrentText(str(item.get("operation", "Suma")))
                column = self.metric_table.cellWidget(row, 1)
                column_index = column.findData(item.get("column_id"))
                if column_index >= 0:
                    column.setCurrentIndex(column_index)

        self.filter_table.setRowCount(0)
        raw_filters = state.get("filters")
        if isinstance(raw_filters, list):
            for item in raw_filters[:50]:
                if not isinstance(item, dict):
                    continue
                self.add_filter()
                row = self.filter_table.rowCount() - 1
                column = self.filter_table.cellWidget(row, 0)
                column_index = column.findData(item.get("column_id"))
                if column_index >= 0:
                    column.setCurrentIndex(column_index)
                operator = self.filter_table.cellWidget(row, 1)
                operator.setCurrentText(str(item.get("operator", "")))
                self.filter_table.cellWidget(row, 2).setText(
                    str(item.get("value", ""))[:500]
                )
        self.draft_changed.emit()

    def _emit_draft_changed(self, *_):
        self.draft_changed.emit()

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

    def _begin_analysis(self, request):
        """Invalida resultados previos y prepara una ejecución tipada."""
        self.last_result = None
        self.analysis_completed.emit(None)
        self.result_table.clear()
        self.result_table.setRowCount(0)
        self.result_table.setColumnCount(0)
        self.audit_label.setText("Auditoría: no ejecutada")
        self.coverage_label.setText("Cobertura: ejecución pendiente")
        self.warnings_label.clear()
        try:
            request = self._build_request() if request is None else request
            if not isinstance(request, AnalysisRequest):
                raise ValueError("La solicitud de análisis no cumple el contrato.")
        except ValueError as exc:
            self.status_label.setText(str(exc))
            return None

        self.audit_label.setText("Auditoría: pendiente de verificación")
        self.run_button.setEnabled(False)
        self.last_request = request
        return request

    def _complete_analysis(self, result, request):
        self.analysis_attempted.emit(result, request)
        self.run_button.setEnabled(True)
        self.last_result = result
        if result.status in {WorkflowStatus.ANALYSIS_FAILED, WorkflowStatus.PREPARATION_REQUIRED}:
            self.status_label.setText(result.error or "El análisis no pudo ejecutarse.")
            self.audit_label.setText("Auditoría: no ejecutada")
            self.warnings_label.setText("\n".join(result.warnings))
            self.analysis_completed.emit(result)
            return result
        if result.status is WorkflowStatus.AUDIT_FAILED or not result.reportable:
            self.status_label.setText(result.error or "El resultado no superó la auditoría.")
            self.audit_label.setText("Auditoría: fallida o no verificada")
            if result.audit_report is not None:
                findings = [
                    finding.message for finding in result.audit_report.findings
                ]
                self.warnings_label.setText("\n".join(findings or result.warnings))
            self.analysis_completed.emit(result)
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

    def run_analysis(self, request=None):
        """Ejecuta análisis + auditoría; resultados fallidos nunca quedan visibles como verificados."""
        self.last_result = None
        request = self._begin_analysis(request)
        if request is None:
            return None

        try:
            result = self.analysis_workflow.execute(self.preparation, request)
        except Exception as exc:
            logger.error(
                "Analysis execution failed error_type=%s",
                type(exc).__name__,
            )
            self.status_label.setText(
                "No se pudo completar el análisis. Revisa los datos e inténtalo nuevamente."
            )
            self.run_button.setEnabled(True)
            self.analysis_failed.emit()
            return None
        return self._complete_analysis(result, request)

    def run_analysis_async(self, request=None):
        """Ejecuta el workflow fuera del hilo visual y conserva la misma auditoría."""
        if self.analysis_in_progress:
            self.status_label.setText("Ya hay un análisis en curso.")
            return None
        request = self._begin_analysis(request)
        if request is None:
            return None
        task = _AnalysisExecutionTask(
            self.analysis_workflow,
            self.preparation,
            request,
            self,
        )
        self._execution_task = task
        task.succeeded.connect(
            lambda result: self._complete_analysis(result, request)
        )
        task.failed.connect(self._on_analysis_execution_failed)
        task.finished.connect(lambda: self._clear_execution_task(task))
        task.start()
        return task

    def _on_analysis_execution_failed(self):
        self.status_label.setText(
            "No se pudo completar el análisis. Revisa los datos e inténtalo nuevamente."
        )
        self.run_button.setEnabled(True)
        self.analysis_failed.emit()

    def _clear_execution_task(self, task):
        if self._execution_task is task:
            self._execution_task = None

    def _render_result(self, workflow_result, request):
        analysis = workflow_result.analysis_result
        dimension_ids = request.group_by
        headers = []
        headers.extend(self._mappings[column_id].semantic_name for column_id in dimension_ids)
        headers.extend(metric.label for metric in request.metrics)
        headers.append("Filas fuente")
        self.result_table.setColumnCount(len(headers))
        self.result_table.setHorizontalHeaderLabels(headers)
        self.result_table.setRowCount(len(analysis.records))

        for row_index, record in enumerate(analysis.records):
            dimensions = dict(record.dimensions)
            column_index = 0
            for dimension_index, dimension_id in enumerate(dimension_ids):
                if record.is_grand_total:
                    value = "Total general" if dimension_index == 0 else ""
                else:
                    value = str(dimensions.get(dimension_id, ""))
                self.result_table.setItem(
                    row_index,
                    column_index,
                    QTableWidgetItem(value),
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
