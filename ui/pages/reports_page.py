"""Revisión BI y ciclo de vista previa/aprobación de informes."""

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.business_intelligence.errors import BusinessIntelligenceError
from core.reporting.errors import (
    ReportApprovalRequiredError,
    ReportGenerationError,
    StaleReportPreviewError,
)
from core.reporting.models import ReportFormat
from ui.table_style import configure_data_table
from ui.error_messages import safe_error_message


REPORT_FORMATS = {
    "PDF": ReportFormat.PDF,
    "Excel (.xlsx)": ReportFormat.XLSX,
    "Imagen PNG": ReportFormat.PNG,
    "Imagen JPG": ReportFormat.JPG,
}


class ReportsPage(QWidget):
    """Solo genera informes desde BI verificado y exige abrir/revisar el borrador."""

    report_finalized = Signal(object)
    workflow_state_changed = Signal()

    def __init__(self, business_intelligence_engine, report_generator, parent=None):
        super().__init__(parent)
        self.business_intelligence_engine = business_intelligence_engine
        self.report_generator = report_generator
        self.workflow_result = None
        self.business_result = None
        self.preview = None
        self.preview_opened = False
        self.artifact = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(12)

        title = QLabel("Informe de resultados")
        title.setObjectName("sectionTitle")
        description = QLabel(
            "Revisa los resultados verificados, genera una vista previa y aprueba el informe final."
        )
        description.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(description)

        self.source_label = QLabel("No hay un análisis auditado disponible.")
        self.source_label.setObjectName("muted")
        layout.addWidget(self.source_label)

        self.build_insights_button = QPushButton("Construir hechos y limitaciones")
        self.build_insights_button.setObjectName("primaryButton")
        self.build_insights_button.setEnabled(False)
        self.build_insights_button.hide()
        layout.addWidget(self.build_insights_button)

        self.facts_heading = QLabel("Hechos verificados")
        layout.addWidget(self.facts_heading)
        self.facts_table = QTableWidget(0, 5)
        configure_data_table(self.facts_table)
        self.facts_table.setHorizontalHeaderLabels(
            ("Indicador", "Valor", "Dimensiones", "Filas fuente", "Tipo")
        )
        self.facts_table.horizontalHeader().setStretchLastSection(True)
        self.facts_table.setMaximumHeight(220)
        self.facts_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.facts_table)

        self.limitations_heading = QLabel("Advertencias y limitaciones")
        layout.addWidget(self.limitations_heading)
        self.limitations_list = QListWidget()
        self.limitations_list.setMaximumHeight(105)
        layout.addWidget(self.limitations_list)

        layout.addWidget(QLabel("Configuración del informe"))
        configuration = QWidget()
        configuration_layout = QFormLayout(configuration)
        self.title_input = QLineEdit("Informe de análisis empresarial")
        self.format_combo = QComboBox()
        self.format_combo.addItems(REPORT_FORMATS.keys())
        configuration_layout.addRow("Título", self.title_input)
        configuration_layout.addRow("Formato", self.format_combo)
        layout.addWidget(configuration)

        self.preview_button = QPushButton("Generar vista previa")
        self.preview_button.setEnabled(False)
        self.preview_button.hide()
        layout.addWidget(self.preview_button)

        self.preview_label = QLabel("Vista previa: no generada")
        self.preview_label.setWordWrap(True)
        self.preview_label.hide()
        layout.addWidget(self.preview_label)
        preview_actions = QHBoxLayout()
        self.open_preview_button = QPushButton("Abrir vista previa")
        self.open_preview_button.setEnabled(False)
        self.open_preview_button.hide()
        preview_actions.addWidget(self.open_preview_button)
        preview_actions.addStretch(1)
        layout.addLayout(preview_actions)

        self.approval_check = QCheckBox(
            "He abierto y revisado la vista previa; autorizo finalizar este informe."
        )
        self.approval_check.setEnabled(False)
        self.approval_check.hide()
        layout.addWidget(self.approval_check)

        final_actions = QHBoxLayout()
        self.finalize_button = QPushButton("Aprobar y generar informe final")
        self.finalize_button.setObjectName("primaryButton")
        self.finalize_button.setEnabled(False)
        self.finalize_button.hide()
        self.open_artifact_button = QPushButton("Abrir informe final")
        self.open_artifact_button.setEnabled(False)
        self.open_artifact_button.hide()
        final_actions.addWidget(self.finalize_button)
        final_actions.addWidget(self.open_artifact_button)
        layout.addLayout(final_actions)

        self.status_label = QLabel(
            "Completa un análisis y su auditoría para habilitar los informes."
        )
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        self.artifact_label = QLabel()
        self.artifact_label.setWordWrap(True)
        self.artifact_label.hide()
        layout.addWidget(self.artifact_label)
        layout.addStretch(1)

        self.build_insights_button.clicked.connect(self.build_business_intelligence)
        self.preview_button.clicked.connect(self.generate_preview)
        self.open_preview_button.clicked.connect(self.open_preview)
        self.approval_check.toggled.connect(self._update_finalize_enabled)
        self.finalize_button.clicked.connect(self.finalize_report)
        self.open_artifact_button.clicked.connect(self.open_artifact)
        self.title_input.textChanged.connect(self._invalidate_preview)
        self.format_combo.currentIndexChanged.connect(self._invalidate_preview)

    def set_workflow_result(self, workflow_result):
        """Recibe el último resultado del análisis; cualquier nueva ejecución invalida lo previo."""
        self.workflow_result = workflow_result
        self.title_input.setEnabled(True)
        self.format_combo.setEnabled(True)
        self.business_result = None
        self.preview = None
        self.preview_opened = False
        self.artifact = None
        self.facts_table.clearContents()
        self.facts_table.setRowCount(0)
        self.facts_table.hide()
        self.facts_heading.hide()
        self.limitations_list.clear()
        self.limitations_list.hide()
        self.limitations_heading.hide()
        self.preview_label.setText("Vista previa: no generada")
        self.preview_label.hide()
        self.approval_check.hide()
        self.artifact_label.hide()
        self.open_artifact_button.hide()
        self.artifact_label.clear()
        self.approval_check.setChecked(False)
        self.approval_check.setEnabled(False)
        self.open_preview_button.setEnabled(False)
        self.finalize_button.setEnabled(False)
        self.open_artifact_button.setEnabled(False)
        self.preview_button.setEnabled(False)

        if workflow_result is None or not getattr(workflow_result, "reportable", False):
            self.source_label.setText("No hay un análisis auditado disponible.")
            self.status_label.setText(
                "Completa un análisis auditado antes de construir hechos o generar informes."
            )
            self.build_insights_button.setEnabled(False)
            self.workflow_state_changed.emit()
            return

        analysis = workflow_result.analysis_result
        audit = workflow_result.audit_report
        self.source_label.setText(
            f"Fuente: {analysis.source_name} · SHA-256: {analysis.source_sha256[:16]}… · "
            f"Auditoría: {audit.status.value} · {analysis.total_row_count} filas"
        )
        self.status_label.setText(
            "Análisis verificado. Puedes construir los hechos y limitaciones para el informe."
        )
        self.build_insights_button.setEnabled(True)
        self.workflow_state_changed.emit()

    def build_business_intelligence(self):
        self.business_result = None
        self.preview_button.setEnabled(False)
        self._invalidate_preview()
        if self.workflow_result is None or not self.workflow_result.reportable:
            self.status_label.setText(
                "Se requiere un análisis auditado y verificado para construir BI."
            )
            self.workflow_state_changed.emit()
            return None
        try:
            result = self.business_intelligence_engine.build(self.workflow_result)
        except BusinessIntelligenceError as exc:
            self.status_label.setText(str(exc))
            self.workflow_state_changed.emit()
            return None
        self.business_result = result
        self._render_business_result(result)
        self.facts_heading.show()
        self.facts_table.show()
        self.limitations_heading.show()
        self.limitations_list.show()
        self.preview_button.setEnabled(result.reportable)
        self.status_label.setText(
            f"BI construido: {len(result.facts)} hechos verificados y "
            f"{len(result.limitations)} limitaciones."
        )
        self.workflow_state_changed.emit()
        return result

    def _render_business_result(self, result):
        self.facts_table.setRowCount(len(result.facts))
        for row, insight in enumerate(result.facts):
            dimensions = (
                "Total general"
                if insight.is_grand_total
                else "; ".join(f"{column_id}: {value}" for column_id, value in insight.dimensions)
            )
            value = "—" if insight.value is None else str(insight.value)
            if insight.currency:
                value = f"{value} {insight.currency}"
            cells = (
                insight.title,
                value,
                dimensions,
                ", ".join(map(str, insight.source_row_numbers)),
                insight.kind.value,
            )
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if column == 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.facts_table.setItem(row, column, item)
            self.facts_table.item(row, 0).setToolTip("\n".join(insight.evidence))

        self.limitations_list.clear()
        for limitation in result.limitations:
            self.limitations_list.addItem(limitation.message or limitation.title)
        if not result.limitations:
            self.limitations_list.addItem("No se registraron advertencias ni limitaciones.")

    def _invalidate_preview(self, *_):
        if self.preview is None:
            return
        self.preview = None
        self.preview_opened = False
        self.preview_label.setText(
            "La configuración cambió. Debes generar una nueva vista previa."
        )
        self.open_preview_button.setEnabled(False)
        self.approval_check.setChecked(False)
        self.approval_check.setEnabled(False)
        self.approval_check.hide()
        self.finalize_button.setEnabled(False)
        self.artifact = None
        self.artifact_label.clear()
        self.open_artifact_button.setEnabled(False)
        self.workflow_state_changed.emit()

    def generate_preview(self):
        self._invalidate_preview()
        if self.business_result is None or not self.business_result.reportable:
            self.status_label.setText("Construye BI desde un análisis auditado antes de generar la vista previa.")
            return None
        try:
            report_format = REPORT_FORMATS[self.format_combo.currentText()]
            preview = self.report_generator.preview(
                self.business_result,
                report_format,
                title=self.title_input.text(),
                report_type="business_analysis",
            )
        except (ReportGenerationError, OSError, ValueError) as exc:
            self.status_label.setText(
                "No se pudo generar la vista previa: "
                + safe_error_message(
                    exc,
                    "Verifica los permisos y el espacio disponible para guardar el borrador.",
                )
            )
            self.workflow_state_changed.emit()
            return None

        self.preview = preview
        self.preview_opened = False
        self.preview_label.show()
        self.preview_label.setText(
            f"BORRADOR · {preview.format.value.upper()} · {preview.path.name}"
        )
        self.open_preview_button.setEnabled(True)
        self.approval_check.setChecked(False)
        self.approval_check.setEnabled(False)
        self.approval_check.hide()
        self.finalize_button.setEnabled(False)
        self.status_label.setText(
            "Vista previa generada. Ábrela y revísala antes de autorizar el informe final."
        )
        self.workflow_state_changed.emit()
        return preview

    def open_preview(self):
        if self.preview is None or not self.preview.path.is_file():
            self.status_label.setText("La vista previa no existe. Genera una nueva.")
            return False
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.preview.path)))
        self.preview_opened = bool(opened)
        self.approval_check.setEnabled(self.preview_opened)
        self.approval_check.setVisible(self.preview_opened)
        if self.preview_opened:
            self.status_label.setText(
                "Vista previa abierta. Después de revisarla puedes autorizar su finalización."
            )
        else:
            self.status_label.setText(
                "El sistema no pudo abrir la vista previa. Revisa el archivo manualmente."
            )
        self.workflow_state_changed.emit()
        return self.preview_opened

    def _update_finalize_enabled(self, checked):
        self.finalize_button.setEnabled(
            bool(checked)
            and self.preview is not None
            and self.preview_opened
            and self.business_result is not None
        )
        self.workflow_state_changed.emit()

    def finalize_report(self):
        if (
            self.preview is None
            or self.business_result is None
            or not self.preview_opened
            or not self.approval_check.isChecked()
        ):
            self.status_label.setText(
                "Abre la vista previa y marca la aprobación explícita antes de finalizar."
            )
            return None
        try:
            artifact = self.report_generator.finalize(
                self.preview,
                self.business_result,
                approved=True,
            )
        except (
            ReportApprovalRequiredError,
            ReportGenerationError,
            StaleReportPreviewError,
            OSError,
            ValueError,
        ) as exc:
            self.status_label.setText(
                "No se pudo finalizar el informe: "
                + safe_error_message(
                    exc,
                    "Verifica los permisos y el espacio disponible para guardar el informe.",
                )
            )
            return None

        self.artifact = artifact
        self.title_input.setEnabled(False)
        self.format_combo.setEnabled(False)
        self.preview = None
        self.approval_check.setEnabled(False)
        self.approval_check.setChecked(False)
        self.approval_check.hide()
        self.finalize_button.setEnabled(False)
        self.open_preview_button.setEnabled(False)
        self.open_artifact_button.setEnabled(True)
        self.artifact_label.show()
        self.open_artifact_button.show()
        self.artifact_label.setText(
            f"Informe final: {artifact.path.name}\n"
            f"SHA-256: {artifact.sha256}\n"
            f"Identidad corporativa: {artifact.brand_profile_id} · v{artifact.brand_version}"
        )
        self.status_label.setText("Informe final generado con aprobación explícita.")
        self.workflow_state_changed.emit()
        self.report_finalized.emit(artifact)
        return artifact

    def open_artifact(self):
        if self.artifact is None or not self.artifact.path.is_file():
            self.status_label.setText("No hay un informe final disponible.")
            return False
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.artifact.path)))
        if not opened:
            self.status_label.setText("El sistema no pudo abrir el informe final.")
        return bool(opened)
