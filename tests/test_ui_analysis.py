import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.analytics.workflow import WorkflowStatus
from core.ingestion.preparation import DatasetPreparationService
from core.ingestion.semantic_mapping import ColumnMapping
from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from ui.main_window import MainWindow
from ui.pages.analysis_page import AnalysisPage


class AnalysisPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.context = ApplicationContext.initialize(
            AppPaths(Path(self.temp_dir.name) / "orquestador")
        )
        self.source = Path(self.temp_dir.name) / "pagos.csv"
        self.source.write_text(
            "Estado de pago,Importe\nPagadas,100.50\nPor Pagar,200.00\nPagadas,50.25\n",
            encoding="utf-8",
        )
        self.preparation = DatasetPreparationService().prepare(
            self.source,
            selected_sheet_name="pagos",
            header_row_number=1,
            column_mappings=(
                ColumnMapping("column_0001", "payment_status", "payment_status", "dimension", True),
                ColumnMapping("column_0002", "amount", "currency", "measure", True, currency="COP"),
            ),
        )
        self.page = AnalysisPage(self.context.analysis_workflow)
        self.addCleanup(self.page.close)

    def test_desktop_passes_confirmed_preparation_from_data_to_analysis(self):
        window = MainWindow(self.context)
        self.addCleanup(window.close)

        window.pages["data"].preparation_completed.emit(self.preparation)

        self.assertIs(window.pages["analysis"].preparation, self.preparation)
        self.assertIn("mappings confirmados", window.context_status.text())

    def test_analysis_attempt_signal_carries_the_exact_request_and_workflow_result(self):
        self.page.set_preparation(self.preparation)
        observed = []
        self.page.analysis_attempted.connect(
            lambda result, request: observed.append((result, request))
        )

        result = self.page.run_analysis()

        self.assertEqual(len(observed), 1)
        self.assertIs(observed[0][0], result)
        self.assertEqual(observed[0][1], self.page.last_request)
        self.assertTrue(result.reportable)

    def test_analysis_is_blocked_until_a_prepared_dataset_is_supplied(self):
        self.page.run_analysis()

        self.assertIsNone(self.page.last_result)
        self.assertIn("prepar", self.page.status_label.text().casefold())

    def test_analysis_runs_and_displays_only_after_verified_audit(self):
        self.page.set_preparation(self.preparation)

        self.page.group_combo.setCurrentIndex(1)
        self.assertEqual(self.page.group_combo.currentData(), "column_0001")
        self.assertEqual(self.page.metric_table.rowCount(), 1)

        self.page.grand_total_check.setChecked(True)
        self.page.run_analysis()

        self.assertEqual(self.page.last_result.status, WorkflowStatus.COMPLETED)
        self.assertTrue(self.page.last_result.reportable)
        self.assertEqual(self.page.audit_label.text(), "Auditoría: verificada")
        self.assertEqual(self.page.result_table.rowCount(), 3)
        self.assertIn("350.75", self.page.result_table.item(2, 1).text())
        self.assertIn("3 filas", self.page.coverage_label.text())

    def test_confirmed_text_filter_is_applied_and_reported_in_coverage(self):
        self.page.set_preparation(self.preparation)
        self.page.add_filter()
        self.page.filter_table.cellWidget(0, 0).setCurrentIndex(1)
        self.page.filter_table.cellWidget(0, 1).setCurrentText("Es igual a")
        self.page.filter_table.cellWidget(0, 2).setText("Pagadas")

        self.page.run_analysis()

        self.assertTrue(
            self.page.last_result.reportable,
            f"status={self.page.last_result.status}; error={self.page.last_result.error}; "
            f"findings={self.page.last_result.audit_report.findings if self.page.last_result.audit_report else None}",
        )
        self.assertEqual(self.page.last_result.analysis_result.included_row_count, 2)
        self.assertEqual(self.page.last_result.analysis_result.excluded_row_count, 1)
        self.assertEqual(self.page.result_table.rowCount(), 1)
        self.assertIn("1 excluidas", self.page.coverage_label.text())

    def test_numeric_filter_does_not_offer_text_contains_operator(self):
        self.page.set_preparation(self.preparation)
        self.page.add_filter()
        self.page.filter_table.cellWidget(0, 0).setCurrentIndex(2)

        operators = [
            self.page.filter_table.cellWidget(0, 1).itemText(index)
            for index in range(self.page.filter_table.cellWidget(0, 1).count())
        ]

        self.assertNotIn("Contiene", operators)
        self.assertIn("Es igual a", operators)

    def test_invalid_metric_configuration_does_not_show_stale_verified_results(self):
        self.page.set_preparation(self.preparation)
        self.page.run_analysis()
        self.assertIsNotNone(self.page.last_result)

        self.page.metric_table.cellWidget(0, 0).setText("   ")
        self.page.run_analysis()

        self.assertIsNone(self.page.last_result)
        self.assertEqual(self.page.result_table.rowCount(), 0)
        self.assertIn("nombre", self.page.status_label.text().casefold())


if __name__ == "__main__":
    unittest.main()
