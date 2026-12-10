import unittest
from decimal import Decimal

from core.ingestion.dataset import Dataset, DatasetColumn, DatasetRow
from core.ingestion.profiling import DatasetProfiler


class DatasetProfilerTests(unittest.TestCase):
    def setUp(self):
        self.profiler = DatasetProfiler()

    @staticmethod
    def make_dataset(columns, rows, warnings=()):
        return Dataset(
            source_name="datos.xlsx",
            source_format="xlsx",
            source_sha256="a" * 64,
            sheet_name="Datos",
            header_row_number=1,
            columns=tuple(columns),
            rows=tuple(rows),
            warnings=tuple(warnings),
        )

    def test_numeric_profile_uses_decimal_bounds_and_counts_missing_values(self):
        dataset = self.make_dataset(
            [DatasetColumn("column_0001", 1, "Importe", "Importe", True, False)],
            [
                DatasetRow(2, (100,), 1, False),
                DatasetRow(3, (200.5,), 1, False),
                DatasetRow(4, (None,), 1, False),
                DatasetRow(5, (300,), 1, False),
            ],
        )

        profile = self.profiler.profile(dataset)
        column = profile.columns[0]

        self.assertEqual(column.dominant_type, "numeric")
        self.assertEqual(column.null_count, 1)
        self.assertEqual(column.non_empty_count, 3)
        self.assertEqual(column.numeric_min, Decimal("100"))
        self.assertEqual(column.numeric_max, Decimal("300"))
        self.assertEqual(profile.row_count, 4)

    def test_mixed_values_are_reported_instead_of_silently_coerced(self):
        dataset = self.make_dataset(
            [DatasetColumn("column_0001", 1, "Saldo", "Saldo", True, False)],
            [
                DatasetRow(2, (100,), 1, False),
                DatasetRow(3, ("pendiente",), 1, False),
                DatasetRow(4, (200,), 1, False),
            ],
        )

        column = self.profiler.profile(dataset).columns[0]

        self.assertEqual(column.dominant_type, "mixed")
        self.assertEqual(dict(column.observed_types), {"numeric": 2, "text": 1})
        self.assertTrue(any("mixt" in warning.lower() for warning in column.warnings))
        self.assertEqual(column.numeric_min, Decimal("100"))
        self.assertEqual(column.numeric_max, Decimal("200"))

    def test_boolean_values_are_not_classified_as_numeric(self):
        dataset = self.make_dataset(
            [DatasetColumn("column_0001", 1, "Activo", "Activo", True, False)],
            [
                DatasetRow(2, (True,), 1, False),
                DatasetRow(3, (False,), 1, False),
            ],
        )

        column = self.profiler.profile(dataset).columns[0]

        self.assertEqual(column.dominant_type, "boolean")
        self.assertIsNone(column.numeric_min)
        self.assertIsNone(column.numeric_max)

    def test_formulas_are_counted_separately_and_not_evaluated(self):
        dataset = self.make_dataset(
            [DatasetColumn("column_0001", 1, "Total", "Total", True, False)],
            [
                DatasetRow(2, ("=SUM(A1:A3)",), 1, False),
                DatasetRow(3, ("=A1+A2",), 1, False),
            ],
        )

        column = self.profiler.profile(dataset).columns[0]

        self.assertEqual(column.dominant_type, "formula")
        self.assertEqual(column.formula_count, 2)
        self.assertTrue(any("fórmula" in warning.lower() for warning in column.warnings))

    def test_missing_cells_in_ragged_rows_count_as_nulls(self):
        dataset = self.make_dataset(
            [
                DatasetColumn("column_0001", 1, "Cuenta", "Cuenta", True, False),
                DatasetColumn("column_0002", 2, "Saldo", "Saldo", True, False),
            ],
            [
                DatasetRow(2, ("Caja", 100), 2, False),
                DatasetRow(3, ("Banco",), 1, False),
                DatasetRow(4, (), 0, True),
            ],
        )

        profile = self.profiler.profile(dataset)

        self.assertEqual(profile.columns[1].null_count, 2)
        self.assertEqual(profile.blank_row_count, 1)
        self.assertEqual(profile.columns[0].null_count, 1)

    def test_empty_columns_are_reported_without_inventing_a_type(self):
        dataset = self.make_dataset(
            [DatasetColumn("column_0001", 1, None, "Columna 1", False, False)],
            [DatasetRow(2, (None,), 1, True)],
        )

        column = self.profiler.profile(dataset).columns[0]

        self.assertEqual(column.dominant_type, "empty")
        self.assertEqual(column.unique_count, 0)
        self.assertEqual(column.non_empty_count, 0)


if __name__ == "__main__":
    unittest.main()
