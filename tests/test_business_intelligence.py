import unittest
from dataclasses import replace
from decimal import Decimal

from core.analytics.engine import AnalysisEngine
from core.analytics.models import AnalysisRequest, MetricDefinition, MetricOperation
from core.analytics.workflow import AnalysisWorkflowResult, WorkflowStatus
from core.audit.engine import AuditEngine
from core.audit.models import AuditFinding, AuditReport, AuditStatus, FindingSeverity
from core.business_intelligence.engine import (
    BusinessIntelligenceEngine,
    BusinessIntelligenceError,
    InsightKind,
)
from core.ingestion.dataset import Dataset, DatasetColumn, DatasetRow
from core.ingestion.semantic_mapping import ColumnMapping


class BusinessIntelligenceEngineTests(unittest.TestCase):
    def setUp(self):
        self.dataset = Dataset(
            source_name="pagos.csv",
            source_format="csv",
            source_sha256="d" * 64,
            sheet_name="pagos",
            header_row_number=1,
            columns=(
                DatasetColumn("column_0001", 1, "Región", "Región", True, False),
                DatasetColumn("column_0002", 2, "Importe", "Importe", True, False),
                DatasetColumn("column_0003", 3, "Cliente", "Cliente", True, False),
            ),
            rows=(
                DatasetRow(2, ("Norte", Decimal("1000.25"), "A-01"), 3, False),
                DatasetRow(3, ("Sur", "250.50", "A-02"), 3, False),
                DatasetRow(4, ("Norte", Decimal("50.25"), "A-03"), 3, False),
                DatasetRow(5, ("Sur", "0", "A-04"), 3, False),
            ),
            warnings=(),
        )
        self.mappings = (
            ColumnMapping("column_0001", "region", "text", "dimension", True),
            ColumnMapping("column_0002", "amount", "currency", "measure", True, currency="COP"),
            ColumnMapping("column_0003", "customer_id", "identifier", "identifier", True),
        )
        self.request = AnalysisRequest(
            group_by=("column_0001",),
            metrics=(
                MetricDefinition("total_amount", "Total importe", MetricOperation.SUM, "column_0002"),
                MetricDefinition("invoice_count", "Cantidad", MetricOperation.COUNT),
            ),
            include_grand_total=True,
        )
        self.analysis_result = AnalysisEngine().analyze(
            self.dataset, self.mappings, self.request
        )
        self.audit_report = AuditEngine().audit(
            self.dataset, self.mappings, self.request, self.analysis_result
        )
        self.workflow_result = AnalysisWorkflowResult(
            WorkflowStatus.COMPLETED,
            self.analysis_result,
            self.audit_report,
        )
        self.engine = BusinessIntelligenceEngine()

    def test_builds_facts_only_from_verified_analytical_results(self):
        result = self.engine.build(self.workflow_result)

        self.assertEqual(result.audit_status, AuditStatus.PASSED)
        self.assertEqual(result.source_sha256, self.dataset.source_sha256)
        self.assertEqual(len(result.facts), 6)
        self.assertTrue(all(item.kind is InsightKind.FACT for item in result.facts))
        self.assertTrue(result.reportable)

    def test_facts_preserve_decimal_values_dimensions_and_source_lineage(self):
        result = self.engine.build(self.workflow_result)
        north_total = next(
            item for item in result.facts
            if item.metric_name == "total_amount"
            and item.dimensions == (("column_0001", "Norte"),)
        )

        self.assertEqual(north_total.value, Decimal("1050.50"))
        self.assertEqual(north_total.currency, "COP")
        self.assertEqual(north_total.source_row_numbers, (2, 4))
        self.assertEqual(north_total.null_count, 0)
        self.assertEqual(north_total.non_null_count, 2)

    def test_grand_total_is_exposed_as_a_distinct_fact(self):
        result = self.engine.build(self.workflow_result)
        total = next(
            item for item in result.facts
            if item.metric_name == "total_amount" and item.is_grand_total
        )

        self.assertEqual(total.value, Decimal("1301.00"))
        self.assertEqual(total.source_row_numbers, (2, 3, 4, 5))

    def test_warnings_are_exposed_as_limitations(self):
        warning_report = replace(
            self.audit_report,
            status=AuditStatus.PASSED_WITH_WARNINGS,
            findings=(
                AuditFinding(
                    "DATA_QUALITY_WARNING",
                    FindingSeverity.WARNING,
                    "Hay filas que requieren revisión.",
                    (3,),
                ),
            ),
        )
        workflow = AnalysisWorkflowResult(
            WorkflowStatus.COMPLETED_WITH_WARNINGS,
            self.analysis_result,
            warning_report,
            warnings=("Hay filas que requieren revisión.",),
        )

        result = self.engine.build(workflow)

        self.assertTrue(result.reportable)
        self.assertTrue(any(item.kind is InsightKind.LIMITATION for item in result.insights))
        self.assertIn("Hay filas que requieren revisión.", result.warnings)

    def test_non_reportable_workflow_is_rejected(self):
        workflow = AnalysisWorkflowResult(
            WorkflowStatus.AUDIT_FAILED,
            self.analysis_result,
            replace(self.audit_report, status=AuditStatus.FAILED),
        )

        with self.assertRaises(BusinessIntelligenceError):
            self.engine.build(workflow)

    def test_workflow_without_audit_is_rejected(self):
        workflow = AnalysisWorkflowResult(
            WorkflowStatus.COMPLETED,
            self.analysis_result,
            None,
        )

        with self.assertRaises(BusinessIntelligenceError):
            self.engine.build(workflow)

    def test_audit_that_did_not_check_every_metric_is_rejected(self):
        incomplete_audit = replace(self.audit_report, checked_metric_count=1)
        workflow = AnalysisWorkflowResult(
            WorkflowStatus.COMPLETED,
            self.analysis_result,
            incomplete_audit,
        )

        with self.assertRaises(BusinessIntelligenceError):
            self.engine.build(workflow)

    def test_audit_for_another_source_is_rejected(self):
        mismatched_audit = replace(self.audit_report, source_sha256="e" * 64)
        workflow = AnalysisWorkflowResult(
            WorkflowStatus.COMPLETED,
            self.analysis_result,
            mismatched_audit,
        )

        with self.assertRaises(BusinessIntelligenceError):
            self.engine.build(workflow)

    def test_no_interpretations_or_recommendations_are_invented(self):
        result = self.engine.build(self.workflow_result)

        self.assertFalse(any(
            item.kind in {
                InsightKind.INTERPRETATION,
                InsightKind.HYPOTHESIS,
                InsightKind.RECOMMENDATION,
            }
            for item in result.insights
        ))


if __name__ == "__main__":
    unittest.main()
