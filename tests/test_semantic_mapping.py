import unittest

from core.ingestion.dataset import Dataset, DatasetColumn, DatasetRow
from core.ingestion.profiling import DatasetProfiler
from core.ingestion.semantic_mapping import (
    ColumnMapping,
    MappingValidator,
    PaymentStatus,
    PaymentStatusCatalog,
    SemanticMappingSuggester,
)


def make_dataset():
    return Dataset(
        source_name="pagos.xlsx",
        source_format="xlsx",
        source_sha256="a" * 64,
        sheet_name="Pagos",
        header_row_number=1,
        columns=(
            DatasetColumn("column_0001", 1, "Estado de pago", "Estado de pago", True, False),
            DatasetColumn("column_0002", 2, "Valor", "Valor", True, False),
        ),
        rows=(
            DatasetRow(2, ("Pagadas", 150000), 2, False),
            DatasetRow(3, ("Por Pagar", 50000), 2, False),
            DatasetRow(4, ("Pagos parciales", 100000), 2, False),
        ),
        warnings=(),
    )


class PaymentStatusCatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = PaymentStatusCatalog()

    def test_recognizes_the_three_confirmed_business_states(self):
        self.assertEqual(self.catalog.classify("Pagadas"), PaymentStatus.PAID)
        self.assertEqual(self.catalog.classify("Por Pagar"), PaymentStatus.UNPAID)
        self.assertEqual(self.catalog.classify("Pagos parciales"), PaymentStatus.PARTIAL)

    def test_todo_is_a_filter_not_a_payment_state(self):
        self.assertTrue(self.catalog.is_filter("Todo"))
        self.assertIsNone(self.catalog.classify("Todo"))

    def test_normalizes_case_and_surrounding_whitespace_only(self):
        self.assertEqual(self.catalog.classify("  PAGADAS "), PaymentStatus.PAID)
        self.assertIsNone(self.catalog.classify("Pendiente"))

    def test_unknown_values_are_not_guessed(self):
        self.assertIsNone(self.catalog.classify("Saldo pendiente"))


class MappingValidatorTests(unittest.TestCase):
    def setUp(self):
        self.validator = MappingValidator()
        self.dataset = make_dataset()

    def test_accepts_explicit_confirmed_mapping_for_every_column(self):
        mappings = (
            ColumnMapping("column_0001", "payment_status", "payment_status", "dimension", True),
            ColumnMapping("column_0002", "amount", "currency", "measure", True, currency="COP"),
        )

        result = self.validator.validate(self.dataset, mappings)

        self.assertTrue(result.valid)
        self.assertEqual(result.errors, ())

    def test_rejects_unmapped_columns(self):
        mappings = (
            ColumnMapping("column_0001", "payment_status", "payment_status", "dimension", True),
        )

        result = self.validator.validate(self.dataset, mappings)

        self.assertFalse(result.valid)
        self.assertTrue(any("column_0002" in error for error in result.errors))

    def test_rejects_duplicate_or_unknown_column_ids(self):
        mappings = (
            ColumnMapping("column_0001", "payment_status", "payment_status", "dimension", True),
            ColumnMapping("column_0001", "other", "text", "dimension", True),
            ColumnMapping("missing", "amount", "currency", "measure", True, currency="COP"),
        )

        result = self.validator.validate(self.dataset, mappings)

        self.assertFalse(result.valid)
        self.assertTrue(any("duplic" in error.lower() for error in result.errors))
        self.assertTrue(any("no pertenece" in error.lower() for error in result.errors))

    def test_requires_user_confirmation_before_mapping_is_accepted(self):
        mappings = (
            ColumnMapping("column_0001", "payment_status", "payment_status", "dimension", False),
            ColumnMapping("column_0002", "amount", "currency", "measure", True, currency="COP"),
        )

        result = self.validator.validate(self.dataset, mappings)

        self.assertFalse(result.valid)
        self.assertTrue(any("confirm" in error.lower() for error in result.errors))

    def test_ignored_columns_must_be_explicit_and_cannot_define_semantics(self):
        mappings = (
            ColumnMapping("column_0001", "payment_status", "payment_status", "dimension", True),
            ColumnMapping("column_0002", None, "unknown", "ignore", True),
        )

        result = self.validator.validate(self.dataset, mappings)

        self.assertTrue(result.valid)


class SemanticMappingSuggesterTests(unittest.TestCase):
    def test_iva_without_tax_context_is_only_a_low_confidence_proposal(self):
        dataset = Dataset(
            source_name="iva.xlsx",
            source_format="xlsx",
            source_sha256="b" * 64,
            sheet_name="Datos",
            header_row_number=1,
            columns=(
                DatasetColumn("column_0001", 1, "IVA", "IVA", True, False),
                DatasetColumn("column_0002", 2, "Referencia", "Referencia", True, False),
            ),
            rows=(
                DatasetRow(2, ("19.000", "A-1"), 2, False),
                DatasetRow(3, ("20.000", "A-2"), 2, False),
            ),
            warnings=(),
        )

        suggestions = SemanticMappingSuggester.suggest(
            dataset,
            DatasetProfiler().profile(dataset),
        )
        iva = suggestions[0]

        self.assertTrue(iva.requires_confirmation)
        self.assertEqual(iva.mapping.semantic_name, "iva")
        self.assertEqual(iva.mapping.semantic_type, "number")
        self.assertEqual(iva.confidence, "baja")
        self.assertIn("confirmar si es impuesto", iva.interpretation)
        self.assertIn("abreviada IVA", iva.reason)
        self.assertIsNone(iva.mapping.currency)


if __name__ == "__main__":
    unittest.main()
