import unittest
from decimal import Decimal

from core.analytics.engine import (
    AnalysisEngine,
    AnalysisRequest,
    AnalysisRequestError,
    MappingValidationError,
    MetricDefinition,
    MetricOperation,
    NumericValueError,
    FilterEvaluationError,
)
from core.analytics.models import FilterCondition, FilterOperator
from core.ingestion.dataset import Dataset, DatasetColumn, DatasetRow
from core.ingestion.semantic_mapping import ColumnMapping


class AnalyticsEngineTests(unittest.TestCase):
    def setUp(self):
        self.dataset = Dataset(
            source_name="pagos.csv",
            source_format="csv",
            source_sha256="a" * 64,
            sheet_name="pagos",
            header_row_number=1,
            columns=(
                DatasetColumn("column_0001", 1, "Región", "Región", True, False),
                DatasetColumn("column_0002", 2, "Importe", "Importe", True, False),
                DatasetColumn("column_0003", 3, "Cliente", "Cliente", True, False),
                DatasetColumn("column_0004", 4, "Nota", "Nota", True, False),
            ),
            rows=(
                DatasetRow(2, ("Norte", 1000.25, "A-01", None), 4, False),
                DatasetRow(3, ("Sur", "250.50", "A-02", None), 4, False),
                DatasetRow(4, ("Norte", None, "A-03", None), 4, False),
                DatasetRow(5, ("Sur", "0", None, None), 4, False),
            ),
            warnings=(),
        )
        self.mappings = (
            ColumnMapping("column_0001", "region", "text", "dimension", True),
            ColumnMapping("column_0002", "amount", "currency", "measure", True, currency="COP"),
            ColumnMapping("column_0003", "customer_id", "identifier", "identifier", True),
            ColumnMapping("column_0004", None, "unknown", "ignore", True),
        )
        self.engine = AnalysisEngine()

    def test_grouped_sums_averages_and_counts_use_decimal_and_keep_row_lineage(self):
        request = AnalysisRequest(
            group_by=("column_0001",),
            metrics=(
                MetricDefinition("total_amount", "Total importe", MetricOperation.SUM, "column_0002"),
                MetricDefinition("average_amount", "Promedio importe", MetricOperation.AVERAGE, "column_0002"),
                MetricDefinition("invoice_count", "Cantidad de registros", MetricOperation.COUNT),
                MetricDefinition("customer_count", "Clientes identificados", MetricOperation.COUNT, "column_0003"),
            ),
        )

        result = self.engine.analyze(self.dataset, self.mappings, request)

        self.assertEqual(result.included_row_count, 4)
        self.assertEqual(len(result.records), 2)
        north, south = result.records
        self.assertEqual(dict(north.dimensions), {"column_0001": "Norte"})
        self.assertEqual(north.source_row_numbers, (2, 4))
        self.assertEqual(north.metric("total_amount").value, Decimal("1000.25"))
        self.assertEqual(north.metric("average_amount").value, Decimal("1000.25"))
        self.assertEqual(north.metric("invoice_count").value, 2)
        self.assertEqual(north.metric("customer_count").value, 2)
        self.assertEqual(north.metric("total_amount").null_count, 1)
        self.assertEqual(dict(south.dimensions), {"column_0001": "Sur"})
        self.assertEqual(south.source_row_numbers, (3, 5))
        self.assertEqual(south.metric("total_amount").value, Decimal("250.50"))
        self.assertEqual(south.metric("average_amount").value, Decimal("125.25"))
        self.assertEqual(south.metric("invoice_count").value, 2)
        self.assertEqual(south.metric("customer_count").value, 1)
        self.assertEqual(south.metric("customer_count").null_count, 1)

    def test_grand_total_is_recomputed_from_source_rows(self):
        request = AnalysisRequest(
            group_by=("column_0001",),
            metrics=(
                MetricDefinition("total_amount", "Total importe", MetricOperation.SUM, "column_0002"),
                MetricDefinition("invoice_count", "Cantidad", MetricOperation.COUNT),
            ),
            include_grand_total=True,
        )

        result = self.engine.analyze(self.dataset, self.mappings, request)

        total = result.records[-1]
        self.assertTrue(total.is_grand_total)
        self.assertEqual(total.source_row_numbers, (2, 3, 4, 5))
        self.assertEqual(total.metric("total_amount").value, Decimal("1250.75"))
        self.assertEqual(total.metric("invoice_count").value, 4)

    def test_minimum_and_maximum_are_calculated_with_decimal_values(self):
        request = AnalysisRequest(
            group_by=(),
            metrics=(
                MetricDefinition("minimum_amount", "Mínimo", MetricOperation.MIN, "column_0002"),
                MetricDefinition("maximum_amount", "Máximo", MetricOperation.MAX, "column_0002"),
            ),
        )

        result = self.engine.analyze(self.dataset, self.mappings, request)
        record = result.records[0]

        self.assertEqual(record.metric("minimum_amount").value, Decimal("0"))
        self.assertEqual(record.metric("maximum_amount").value, Decimal("1000.25"))

    def test_numeric_text_is_parsed_strictly_and_invalid_values_are_not_dropped(self):
        dataset = self.dataset.__class__(
            **{
                **self.dataset.__dict__,
                "rows": (
                    self.dataset.rows[0],
                    DatasetRow(3, ("Sur", "pendiente", "A-02", None), 4, False),
                ),
            }
        )
        request = AnalysisRequest(
            group_by=("column_0001",),
            metrics=(MetricDefinition("total_amount", "Total", MetricOperation.SUM, "column_0002"),),
        )

        with self.assertRaises(NumericValueError) as context:
            self.engine.analyze(dataset, self.mappings, request)

        self.assertEqual(context.exception.column_id, "column_0002")
        self.assertEqual(context.exception.row_numbers, (3,))

    def test_ambiguous_thousands_and_decimal_separator_is_rejected(self):
        dataset = self.dataset.__class__(
            **{
                **self.dataset.__dict__,
                "rows": (DatasetRow(2, ("Norte", "1.234", "A-01", None), 4, False),),
            }
        )
        request = AnalysisRequest(
            group_by=(),
            metrics=(MetricDefinition("total_amount", "Total", MetricOperation.SUM, "column_0002"),),
        )

        with self.assertRaises(NumericValueError):
            self.engine.analyze(dataset, self.mappings, request)

    def test_all_null_numeric_group_returns_none_and_preserves_null_count(self):
        dataset = self.dataset.__class__(
            **{
                **self.dataset.__dict__,
                "rows": (DatasetRow(2, ("Norte", None, "A-01", None), 4, False),),
            }
        )
        request = AnalysisRequest(
            group_by=("column_0001",),
            metrics=(MetricDefinition("total_amount", "Total", MetricOperation.SUM, "column_0002"),),
        )

        result = self.engine.analyze(dataset, self.mappings, request)

        metric = result.records[0].metric("total_amount")
        self.assertIsNone(metric.value)
        self.assertEqual(metric.non_null_count, 0)
        self.assertEqual(metric.null_count, 1)
        self.assertTrue(result.warnings)

    def test_count_without_column_counts_rows_and_count_with_column_counts_non_empty_values(self):
        request = AnalysisRequest(
            group_by=(),
            metrics=(
                MetricDefinition("rows", "Filas", MetricOperation.COUNT),
                MetricDefinition("customers", "Clientes", MetricOperation.COUNT, "column_0003"),
            ),
        )

        result = self.engine.analyze(self.dataset, self.mappings, request)
        record = result.records[0]

        self.assertEqual(record.metric("rows").value, 4)
        self.assertEqual(record.metric("customers").value, 3)
        self.assertEqual(record.metric("customers").null_count, 1)
        self.assertEqual(record.source_row_numbers, (2, 3, 4, 5))

    def test_mapping_must_be_complete_and_user_confirmed(self):
        mappings = (
            ColumnMapping("column_0001", "region", "text", "dimension", True),
            ColumnMapping("column_0002", "amount", "currency", "measure", False, currency="COP"),
            ColumnMapping("column_0003", "customer_id", "identifier", "identifier", True),
            ColumnMapping("column_0004", None, "unknown", "ignore", True),
        )
        request = AnalysisRequest(
            group_by=(),
            metrics=(MetricDefinition("rows", "Filas", MetricOperation.COUNT),),
        )

        with self.assertRaises(MappingValidationError):
            self.engine.analyze(self.dataset, mappings, request)

    def test_grouping_requires_a_dimension_or_identifier(self):
        request = AnalysisRequest(
            group_by=("column_0002",),
            metrics=(MetricDefinition("rows", "Filas", MetricOperation.COUNT),),
        )

        with self.assertRaises(AnalysisRequestError):
            self.engine.analyze(self.dataset, self.mappings, request)

    def test_numeric_aggregation_requires_a_confirmed_measure(self):
        request = AnalysisRequest(
            group_by=(),
            metrics=(MetricDefinition("sum_region", "Suma", MetricOperation.SUM, "column_0001"),),
        )

        with self.assertRaises(AnalysisRequestError):
            self.engine.analyze(self.dataset, self.mappings, request)

    def test_duplicate_metric_names_and_invalid_requests_are_rejected(self):
        request = AnalysisRequest(
            group_by=(),
            metrics=(
                MetricDefinition("total", "Total 1", MetricOperation.SUM, "column_0002"),
                MetricDefinition("total", "Total 2", MetricOperation.SUM, "column_0002"),
            ),
        )

        with self.assertRaises(AnalysisRequestError):
            self.engine.analyze(self.dataset, self.mappings, request)

    def test_group_order_and_results_are_deterministic(self):
        request = AnalysisRequest(
            group_by=("column_0001",),
            metrics=(MetricDefinition("total_amount", "Total", MetricOperation.SUM, "column_0002"),),
        )

        first = self.engine.analyze(self.dataset, self.mappings, request)
        second = self.engine.analyze(self.dataset, self.mappings, request)

        self.assertEqual(first, second)
        self.assertEqual([dict(record.dimensions)["column_0001"] for record in first.records], ["Norte", "Sur"])

    def test_blank_rows_are_retained_and_reported_in_results(self):
        dataset = self.dataset.__class__(
            **{
                **self.dataset.__dict__,
                "rows": self.dataset.rows + (DatasetRow(6, (None, None, None, None), 4, True),),
                "warnings": ("El dataset conserva una fila vacía.",),
            }
        )
        request = AnalysisRequest(
            group_by=(),
            metrics=(MetricDefinition("rows", "Filas", MetricOperation.COUNT),),
        )

        result = self.engine.analyze(dataset, self.mappings, request)

        self.assertEqual(result.total_row_count, 5)
        self.assertEqual(result.included_row_count, 5)
        self.assertEqual(result.records[0].metric("rows").value, 5)
        self.assertTrue(any("fila(s) vacía(s)" in warning for warning in result.warnings))
        self.assertIn("El dataset conserva una fila vacía.", result.warnings)

    def test_text_filter_selects_rows_and_tracks_excluded_rows(self):
        request = AnalysisRequest(
            group_by=("column_0001",),
            metrics=(MetricDefinition("total_amount", "Total", MetricOperation.SUM, "column_0002"),),
            filters=(FilterCondition("column_0001", FilterOperator.EQUALS, "NORTE"),),
        )

        result = self.engine.analyze(self.dataset, self.mappings, request)

        self.assertEqual(result.total_row_count, 4)
        self.assertEqual(result.included_row_count, 2)
        self.assertEqual(result.excluded_row_count, 2)
        self.assertEqual(len(result.records), 1)
        self.assertEqual(result.records[0].source_row_numbers, (2, 4))
        self.assertEqual(result.records[0].metric("total_amount").value, Decimal("1000.25"))

    def test_multiple_filters_use_and_semantics(self):
        request = AnalysisRequest(
            group_by=(),
            metrics=(MetricDefinition("total_amount", "Total", MetricOperation.SUM, "column_0002"),),
            filters=(
                FilterCondition("column_0001", FilterOperator.EQUALS, "Norte"),
                FilterCondition("column_0003", FilterOperator.CONTAINS, "a-03"),
            ),
        )

        result = self.engine.analyze(self.dataset, self.mappings, request)

        self.assertEqual(result.included_row_count, 1)
        self.assertEqual(result.excluded_row_count, 3)
        self.assertEqual(result.records[0].source_row_numbers, (4,))
        self.assertIsNone(result.records[0].metric("total_amount").value)

    def test_numeric_filter_uses_strict_decimal_comparison(self):
        request = AnalysisRequest(
            group_by=(),
            metrics=(MetricDefinition("total_amount", "Total", MetricOperation.SUM, "column_0002"),),
            filters=(FilterCondition("column_0002", FilterOperator.EQUALS, Decimal("250.50")),),
        )

        result = self.engine.analyze(self.dataset, self.mappings, request)

        self.assertEqual(result.included_row_count, 1)
        self.assertEqual(result.excluded_row_count, 3)
        self.assertEqual(result.records[0].source_row_numbers, (3,))
        self.assertEqual(result.records[0].metric("total_amount").value, Decimal("250.50"))

    def test_is_empty_filter_selects_missing_values_without_treating_them_as_zero(self):
        request = AnalysisRequest(
            group_by=(),
            metrics=(MetricDefinition("total_amount", "Total", MetricOperation.SUM, "column_0002"),),
            filters=(FilterCondition("column_0002", FilterOperator.IS_EMPTY),),
        )

        result = self.engine.analyze(self.dataset, self.mappings, request)

        self.assertEqual(result.included_row_count, 1)
        self.assertEqual(result.records[0].source_row_numbers, (4,))
        self.assertIsNone(result.records[0].metric("total_amount").value)

    def test_invalid_numeric_filter_values_are_not_silently_dropped(self):
        dataset = self.dataset.__class__(
            **{
                **self.dataset.__dict__,
                "rows": (
                    self.dataset.rows[0],
                    DatasetRow(3, ("Sur", "no válido", "A-02", None), 4, False),
                    *self.dataset.rows[2:],
                ),
            }
        )
        request = AnalysisRequest(
            group_by=(),
            metrics=(MetricDefinition("rows", "Filas", MetricOperation.COUNT),),
            filters=(FilterCondition("column_0002", FilterOperator.EQUALS, Decimal("250.50")),),
        )

        with self.assertRaises(FilterEvaluationError) as context:
            self.engine.analyze(dataset, self.mappings, request)

        self.assertEqual(context.exception.row_numbers, (3,))

    def test_invalid_numeric_measure_in_filtered_out_rows_does_not_poison_result(self):
        dataset = self.dataset.__class__(
            **{
                **self.dataset.__dict__,
                "rows": (
                    self.dataset.rows[0],
                    DatasetRow(3, ("Sur", "no válido", "A-02", None), 4, False),
                    *self.dataset.rows[2:],
                ),
            }
        )
        request = AnalysisRequest(
            group_by=(),
            metrics=(MetricDefinition("total_amount", "Total", MetricOperation.SUM, "column_0002"),),
            filters=(FilterCondition("column_0001", FilterOperator.EQUALS, "Norte"),),
        )

        result = self.engine.analyze(dataset, self.mappings, request)

        self.assertEqual(result.included_row_count, 2)
        self.assertEqual(result.records[0].metric("total_amount").value, Decimal("1000.25"))

    def test_contains_is_rejected_for_numeric_columns(self):
        request = AnalysisRequest(
            group_by=(),
            metrics=(MetricDefinition("rows", "Filas", MetricOperation.COUNT),),
            filters=(FilterCondition("column_0002", FilterOperator.CONTAINS, "25"),),
        )

        with self.assertRaises(AnalysisRequestError):
            self.engine.analyze(self.dataset, self.mappings, request)

    def test_source_dataset_is_not_mutated(self):
        original = self.dataset

        self.engine.analyze(
            self.dataset,
            self.mappings,
            AnalysisRequest(
                group_by=(),
                metrics=(MetricDefinition("total_amount", "Total", MetricOperation.SUM, "column_0002"),),
            ),
        )

        self.assertEqual(self.dataset, original)


if __name__ == "__main__":
    unittest.main()
