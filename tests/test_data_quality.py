import unittest

from core.ingestion.dataset import Dataset, DatasetColumn, DatasetRow
from core.ingestion.profiling import DatasetProfiler
from core.ingestion.quality import DataQualityAnalyzer


class DataQualityAnalyzerTests(unittest.TestCase):
    def setUp(self):
        self.analyzer = DataQualityAnalyzer()
        self.profiler = DatasetProfiler()

    @staticmethod
    def make_dataset(rows, columns=None, warnings=()):
        return Dataset(
            source_name="control.xlsx",
            source_format="xlsx",
            source_sha256="a" * 64,
            sheet_name="Datos",
            header_row_number=1,
            columns=tuple(columns or [
                DatasetColumn("column_0001", 1, "Factura", "Factura", True, False),
                DatasetColumn("column_0002", 2, "Estado", "Estado", True, False),
            ]),
            rows=tuple(rows),
            warnings=tuple(warnings),
        )

    def analyze(self, dataset):
        return self.analyzer.analyze(dataset, self.profiler.profile(dataset))

    def test_reports_duplicate_rows_with_source_lineage_without_removing_them(self):
        rows = (
            DatasetRow(2, ("F-001", "Pagadas"), 2, False),
            DatasetRow(3, ("F-002", "Por Pagar"), 2, False),
            DatasetRow(4, ("F-001", "Pagadas"), 2, False),
        )
        dataset = self.make_dataset(rows)

        report = self.analyze(dataset)

        duplicates = [f for f in report.findings if f.code == "duplicate_rows"]
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0].row_numbers, (2, 4))
        self.assertEqual(report.row_count, 3)

    def test_reports_missing_values_and_blank_rows_as_separate_findings(self):
        dataset = self.make_dataset((
            DatasetRow(2, ("F-001", None), 2, False),
            DatasetRow(3, (), 0, True),
        ))

        report = self.analyze(dataset)

        self.assertTrue(any(f.code == "missing_values" for f in report.findings))
        self.assertTrue(any(f.code == "blank_rows" for f in report.findings))

    def test_reports_ragged_rows_using_preserved_original_width(self):
        dataset = self.make_dataset((
            DatasetRow(2, ("F-001", "Pagadas"), 2, False),
            DatasetRow(3, ("F-002",), 1, False),
            DatasetRow(4, ("F-003", "Por Pagar", "nota"), 3, False),
        ))

        report = self.analyze(dataset)

        ragged = [f for f in report.findings if f.code == "irregular_rows"]
        self.assertEqual(len(ragged), 1)
        self.assertEqual(ragged[0].row_numbers, (3, 4))

    def test_surfaces_profile_warnings_for_mixed_types_and_formulas(self):
        dataset = self.make_dataset((
            DatasetRow(2, ("F-001", 100), 2, False),
            DatasetRow(3, ("F-002", "cien"), 2, False),
            DatasetRow(4, ("F-003", "=SUM(B2:B3)"), 2, False),
        ))

        report = self.analyze(dataset)

        codes = {finding.code for finding in report.findings}
        self.assertIn("mixed_types", codes)
        self.assertIn("formulas_not_evaluated", codes)

    def test_empty_dataset_is_reported_without_inventing_quality_score(self):
        dataset = self.make_dataset(())

        report = self.analyze(dataset)

        self.assertEqual(report.row_count, 0)
        self.assertIsNone(report.quality_score)
        self.assertTrue(any(f.code == "empty_dataset" for f in report.findings))

    def test_quality_report_is_deterministic(self):
        dataset = self.make_dataset((
            DatasetRow(2, ("F-001", "Pagadas"), 2, False),
            DatasetRow(3, ("F-001", "Pagadas"), 2, False),
        ))

        report = self.analyze(dataset)
        self.assertEqual(report, self.analyze(dataset))
        self.assertEqual(report.source_sha256, dataset.source_sha256)


if __name__ == "__main__":
    unittest.main()
