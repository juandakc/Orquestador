import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from dataclasses import replace
from datetime import date
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.ai.analysis_planner import (
    AIAnalysisPlan,
    AnalysisPlanNotExecutableError,
    PeriodProposal,
    VisualizationProposal,
)
from core.ai.errors import AIProviderUnavailableError
from core.analytics.models import MetricDefinition, MetricOperation
from core.analytics.workflow import WorkflowStatus
from core.ingestion.preparation import DatasetPreparationService
from core.ingestion.semantic_mapping import ColumnMapping
from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from ui.main_window import MainWindow
from ui.pages.analysis_page import AnalysisPage


REPORT_STRUCTURE = (
    "title",
    "analysis_summary",
    "verified_results",
    "limitations",
    "audit_evidence",
    "source_lineage",
)


def valid_ai_plan():
    return AIAnalysisPlan(
        source_id="current_dataset",
        selected_column_ids=("column_0001", "column_0002"),
        dimensions=("column_0001",),
        indicators=(
            MetricDefinition(
                "total_amount",
                "Total importe",
                MetricOperation.SUM,
                "column_0002",
            ),
        ),
        filters=(),
        include_grand_total=True,
        periods=(),
        comparisons=(),
        visualizations=(
            VisualizationProposal(
                "table",
                ("column_0001",),
                ("total_amount",),
            ),
        ),
        report_structure=REPORT_STRUCTURE,
        assumptions=(),
        clarification_questions=(),
    )


class FakeAIPlanner:
    def __init__(self, plan=None, error=None):
        self.plan = plan or valid_ai_plan()
        self.error = error
        self.calls = []

    def propose(self, preparation, business_request, **kwargs):
        self.calls.append((preparation, business_request, kwargs))
        if self.error is not None:
            raise self.error
        return self.plan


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
            "Estado de pago,Importe,Fecha\n"
            "Pagadas,100.50,2026-01-02\n"
            "Por Pagar,200.00,2026-01-03\n"
            "Pagadas,50.25,2026-01-04\n",
            encoding="utf-8",
        )
        self.preparation = DatasetPreparationService().prepare(
            self.source,
            selected_sheet_name="pagos",
            header_row_number=1,
            column_mappings=(
                ColumnMapping("column_0001", "payment_status", "payment_status", "dimension", True),
                ColumnMapping("column_0002", "amount", "currency", "measure", True, currency="COP"),
                ColumnMapping("column_0003", "transaction_date", "date", "dimension", True),
            ),
        )
        self.page = AnalysisPage(self.context.analysis_workflow)
        self.addCleanup(self.page.close)

    def test_advanced_manual_controls_are_hidden_until_requested(self):
        self.assertTrue(self.page.manual_box.isHidden())
        self.assertFalse(self.page.manual_toggle.isChecked())
        self.assertTrue(self.page.results_box.isHidden())
        self.assertTrue(self.page.plan_preview.isHidden())
        self.assertTrue(self.page.approve_plan_button.isHidden())

        self.page.manual_toggle.click()

        self.assertFalse(self.page.manual_box.isHidden())
        self.assertIn("Ocultar", self.page.manual_toggle.text())

    def test_ai_plan_emits_a_review_stage_before_execution(self):
        page = AnalysisPage(
            self.context.analysis_workflow,
            ai_planner=FakeAIPlanner(),
        )
        self.addCleanup(page.close)
        page.set_preparation(self.preparation)
        page.plan_request_input.setPlainText("Total importe por estado de pago")
        proposals = []
        page.plan_ready.connect(proposals.append)

        page.propose_ai_plan()
        self._wait_for_planner(page)

        self.assertEqual(len(proposals), 1)
        self.assertIs(proposals[0], page.ai_plan)
        self.assertFalse(page.plan_preview.isHidden())
        self.assertTrue(page.approve_plan_button.isEnabled())

    def test_global_continue_button_proposes_reviews_and_executes_ai_plan(self):
        window = MainWindow(self.context)
        self.addCleanup(window.close)
        page = window.pages["analysis"]
        page.ai_planner = FakeAIPlanner()
        page.set_preparation(self.preparation)
        page.plan_request_input.setPlainText("Total importe por estado de pago")
        window.current_page = "analysis"
        window.workflow_step = 3
        window._update_workflow_controls()

        self.assertTrue(window.continue_button.isEnabled())
        self.assertEqual(window.continue_button.text(), "Proponer análisis")
        window.continue_button.click()
        self._wait_for_planner(page)

        self.assertEqual(window.workflow_step, 4)
        self.assertEqual(window.continue_button.text(), "Aprobar plan y ejecutar")
        self.assertTrue(window.continue_button.isEnabled())
        window.continue_button.click()

        self.assertIsNotNone(window.current_workflow_result)
        self.assertTrue(window.current_workflow_result.reportable)
        self.assertEqual(window.workflow_step, 5)
        self.assertEqual(window.continue_button.text(), "Continuar al informe")
        self.assertTrue(window.continue_button.isEnabled())

    def test_desktop_passes_confirmed_preparation_from_data_to_analysis(self):
        window = MainWindow(self.context)
        self.addCleanup(window.close)
        self.assertIs(
            window.pages["analysis"].ai_planner,
            self.context.ai_analysis_planner,
        )

        window.pages["data"].preparation_completed.emit(self.preparation)

        self.assertIs(window.pages["analysis"].preparation, self.preparation)
        self.assertIn("asignaciones confirmadas", window.context_status.text())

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

    def test_analysis_failures_do_not_expose_local_paths_or_exception_details(self):
        self.page.set_preparation(self.preparation)
        self.page.group_combo.setCurrentIndex(1)
        marker = "PRIVATE_PATH_C_Users_analyst_source_file"

        with patch.object(
            self.context.analysis_workflow,
            "execute",
            side_effect=OSError(f"cannot read {marker}"),
        ):
            result = self.page.run_analysis()

        self.assertIsNone(result)
        self.assertNotIn(marker, self.page.status_label.text())
        self.assertIn("Revisa los datos", self.page.status_label.text())

    def test_ai_request_field_has_a_persistent_accessible_label(self):
        self.assertIs(
            self.page.plan_request_label.buddy(),
            self.page.plan_request_input,
        )
        self.assertEqual(
            self.page.plan_request_input.accessibleName(),
            "Solicitud de análisis",
        )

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

    def test_gateway_plan_requires_review_before_deterministic_execution(self):
        planner = FakeAIPlanner()
        page = AnalysisPage(
            self.context.analysis_workflow,
            ai_planner=planner,
        )
        self.addCleanup(page.close)
        page.set_preparation(self.preparation)
        page.plan_request_input.setPlainText("Total importe por estado de pago")
        page.generate_plan_button.click()
        self._wait_for_planner(page)

        self.assertEqual(len(planner.calls), 1)
        self.assertFalse(page.last_result)
        self.assertTrue(page.approve_plan_button.isEnabled())
        self.assertIn("Total importe", page.plan_preview.toPlainText())
        self.assertIn("Estado de pago", page.plan_preview.toPlainText())

        page.approve_plan_button.click()

        self.assertIsNotNone(page.last_result)
        self.assertTrue(page.last_result.reportable)
        self.assertEqual(page.last_request.group_by, ("column_0001",))
        self.assertEqual(page.last_request.metrics[0].operation, MetricOperation.SUM)
        self.assertEqual(page.result_table.rowCount(), 3)

    def test_ai_plan_supports_multiple_confirmed_dimensions(self):
        plan = replace(
            valid_ai_plan(),
            selected_column_ids=("column_0001", "column_0002", "column_0003"),
            dimensions=("column_0001", "column_0003"),
            include_grand_total=False,
            visualizations=(
                VisualizationProposal(
                    "table",
                    ("column_0001", "column_0003"),
                    ("total_amount",),
                ),
            ),
        )
        page = AnalysisPage(
            self.context.analysis_workflow,
            ai_planner=FakeAIPlanner(plan=plan),
        )
        self.addCleanup(page.close)
        page.set_preparation(self.preparation)
        page.plan_request_input.setPlainText("Importe por estado y fecha")
        page.generate_plan_button.click()
        self._wait_for_planner(page)

        page.approve_plan_button.click()

        self.assertTrue(page.last_result.reportable)
        self.assertEqual(page.last_request.group_by, ("column_0001", "column_0003"))
        self.assertEqual(page.result_table.columnCount(), 4)
        self.assertEqual(page.result_table.rowCount(), 3)

    def test_unsupported_plan_cannot_be_approved_or_executed(self):
        plan = replace(
            valid_ai_plan(),
            periods=(
                PeriodProposal(
                    "column_0001",
                    "month",
                    date(2026, 1, 1),
                    date(2026, 12, 31),
                ),
            ),
        )
        page = AnalysisPage(
            self.context.analysis_workflow,
            ai_planner=FakeAIPlanner(plan=plan),
        )
        self.addCleanup(page.close)
        page.set_preparation(self.preparation)
        page.plan_request_input.setPlainText("Compara por mes")
        page.generate_plan_button.click()
        self._wait_for_planner(page)

        self.assertFalse(page.approve_plan_button.isEnabled())
        self.assertIn("periods.grouping", page.plan_preview.toPlainText())
        with self.assertRaises(AnalysisPlanNotExecutableError):
            page.ai_plan.to_analysis_request()
        self.assertIsNone(page.last_result)

    def test_gateway_failure_does_not_disable_manual_deterministic_analysis(self):
        page = AnalysisPage(
            self.context.analysis_workflow,
            ai_planner=FakeAIPlanner(error=AIProviderUnavailableError("Ollama no disponible.")),
        )
        self.addCleanup(page.close)
        page.set_preparation(self.preparation)
        page.plan_request_input.setPlainText("Total importe por estado de pago")
        page.generate_plan_button.click()
        self._wait_for_planner(page)

        self.assertTrue(page.run_button.isEnabled())
        self.assertIn("Ollama no disponible", page.plan_status_label.text())

        result = page.run_analysis()

        self.assertTrue(result.reportable)

    def test_changing_request_discards_a_late_plan_response(self):
        started = threading.Event()
        release = threading.Event()

        class SlowPlanner:
            def propose(self, preparation, business_request, *, cancellation):
                started.set()
                release.wait(2)
                cancellation.raise_if_cancelled()
                return valid_ai_plan()

        page = AnalysisPage(
            self.context.analysis_workflow,
            ai_planner=SlowPlanner(),
        )
        self.addCleanup(page.close)
        page.set_preparation(self.preparation)
        page.plan_request_input.setPlainText("Primera solicitud")
        page.generate_plan_button.click()
        self.assertTrue(started.wait(1))

        page.plan_request_input.setPlainText("Solicitud corregida")
        release.set()
        self._wait_for_planner(page)

        self.assertIsNone(page.ai_plan)
        self.assertFalse(page.approve_plan_button.isEnabled())
        self.assertIn("solicitud cambió", page.plan_status_label.text())

    @staticmethod
    def _wait_for_planner(page):
        deadline = time.monotonic() + 5
        while page.planning_in_progress and time.monotonic() < deadline:
            QApplication.processEvents()
            time.sleep(0.005)
        QApplication.processEvents()

        if page.planning_in_progress:
            raise AssertionError("El planificador de prueba no terminó dentro del límite.")


if __name__ == "__main__":
    unittest.main()
