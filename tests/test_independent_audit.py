import unittest
from dataclasses import replace
from decimal import Decimal

from core.analytics.engine import (
    AnalysisEngine,
    AnalysisRequest,
    MetricDefinition,
    MetricOperation,
)
from core.analytics.models import FilterCondition, FilterOperator
from core.audit.engine import AuditEngine
from core.audit.models import AuditStatus
from core.ingestion.dataset import Dataset, DatasetColumn, DatasetRow
from core.ingestion.quality import DataQualityFinding, DataQualityReport
from core.ingestion.semantic_mapping import ColumnMapping


class IndependentAuditEngineTests(unittest.TestCase):
    def setUp(self):
        self.dataset = Dataset(
            source_name="pagos.csv",
            source_format="csv",
            source_sha256="b" * 64,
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
        self.analysis = AnalysisEngine().analyze(self.dataset, self.mappings, self.request)
        self.auditor = AuditEngine()

    def test_independent_recomputation_passes_for_untampered_result(self):
        report = self.auditor.audit(
            self.dataset, self.mappings, self.request, self.analysis
        )

        self.assertEqual(report.status, AuditStatus.PASSED)
        self.assertTrue(report.verified)
        self.assertEqual(report.checked_row_count, 4)
        self.assertEqual(report.checked_record_count, 3)
        self.assertEqual(report.checked_metric_count, 6)
        self.assertEqual(report.findings, ())

    def test_metric_with_no_source_values_is_audited_with_warning(self):
        dataset = replace(self.dataset, rows=())
        request = AnalysisRequest(
            group_by=(),
            metrics=(
                MetricDefinition("total_amount", "Total importe", MetricOperation.SUM, "column_0002"),
            ),
        )
        analysis = AnalysisEngine().analyze(dataset, self.mappings, request)

        report = self.auditor.audit(dataset, self.mappings, request, analysis)

        self.assertEqual(report.status, AuditStatus.PASSED_WITH_WARNINGS)
        self.assertTrue(any(finding.code == "METRIC_NO_VALUES" for finding in report.findings))

    def test_data_quality_report_findings_are_included_in_audit(self):
        quality_report = DataQualityReport(
            source_name="pagos.csv",
            sheet_name="pagos",
            row_count=4,
            blank_row_count=0,
            source_sha256=self.dataset.source_sha256,
            findings=(
                DataQualityFinding(
                    code="mixed_types",
                    severity="warning",
                    message="La columna Importe contiene tipos mixtos.",
                    column_id="column_0002",
                    row_numbers=(3,),
                ),
            ),
        )

        report = self.auditor.audit(
            self.dataset,
            self.mappings,
            self.request,
            self.analysis,
            quality_report=quality_report,
        )

        self.assertEqual(report.status, AuditStatus.PASSED_WITH_WARNINGS)
        quality_finding = next(
            finding for finding in report.findings
            if finding.code == "DATA_QUALITY_MIXED_TYPES"
        )
        self.assertEqual(quality_finding.column_id, "column_0002")
        self.assertEqual(quality_finding.affected_row_numbers, (3,))

    def test_quality_report_with_same_name_but_different_hash_fails_audit(self):
        quality_report = DataQualityReport(
            source_name="pagos.csv",
            sheet_name="pagos",
            row_count=4,
            blank_row_count=0,
            source_sha256="c" * 64,
            findings=(),
        )

        report = self.auditor.audit(
            self.dataset,
            self.mappings,
            self.request,
            self.analysis,
            quality_report=quality_report,
        )

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "QUALITY_REPORT_SOURCE_MISMATCH" for finding in report.findings))

    def test_quality_report_invalid_row_evidence_fails_audit(self):
        quality_report = DataQualityReport(
            source_name="pagos.csv",
            sheet_name="pagos",
            row_count=4,
            blank_row_count=0,
            source_sha256=self.dataset.source_sha256,
            findings=(
                DataQualityFinding(
                    code="mixed_types",
                    severity="warning",
                    message="Evidencia incorrecta.",
                    row_numbers=("tres",),
                ),
            ),
        )

        report = self.auditor.audit(
            self.dataset,
            self.mappings,
            self.request,
            self.analysis,
            quality_report=quality_report,
        )

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "QUALITY_FINDING_INVALID" for finding in report.findings))

    def test_unknown_quality_severity_fails_closed(self):
        quality_report = DataQualityReport(
            source_name="pagos.csv",
            sheet_name="pagos",
            row_count=4,
            blank_row_count=0,
            source_sha256=self.dataset.source_sha256,
            findings=(
                DataQualityFinding(
                    code="unknown_condition",
                    severity="unrecognized",
                    message="La severidad no está catalogada.",
                ),
            ),
        )

        report = self.auditor.audit(
            self.dataset,
            self.mappings,
            self.request,
            self.analysis,
            quality_report=quality_report,
        )

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "DATA_QUALITY_UNKNOWN_CONDITION" for finding in report.findings))

    def test_data_quality_report_from_another_source_fails_audit(self):
        quality_report = DataQualityReport(
            source_name="otro.csv",
            sheet_name="pagos",
            row_count=4,
            blank_row_count=0,
            source_sha256="c" * 64,
            findings=(),
        )

        report = self.auditor.audit(
            self.dataset,
            self.mappings,
            self.request,
            self.analysis,
            quality_report=quality_report,
        )

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "QUALITY_REPORT_SOURCE_MISMATCH" for finding in report.findings))

    def test_dataset_quality_warnings_produce_passed_with_warnings(self):
        dataset = replace(self.dataset, warnings=("Se detectó una fila irregular.",))
        analysis = AnalysisEngine().analyze(dataset, self.mappings, self.request)

        report = self.auditor.audit(dataset, self.mappings, self.request, analysis)

        self.assertEqual(report.status, AuditStatus.PASSED_WITH_WARNINGS)
        self.assertTrue(report.verified)
        self.assertTrue(any(finding.code == "DATA_QUALITY_WARNING" for finding in report.findings))

    def test_tampered_metric_value_fails_audit(self):
        first = self.analysis.records[0]
        metric = replace(first.metrics[0], value=Decimal("999999"))
        tampered_record = replace(first, metrics=(metric, first.metrics[1]))
        tampered = replace(
            self.analysis,
            records=(tampered_record, *self.analysis.records[1:]),
        )

        report = self.auditor.audit(self.dataset, self.mappings, self.request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "METRIC_VALUE_MISMATCH" for finding in report.findings))

    def test_tampered_metric_null_counts_fail_audit(self):
        first = self.analysis.records[0]
        metric = replace(first.metrics[0], null_count=1)
        tampered_record = replace(first, metrics=(metric, first.metrics[1]))
        tampered = replace(
            self.analysis,
            records=(tampered_record, *self.analysis.records[1:]),
        )

        report = self.auditor.audit(self.dataset, self.mappings, self.request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "METRIC_COUNT_MISMATCH" for finding in report.findings))

    def test_inconsistent_dataset_row_metadata_fails_audit(self):
        dataset = replace(
            self.dataset,
            rows=(
                replace(self.dataset.rows[0], is_blank=True),
                *self.dataset.rows[1:],
            ),
        )

        report = self.auditor.audit(dataset, self.mappings, self.request, self.analysis)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "SOURCE_ROW_METADATA_INVALID" for finding in report.findings))

    def test_source_hash_mismatch_fails_audit(self):
        tampered = replace(self.analysis, source_sha256="c" * 64)

        report = self.auditor.audit(self.dataset, self.mappings, self.request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "SOURCE_IDENTITY_MISMATCH" for finding in report.findings))

    def test_missing_source_row_in_group_lineage_fails_audit(self):
        first = self.analysis.records[0]
        tampered_record = replace(first, source_row_numbers=(2,))
        tampered = replace(
            self.analysis,
            records=(tampered_record, *self.analysis.records[1:]),
        )

        report = self.auditor.audit(self.dataset, self.mappings, self.request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "ROW_LINEAGE_MISMATCH" for finding in report.findings))

    def test_duplicate_source_row_across_groups_fails_audit(self):
        first, second, total = self.analysis.records
        tampered_second = replace(second, source_row_numbers=(3, 4))
        tampered = replace(self.analysis, records=(first, tampered_second, total))

        report = self.auditor.audit(self.dataset, self.mappings, self.request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "ROW_LINEAGE_DUPLICATED" for finding in report.findings))

    def test_group_dimension_mismatch_fails_audit(self):
        first = self.analysis.records[0]
        tampered_record = replace(first, dimensions=(("column_0001", "Sur"),))
        tampered = replace(
            self.analysis,
            records=(tampered_record, *self.analysis.records[1:]),
        )

        report = self.auditor.audit(self.dataset, self.mappings, self.request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "GROUP_DIMENSION_MISMATCH" for finding in report.findings))

    def test_tampered_grand_total_value_fails_independent_recomputation(self):
        total = self.analysis.records[-1]
        metric = replace(total.metrics[0], value=Decimal("1"))
        tampered_total = replace(total, metrics=(metric, total.metrics[1]))
        tampered = replace(
            self.analysis,
            records=(*self.analysis.records[:-1], tampered_total),
        )

        report = self.auditor.audit(self.dataset, self.mappings, self.request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "METRIC_VALUE_MISMATCH" for finding in report.findings))

    def test_missing_grand_total_fails_audit(self):
        tampered = replace(self.analysis, records=self.analysis.records[:-1])

        report = self.auditor.audit(self.dataset, self.mappings, self.request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "GRAND_TOTAL_MISSING" for finding in report.findings))

    def test_inconsistent_row_counts_fail_audit(self):
        tampered = replace(self.analysis, included_row_count=3, excluded_row_count=1)

        report = self.auditor.audit(self.dataset, self.mappings, self.request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "ROW_COUNT_RECONCILIATION_FAILED" for finding in report.findings))

    def test_empty_dataset_is_passed_with_warning_not_silent_success(self):
        dataset = replace(self.dataset, rows=())
        request = AnalysisRequest(
            group_by=(),
            metrics=(MetricDefinition("rows", "Filas", MetricOperation.COUNT),),
        )
        analysis = AnalysisEngine().analyze(dataset, self.mappings, request)

        report = self.auditor.audit(dataset, self.mappings, request, analysis)

        self.assertEqual(report.status, AuditStatus.PASSED_WITH_WARNINGS)
        self.assertTrue(any(finding.code == "EMPTY_DATASET" for finding in report.findings))

    def test_audit_passes_filtered_analysis_and_reconciles_excluded_rows(self):
        request = replace(
            self.request,
            include_grand_total=False,
            filters=(FilterCondition("column_0001", FilterOperator.EQUALS, "Norte"),),
        )
        analysis = AnalysisEngine().analyze(self.dataset, self.mappings, request)

        report = self.auditor.audit(self.dataset, self.mappings, request, analysis)

        self.assertEqual(report.status, AuditStatus.PASSED)
        self.assertEqual(analysis.included_row_count, 2)
        self.assertEqual(analysis.excluded_row_count, 2)
        self.assertEqual(analysis.records[0].source_row_numbers, (2, 4))

    def test_audit_rejects_metric_currency_that_differs_from_confirmed_mapping(self):
        record = self.analysis.records[0]
        metric = replace(record.metrics[0], currency="USD")
        tampered_record = replace(
            record,
            metrics=(metric, *record.metrics[1:]),
        )
        tampered = replace(
            self.analysis,
            records=(tampered_record, *self.analysis.records[1:]),
        )

        report = self.auditor.audit(self.dataset, self.mappings, self.request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(
            finding.code == "METRIC_CURRENCY_MISMATCH"
            for finding in report.findings
        ))

    def test_audit_fails_when_filtered_out_row_is_included_in_lineage(self):
        request = replace(
            self.request,
            include_grand_total=False,
            filters=(FilterCondition("column_0001", FilterOperator.EQUALS, "Norte"),),
        )
        analysis = AnalysisEngine().analyze(self.dataset, self.mappings, request)
        tampered_record = replace(
            analysis.records[0],
            source_row_numbers=(2, 3, 4),
        )
        tampered = replace(analysis, records=(tampered_record,))

        report = self.auditor.audit(self.dataset, self.mappings, request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "ROW_LINEAGE_MISMATCH" for finding in report.findings))

    def test_audit_fails_when_filter_counts_do_not_reconcile(self):
        request = replace(
            self.request,
            include_grand_total=False,
            filters=(FilterCondition("column_0001", FilterOperator.EQUALS, "Norte"),),
        )
        analysis = AnalysisEngine().analyze(self.dataset, self.mappings, request)
        tampered = replace(analysis, excluded_row_count=1)

        report = self.auditor.audit(self.dataset, self.mappings, request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "ROW_COUNT_RECONCILIATION_FAILED" for finding in report.findings))

    def test_audit_fails_with_row_evidence_when_filter_source_value_is_invalid(self):
        dataset = replace(
            self.dataset,
            rows=(
                self.dataset.rows[0],
                replace(self.dataset.rows[1], values=("Sur", "no válido", "A-02")),
                *self.dataset.rows[2:],
            ),
        )
        request = replace(
            self.request,
            include_grand_total=False,
            filters=(FilterCondition("column_0002", FilterOperator.EQUALS, Decimal("250.50")),),
        )

        report = self.auditor.audit(dataset, self.mappings, request, self.analysis)

        finding = next(
            finding for finding in report.findings
            if finding.code == "FILTER_RECOMPUTATION_FAILED"
        )
        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertEqual(finding.affected_row_numbers, (3,))
        self.assertEqual(finding.column_id, "column_0002")

    def test_audit_reapplies_filter_instead_of_trusting_analysis_result(self):
        request = replace(
            self.request,
            include_grand_total=False,
            filters=(FilterCondition("column_0001", FilterOperator.EQUALS, "Norte"),),
        )
        unfiltered = replace(request, filters=())
        incorrect_analysis = AnalysisEngine().analyze(self.dataset, self.mappings, unfiltered)

        report = self.auditor.audit(
            self.dataset,
            self.mappings,
            request,
            incorrect_analysis,
        )

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "ROW_COUNT_RECONCILIATION_FAILED" for finding in report.findings))

    def test_missing_analysis_result_is_not_audited(self):
        report = self.auditor.audit(self.dataset, self.mappings, self.request, None)

        self.assertEqual(report.status, AuditStatus.NOT_AUDITED)
        self.assertFalse(report.verified)

    def test_invalid_numeric_source_value_fails_independent_recomputation(self):
        dataset = replace(
            self.dataset,
            rows=(
                self.dataset.rows[0],
                replace(self.dataset.rows[1], values=("Sur", "no disponible", "A-02")),
                *self.dataset.rows[2:],
            ),
        )

        report = self.auditor.audit(dataset, self.mappings, self.request, self.analysis)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "NUMERIC_RECOMPUTATION_FAILED" for finding in report.findings))

    def test_unconfirmed_mapping_fails_audit(self):
        mappings = (
            self.mappings[0],
            replace(self.mappings[1], confirmed_by_user=False),
            self.mappings[2],
        )

        report = self.auditor.audit(self.dataset, mappings, self.request, self.analysis)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "MAPPING_INVALID" for finding in report.findings))

    def test_malformed_row_lineage_fails_without_raising(self):
        first = self.analysis.records[0]
        tampered_record = replace(first, source_row_numbers=([2],))
        tampered = replace(
            self.analysis,
            records=(tampered_record, *self.analysis.records[1:]),
        )

        report = self.auditor.audit(self.dataset, self.mappings, self.request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "ROW_LINEAGE_STRUCTURE_INVALID" for finding in report.findings))

    def test_malformed_dimension_pairs_fail_without_raising(self):
        first = self.analysis.records[0]
        tampered_record = replace(first, dimensions=(("column_0001",),))
        tampered = replace(
            self.analysis,
            records=(tampered_record, *self.analysis.records[1:]),
        )

        report = self.auditor.audit(self.dataset, self.mappings, self.request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "GROUP_DIMENSION_MISMATCH" for finding in report.findings))

    def test_malformed_mapping_column_id_fails_without_raising(self):
        mappings = (
            ColumnMapping(["column_0001"], "region", "text", "dimension", True),
            self.mappings[1],
            self.mappings[2],
        )

        report = self.auditor.audit(self.dataset, mappings, self.request, self.analysis)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "MAPPING_INVALID" for finding in report.findings))

    def test_invalid_metric_contract_fails_audit(self):
        request = replace(
            self.request,
            metrics=(
                replace(self.request.metrics[0], name="Total Amount"),
                self.request.metrics[1],
            ),
        )

        report = self.auditor.audit(self.dataset, self.mappings, request, self.analysis)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "REQUEST_INVALID" for finding in report.findings))

    def test_non_boolean_confirmation_flag_is_rejected(self):
        mappings = (
            replace(self.mappings[0], confirmed_by_user=1),
            self.mappings[1],
            self.mappings[2],
        )

        report = self.auditor.audit(self.dataset, mappings, self.request, self.analysis)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "MAPPING_INVALID" for finding in report.findings))

    def test_unknown_calculation_policy_fails_audit(self):
        tampered = replace(self.analysis, calculation_policy_version="unknown-policy")

        report = self.auditor.audit(self.dataset, self.mappings, self.request, tampered)

        self.assertEqual(report.status, AuditStatus.FAILED)
        self.assertTrue(any(finding.code == "CALCULATION_POLICY_UNKNOWN" for finding in report.findings))


if __name__ == "__main__":
    unittest.main()
