import unittest

from core.ingestion.dataset import DatasetBuildError, DatasetBuilder
from core.ingestion.reader import RawSheet, RawWorkbook


class DatasetBuilderTests(unittest.TestCase):
    def setUp(self):
        self.workbook = RawWorkbook(
            source_name="ventas.xlsx",
            source_format="xlsx",
            sha256="a" * 64,
            sheets=(
                RawSheet(
                    name="Ventas",
                    visibility="visible",
                    rows=(
                        ("INFORME", None, None),
                        ("Fecha", "Cliente", "Total"),
                        ("2026-01-01", "Ana", 120000),
                        (),
                        ("2026-01-02", "Luis"),
                        ("2026-01-03", "Marta", 95000, "Observación"),
                    ),
                    row_numbers=(1, 2, 3, 4, 5, 6),
                ),
                RawSheet(
                    name="Auxiliar",
                    visibility="hidden",
                    rows=(("Cuenta", "Saldo"), ("Caja", 100)),
                    row_numbers=(1, 2),
                ),
            ),
        )
        self.builder = DatasetBuilder()

    def test_build_requires_explicit_sheet_and_header_row(self):
        dataset = self.builder.build(self.workbook, "Ventas", 2)

        self.assertEqual(dataset.sheet_name, "Ventas")
        self.assertEqual(dataset.header_row_number, 2)
        self.assertEqual(dataset.source_sha256, "a" * 64)
        self.assertEqual([column.display_label for column in dataset.columns], [
            "Fecha", "Cliente", "Total", "Columna 4 (sin encabezado)"
        ])
        self.assertEqual([row.source_row_number for row in dataset.rows], [3, 4, 5, 6])
        self.assertEqual(dataset.rows[0].values, ("2026-01-01", "Ana", 120000))
        self.assertTrue(dataset.rows[1].is_blank)
        self.assertEqual(dataset.rows[3].values, ("2026-01-03", "Marta", 95000, "Observación"))
        self.assertTrue(any("encabezado" in warning.lower() for warning in dataset.warnings))

    def test_missing_sheet_and_header_rows_are_rejected(self):
        with self.assertRaises(DatasetBuildError):
            self.builder.build(self.workbook, "No existe", 2)
        with self.assertRaises(DatasetBuildError):
            self.builder.build(self.workbook, "Ventas", 99)

    def test_duplicate_and_blank_headers_are_preserved_and_reported(self):
        workbook = RawWorkbook(
            source_name="duplicados.csv",
            source_format="csv",
            sha256="b" * 64,
            sheets=(
                RawSheet(
                    name="duplicados",
                    visibility="visible",
                    rows=(("Saldo", "Saldo", None), ("Caja", 100, "Nota")),
                    row_numbers=(1, 2),
                ),
            ),
        )

        dataset = self.builder.build(workbook, "duplicados", 1)

        self.assertEqual(dataset.columns[0].source_label, "Saldo")
        self.assertEqual(dataset.columns[1].source_label, "Saldo")
        self.assertTrue(dataset.columns[1].duplicate_label)
        self.assertFalse(dataset.columns[2].has_header)
        self.assertTrue(any("duplicad" in warning.lower() for warning in dataset.warnings))
        self.assertEqual(dataset.rows[0].values, ("Caja", 100, "Nota"))

    def test_values_are_not_coerced_or_padded(self):
        dataset = self.builder.build(self.workbook, "Ventas", 2)

        self.assertEqual(dataset.rows[0].values[2], 120000)
        self.assertIsInstance(dataset.rows[0].values[2], int)
        self.assertEqual(dataset.rows[2].values, ("2026-01-02", "Luis"))

    def test_misaligned_source_row_metadata_is_rejected_without_dropping_rows(self):
        workbook = RawWorkbook(
            source_name="desalineado.csv",
            source_format="csv",
            sha256="d" * 64,
            sheets=(
                RawSheet(
                    "datos",
                    "visible",
                    (("Cuenta", "Saldo"), ("Caja", 100)),
                    (1,),
                ),
            ),
        )

        with self.assertRaises(DatasetBuildError):
            self.builder.build(workbook, "datos", 1)

    def test_header_row_must_contain_at_least_one_non_empty_cell(self):
        workbook = RawWorkbook(
            source_name="vacio.csv",
            source_format="csv",
            sha256="c" * 64,
            sheets=(RawSheet("vacio", "visible", ((), ("dato",)), (1, 2)),),
        )

        with self.assertRaises(DatasetBuildError):
            self.builder.build(workbook, "vacio", 1)


if __name__ == "__main__":
    unittest.main()
