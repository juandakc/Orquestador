import unittest

from core.ingestion.reader import RawSheet
from core.ingestion.headers import HeaderDetector


class HeaderDetectorTests(unittest.TestCase):
    def test_recommends_header_after_a_title_row_without_committing_it(self):
        sheet = RawSheet(
            name="Ventas",
            visibility="visible",
            rows=(
                ("INFORME DE VENTAS", None, None),
                ("Fecha", "Cliente", "Total"),
                ("2026-01-01", "Ana", 120000),
                ("2026-01-02", "Luis", 95000),
            ),
            row_numbers=(1, 2, 3, 4),
        )

        result = HeaderDetector().detect(sheet)

        self.assertEqual(result.recommended_row_number, 2)
        self.assertTrue(result.requires_confirmation)
        self.assertEqual(result.candidates[0].values, ("Fecha", "Cliente", "Total"))

    def test_all_text_rows_are_reported_as_ambiguous(self):
        sheet = RawSheet(
            name="Datos",
            visibility="visible",
            rows=(
                ("Norte", "Centro", "Sur"),
                ("Ana", "Luis", "Marta"),
                ("Pedro", "Sara", "Juan"),
            ),
            row_numbers=(1, 2, 3),
        )

        result = HeaderDetector().detect(sheet)

        self.assertTrue(result.ambiguous)
        self.assertTrue(result.requires_confirmation)
        self.assertIsNotNone(result.recommended_row_number)

    def test_single_column_data_does_not_produce_a_header_recommendation(self):
        sheet = RawSheet(
            name="Importes",
            visibility="visible",
            rows=(("100",), ("200",), ("300",)),
            row_numbers=(1, 2, 3),
        )

        result = HeaderDetector().detect(sheet)

        self.assertIsNone(result.recommended_row_number)
        self.assertEqual(result.confidence, "low")

    def test_candidate_uses_original_source_row_number_after_blank_rows(self):
        sheet = RawSheet(
            name="Cartera",
            visibility="visible",
            rows=(
                (),
                ("Cuenta", "Saldo"),
                ("Caja", 500),
            ),
            row_numbers=(1, 3, 4),
        )

        result = HeaderDetector().detect(sheet)

        self.assertEqual(result.recommended_row_number, 3)

    def test_duplicate_header_values_reduce_confidence(self):
        sheet = RawSheet(
            name="Duplicados",
            visibility="visible",
            rows=(
                ("Cliente", "Saldo", "Saldo"),
                ("Ana", 100, 50),
                ("Luis", 200, 75),
            ),
            row_numbers=(1, 2, 3),
        )

        result = HeaderDetector().detect(sheet)

        self.assertEqual(result.candidates[0].duplicate_values, ("Saldo",))
        self.assertNotEqual(result.confidence, "high")


if __name__ == "__main__":
    unittest.main()
