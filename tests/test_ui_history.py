import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.analytics.models import AnalysisRequest, MetricDefinition, MetricOperation
from core.analytics.workflow import AnalysisWorkflow
from core.ingestion.semantic_mapping import ColumnMapping
from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from core.reporting.models import ReportArtifact, ReportFormat
from ui.main_window import MainWindow
from ui.pages.history_page import HistoryPage


class HistoryPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.paths = AppPaths(Path(self.temp_dir.name) / "orquestador")
        self.context = ApplicationContext.initialize(self.paths)
        self.project = self.context.projects.create_project("Cartera")
        self.source = Path(self.temp_dir.name) / "cartera.csv"
        self.source.write_text(
            "Estado de pago,Importe\nPagadas,100.00\nPor Pagar,50.00\n",
            encoding="utf-8",
        )
        self.source_file = self.context.source_files.register_source_file(
            self.project.id,
            self.source,
        )
        preparation = self.context.prepare_source_file(
            self.source_file.id,
            selected_sheet_name="cartera",
            header_row_number=1,
            column_mappings=(
                ColumnMapping("column_0001", "payment_status", "payment_status", "dimension", True),
                ColumnMapping("column_0002", "amount", "currency", "measure", True, currency="COP"),
            ),
        )
        self.request = AnalysisRequest(
            group_by=("column_0001",),
            metrics=(
                MetricDefinition("total_amount", "Total importe", MetricOperation.SUM, "column_0002"),
            ),
            include_grand_total=True,
        )
        self.workflow_result = AnalysisWorkflow().execute(preparation, self.request)
        self.run = self.context.work_history.record_analysis_run(
            self.project.id,
            self.source_file.id,
            self.workflow_result,
            self.request,
        )
        report_path = self.paths.reports_dir / "informe.pdf"
        report_path.write_bytes(b"Informe final")
        self.artifact = ReportArtifact(
            artifact_id="history-report-001",
            title="Informe de cartera",
            report_type="business_analysis",
            format=ReportFormat.PDF,
            path=report_path,
            sha256=hashlib.sha256(report_path.read_bytes()).hexdigest(),
            source_sha256=self.workflow_result.analysis_result.source_sha256,
            data_fingerprint="a" * 64,
            brand_profile_id="marina_vital",
            brand_version="1.0",
            draft=False,
        )
        self.report = self.context.work_history.record_report_artifact(
            self.run.id,
            self.artifact,
        )
        self.page = HistoryPage(self.context.work_history)
        self.addCleanup(self.page.close)

    def test_history_page_explains_when_project_has_no_activity(self):
        empty_project = self.context.projects.create_project("Proyecto nuevo")

        self.page.set_project(empty_project)

        self.assertEqual(self.page.run_table.rowCount(), 0)
        self.assertEqual(self.page.report_table.rowCount(), 0)
        self.assertIn(
            "aún no tiene actividad",
            self.page.status_label.text().casefold(),
        )

    def test_history_page_lists_analysis_runs_and_final_reports(self):
        self.page.set_project(self.project)

        self.assertEqual(self.page.run_table.rowCount(), 1)
        self.assertEqual(self.page.report_table.rowCount(), 1)
        self.assertIn("verificada", self.page.run_table.item(0, 3).text().casefold())
        self.assertIn("Disponible", self.page.report_table.item(0, 3).text())

    def test_opening_a_report_verifies_its_hash_before_using_the_os_handler(self):
        self.page.set_project(self.project)
        self.page.report_table.selectRow(0)

        with patch("ui.pages.history_page.QDesktopServices.openUrl", return_value=True) as opener:
            self.assertTrue(self.page.open_selected_report())
            opener.assert_called_once()

        self.artifact.path.write_bytes(b"Informe alterado")
        with patch("ui.pages.history_page.QDesktopServices.openUrl") as opener:
            self.assertFalse(self.page.open_selected_report())
            opener.assert_not_called()
        self.assertIn("integridad", self.page.status_label.text().casefold())

    def test_main_window_records_analysis_and_final_report_in_history(self):
        window = MainWindow(self.context)
        self.addCleanup(window.close)
        window._on_project_selected(self.project)
        window._on_source_file_selected(self.source_file)

        window.pages["analysis"].analysis_attempted.emit(
            self.workflow_result,
            self.request,
        )
        self.assertIsNotNone(window.current_analysis_run_id)
        self.assertEqual(window.pages["history"].run_table.rowCount(), 2)

        window.pages["analysis"].analysis_completed.emit(self.workflow_result)
        second_path = self.paths.reports_dir / "informe-ventana.pdf"
        second_path.write_bytes(b"Informe final desde ventana")
        second_artifact = replace(
            self.artifact,
            artifact_id="history-report-002",
            title="Informe registrado desde ventana",
            path=second_path,
            sha256=hashlib.sha256(second_path.read_bytes()).hexdigest(),
        )
        window.pages["reports"].report_finalized.emit(second_artifact)

        self.assertEqual(window.pages["history"].report_table.rowCount(), 2)
        stored = self.context.work_history.list_report_artifacts(self.project.id)
        self.assertIn(second_artifact.artifact_id, {item.id for item in stored})

    def test_history_storage_errors_do_not_expose_local_paths(self):
        self.page.set_project(self.project)
        marker = "PRIVATE_PATH_C_Users_analyst_history_sqlite3"

        with patch.object(
            self.context.work_history,
            "list_analysis_runs",
            side_effect=OSError(f"cannot read {marker}"),
        ):
            self.page.refresh()

        self.assertNotIn(marker, self.page.status_label.text())
        self.assertIn("almacenamiento local", self.page.status_label.text())

    def test_report_verification_errors_do_not_expose_local_paths(self):
        self.page.set_project(self.project)
        self.page.report_table.selectRow(0)
        marker = "PRIVATE_PATH_C_Users_analyst_report_pdf"

        with patch.object(
            self.context.work_history,
            "verify_report_path",
            side_effect=OSError(f"cannot access {marker}"),
        ):
            result = self.page.open_selected_report()

        self.assertFalse(result)
        self.assertNotIn(marker, self.page.status_label.text())
        self.assertIn("almacenamiento local", self.page.status_label.text())

    def test_main_window_does_not_expose_local_paths_when_saving_history(self):
        window = MainWindow(self.context)
        self.addCleanup(window.close)
        window._on_project_selected(self.project)
        window._on_source_file_selected(self.source_file)
        marker = "PRIVATE_PATH_C_Users_analyst_history_write"

        with patch.object(
            self.context.work_history,
            "record_analysis_run",
            side_effect=OSError(f"cannot write {marker}"),
        ):
            window._on_analysis_attempted(self.workflow_result, self.request)

        self.assertNotIn(marker, window.context_status.text())
        self.assertIn("almacenamiento local", window.context_status.text())

    def test_main_window_does_not_expose_local_paths_when_registering_reports(self):
        window = MainWindow(self.context)
        self.addCleanup(window.close)
        window.current_analysis_run_id = self.run.id
        marker = "PRIVATE_PATH_C_Users_analyst_report_registry"

        with patch.object(
            self.context.work_history,
            "record_report_artifact",
            side_effect=OSError(f"cannot write {marker}"),
        ):
            window._on_report_finalized(self.artifact)

        self.assertNotIn(marker, window.context_status.text())
        self.assertIn("almacenamiento local", window.context_status.text())

    def test_history_page_has_a_clear_empty_state_without_a_project(self):
        empty = HistoryPage(self.context.work_history)
        self.addCleanup(empty.close)
        empty.set_project(None)

        self.assertEqual(empty.run_table.rowCount(), 0)
        self.assertEqual(empty.report_table.rowCount(), 0)
        self.assertIn("proyecto", empty.status_label.text().casefold())


if __name__ == "__main__":
    unittest.main()
