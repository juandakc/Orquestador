import tempfile
import unittest
from decimal import Decimal
from dataclasses import replace
from pathlib import Path

from core.analytics.models import AnalysisRequest, MetricDefinition, MetricOperation
from core.analytics.workflow import AnalysisWorkflow, AnalysisWorkflowResult, WorkflowStatus
from core.ingestion.preparation import DatasetPreparationService, PreparationStatus
from core.ingestion.semantic_mapping import ColumnMapping


class AnalysisWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.source = Path(self.temp_dir.name) / "pagos.csv"
        self.service = DatasetPreparationService()
        self.workflow = AnalysisWorkflow()
        self.mappings = (
            ColumnMapping("column_0001", "payment_status", "payment_status", "dimension", True),
            ColumnMapping("column_0002", "amount", "currency", "measure", True, currency="COP"),
        )
        self.request = AnalysisRequest(
            group_by=("column_0001",),
            metrics=(
                MetricDefinition("total_amount", "Total importe", MetricOperation.SUM, "column_0002"),
            ),
            include_grand_total=True,
        )

    def write_source(self, amounts=("100.50", "200.00", "50.25")):
        rows = ["Estado de pago,Importe"]
        statuses = ("Pagadas", "Por Pagar", "Pagadas")
        rows.extend(f"{status},{amount}" for status, amount in zip(statuses, amounts))
        self.source.write_text("\n".join(rows) + "\n", encoding="utf-8")

    def prepare(self):
        return self.service.prepare(
            self.source,
            selected_sheet_name="pagos",
            header_row_number=1,
            column_mappings=self.mappings,
        )

    def test_completed_status_without_verified_audit_is_not_reportable(self):
        result = AnalysisWorkflowResult(
            WorkflowStatus.COMPLETED,
            None,
            None,
        )

        self.assertFalse(result.reportable)

    def test_workflow_runs_analysis_and_independent_audit(self):
        self.write_source()
        preparation = self.prepare()

        result = self.workflow.execute(preparation, self.request)

        self.assertEqual(preparation.status, PreparationStatus.READY_FOR_SEMANTIC_ANALYSIS)
        self.assertEqual(result.status, WorkflowStatus.COMPLETED)
        self.assertTrue(result.reportable)
        self.assertIsNotNone(result.analysis_result)
        self.assertEqual(result.audit_report.status.value, "passed")
        self.assertEqual(result.analysis_result.records[-1].metric("total_amount").value,  Decimal("350.75"))

    def test_workflow_blocks_when_sheet_or_header_selection_is_missing(self):
        self.write_source()
        preparation = self.service.prepare(self.source)

        result = self.workflow.execute(preparation, self.request)

        self.assertEqual(result.status, WorkflowStatus.PREPARATION_REQUIRED)
        self.assertFalse(result.reportable)
        self.assertIsNone(result.analysis_result)
        self.assertIsNone(result.audit_report)

    def test_workflow_blocks_when_mapping_is_missing_or_invalid(self):
        self.write_source()
        preparation = self.service.prepare(
            self.source,
            selected_sheet_name="pagos",
            header_row_number=1,
        )

        result = self.workflow.execute(preparation, self.request)

        self.assertEqual(preparation.status, PreparationStatus.MAPPING_REQUIRED)
        self.assertEqual(result.status, WorkflowStatus.PREPARATION_REQUIRED)
        self.assertFalse(result.reportable)

    def test_workflow_blocks_unconfirmed_mapping(self):
        self.write_source()
        invalid_mappings = (
            replace(self.mappings[0], confirmed_by_user=False),
            self.mappings[1],
        )
        preparation = self.service.prepare(
            self.source,
            selected_sheet_name="pagos",
            header_row_number=1,
            column_mappings=invalid_mappings,
        )

        result = self.workflow.execute(preparation, self.request)

        self.assertEqual(preparation.status, PreparationStatus.MAPPING_INVALID)
        self.assertEqual(result.status, WorkflowStatus.PREPARATION_REQUIRED)
        self.assertFalse(result.reportable)

    def test_analysis_failure_never_produces_a_reportable_result(self):
        self.write_source(("100.50", "no válido", "50.25"))
        preparation = self.prepare()

        result = self.workflow.execute(preparation, self.request)

        self.assertEqual(result.status, WorkflowStatus.ANALYSIS_FAILED)
        self.assertFalse(result.reportable)
        self.assertIsNone(result.audit_report)
        self.assertIsNotNone(result.error)

    def test_audit_failure_blocks_reportability(self):
        self.write_source()
        preparation = self.prepare()
        preparation = replace(
            preparation,
            quality_report=replace(
                preparation.quality_report,
                source_sha256="c" * 64,
            ),
        )

        result = self.workflow.execute(preparation, self.request)

        self.assertEqual(result.status, WorkflowStatus.AUDIT_FAILED)
        self.assertFalse(result.reportable)
        self.assertIsNotNone(result.analysis_result)
        self.assertEqual(result.audit_report.status.value, "failed")

    def test_quality_warnings_remain_visible_without_blocking_reportability(self):
        self.write_source(("100.50", "200.00", "100.50"))
        preparation = self.prepare()

        result = self.workflow.execute(preparation, self.request)

        self.assertEqual(result.status, WorkflowStatus.COMPLETED_WITH_WARNINGS)
        self.assertTrue(result.reportable)
        self.assertEqual(result.audit_report.status.value, "passed_with_warnings")
        self.assertTrue(result.warnings)


if __name__ == "__main__":
    unittest.main()
