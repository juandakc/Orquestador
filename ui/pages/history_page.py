"""Consulta del historial persistido de análisis y entregables por proyecto."""

import json

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.platform.work_history import (
    HistoryIntegrityError,
    HistoryNotFoundError,
    HistoryValidationError,
)
from ui.table_style import configure_data_table
from ui.error_messages import safe_error_message
from ui.theme import PAGE_CONTENT_MARGINS, PAGE_SECTION_SPACING


class HistoryPage(QWidget):
    """Muestra ejecuciones y entregables finales; verifica el hash antes de abrirlos."""

    def __init__(self, history_service, parent=None):
        super().__init__(parent)
        self.history_service = history_service
        self.project = None
        self.analysis_runs = []
        self.report_artifacts = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*PAGE_CONTENT_MARGINS)
        layout.setSpacing(PAGE_SECTION_SPACING)

        heading = QLabel("Historial del proyecto")
        heading.setObjectName("sectionTitle")
        description = QLabel(
            "Consulta ejecuciones, estado de auditoría y entregables finales. "
            "Los archivos se verifican por SHA-256 antes de abrirse."
        )
        description.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(description)

        toolbar = QHBoxLayout()
        self.project_label = QLabel("Sin proyecto seleccionado")
        self.project_label.setObjectName("muted")
        toolbar.addWidget(self.project_label)
        toolbar.addStretch(1)
        self.refresh_button = QPushButton("Actualizar historial")
        toolbar.addWidget(self.refresh_button)
        layout.addLayout(toolbar)

        layout.addWidget(QLabel("Ejecuciones de análisis"))
        self.run_table = QTableWidget(0, 6)
        configure_data_table(self.run_table)
        self.run_table.setHorizontalHeaderLabels(
            ("Fecha", "Archivo fuente", "Estado", "Auditoría", "Filas", "SHA-256")
        )
        self.run_table.horizontalHeader().setStretchLastSection(True)
        self.run_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.run_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.run_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.run_table.setMaximumHeight(230)
        layout.addWidget(self.run_table)

        self.detail_label = QLabel("Selecciona una ejecución para consultar sus detalles.")
        self.detail_label.setWordWrap(True)
        self.detail_label.setObjectName("muted")
        layout.addWidget(self.detail_label)

        layout.addWidget(QLabel("Informes finales"))
        self.report_table = QTableWidget(0, 4)
        configure_data_table(self.report_table)
        self.report_table.setHorizontalHeaderLabels(
            ("Informe", "Formato", "Fecha", "Disponibilidad")
        )
        self.report_table.horizontalHeader().setStretchLastSection(True)
        self.report_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.report_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.report_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.report_table.setMaximumHeight(190)
        layout.addWidget(self.report_table)

        actions = QHBoxLayout()
        self.open_report_button = QPushButton("Verificar y abrir informe seleccionado")
        self.open_report_button.setObjectName("primaryButton")
        self.open_report_button.setEnabled(False)
        actions.addWidget(self.open_report_button)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.status_label = QLabel("Selecciona un proyecto para consultar su historial.")
        self.status_label.setWordWrap(True)
        self.status_label.setAccessibleName("Estado del historial")
        layout.addWidget(self.status_label)
        layout.addStretch(1)

        self.refresh_button.clicked.connect(self.refresh)
        self.run_table.currentCellChanged.connect(self._show_run_details)
        self.report_table.itemSelectionChanged.connect(self._update_open_enabled)
        self.open_report_button.clicked.connect(self.open_selected_report)

    def set_project(self, project):
        self.project = project
        self.refresh()

    def refresh(self):
        self.run_table.setRowCount(0)
        self.report_table.setRowCount(0)
        self.analysis_runs = []
        self.report_artifacts = []
        self.detail_label.setText("Selecciona una ejecución para consultar sus detalles.")
        self.open_report_button.setEnabled(False)

        if self.project is None:
            self.project_label.setText("Sin proyecto seleccionado")
            self.status_label.setText(
                "Selecciona un proyecto para consultar su historial."
            )
            return

        self.project_label.setText(f"Proyecto: {self.project.name}")
        try:
            self.analysis_runs = self.history_service.list_analysis_runs(
                self.project.id,
                limit=100,
            )
            self.report_artifacts = self.history_service.list_report_artifacts(
                self.project.id,
                limit=100,
            )
        except (HistoryValidationError, OSError, ValueError) as exc:
            self.status_label.setText(
                "No se pudo consultar el historial: "
                + safe_error_message(
                    exc,
                    "Ocurrió un problema de almacenamiento local. Verifica los permisos e inténtalo nuevamente.",
                )
            )
            return

        self.run_table.setRowCount(len(self.analysis_runs))
        for row, run in enumerate(self.analysis_runs):
            audit_label = (
                "No ejecutada"
                if run.audit_status is None
                else "Verificada"
                if run.reportable
                else "Fallida / no verificada"
            )
            row_count = (
                "—"
                if run.total_row_count is None
                else f"{run.included_row_count}/{run.total_row_count}"
                f" (excluidas {run.excluded_row_count})"
            )
            values = (
                run.created_at.replace("T", " "),
                run.source_name,
                run.workflow_status,
                audit_label,
                row_count,
                run.source_sha256[:16] + "…",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, run.id)
                self.run_table.setItem(row, column, item)

        self.report_table.setRowCount(len(self.report_artifacts))
        for row, artifact in enumerate(self.report_artifacts):
            values = (
                artifact.title,
                artifact.format.value.upper(),
                artifact.created_at.replace("T", " "),
                "Disponible" if artifact.available else "No disponible",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, artifact.id)
                self.report_table.setItem(row, column, item)

        if self.analysis_runs:
            self.run_table.selectRow(0)
        if self.report_artifacts:
            self.report_table.selectRow(0)
        self._update_open_enabled()
        if not self.analysis_runs and not self.report_artifacts:
            self.status_label.setText(
                "Este proyecto aún no tiene actividad. "
                "Ejecuta un análisis y aprueba un informe para iniciar el historial."
            )
        else:
            self.status_label.setText(
                f"{len(self.analysis_runs)} ejecuciones · "
                f"{len(self.report_artifacts)} informes finales."
            )

    def _show_run_details(self, current_row, current_column, previous_row, previous_column):
        if not 0 <= current_row < len(self.analysis_runs):
            self.detail_label.setText("Selecciona una ejecución para consultar sus detalles.")
            return
        run = self.analysis_runs[current_row]
        try:
            snapshot = json.loads(run.result_json)
            analysis = snapshot.get("analysis")
            if analysis is None:
                details = "El motor no produjo un resultado analítico."
            else:
                metrics = []
                for record in analysis.get("records", []):
                    for metric in record.get("metrics", []):
                        value = metric.get("value")
                        if isinstance(value, dict) and value.get("type") == "decimal":
                            value = value.get("value")
                        metrics.append(f"{metric.get('label')}: {value}")
                details = "; ".join(metrics[:6]) or "No hay métricas para mostrar."
            self.detail_label.setText(
                f"Ejecución: {run.id}\n"
                f"Estado: {run.workflow_status} · Auditoría: {run.audit_status or 'no ejecutada'}\n"
                f"SHA-256 fuente: {run.source_sha256}\n{details}"
            )
        except (TypeError, ValueError, AttributeError):
            self.detail_label.setText(
                f"Ejecución: {run.id}. El snapshot no se puede interpretar."
            )

    def _update_open_enabled(self):
        self.open_report_button.setEnabled(
            self.project is not None and self.report_table.currentRow() >= 0
        )

    def open_selected_report(self):
        row = self.report_table.currentRow()
        if not 0 <= row < self.report_table.rowCount():
            self.status_label.setText("Selecciona un informe final.")
            return False
        item = self.report_table.item(row, 0)
        artifact_id = item.data(Qt.ItemDataRole.UserRole)
        try:
            path = self.history_service.verify_report_path(artifact_id)
        except (HistoryIntegrityError, HistoryNotFoundError, OSError, ValueError) as exc:
            self.refresh()
            self.status_label.setText(
                "No se pudo verificar la integridad del informe: "
                + safe_error_message(
                    exc,
                    "Ocurrió un problema de almacenamiento local. Verifica que el archivo siga disponible.",
                )
            )
            return False

        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self.status_label.setText(
                "El archivo superó la verificación, pero el sistema no pudo abrirlo."
            )
            return False
        self.status_label.setText(
            f"Informe verificado y abierto: {path.name} · SHA-256 correcto."
        )
        return True
