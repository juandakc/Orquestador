import hashlib
import tempfile
import unittest
from pathlib import Path

from core.ingestion.preparation import (
    DatasetPreparationService,
    PreparationError,
    PreparationStatus,
)
from core.ingestion.semantic_mapping import ColumnMapping


class DatasetPreparationServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.source = Path(self.temp_dir.name) / "pagos.csv"
        self.source.write_text(
            "REPORTE DE PAGOS,,\n"
            "Fecha,Estado de pago,Importe\n"
            "2026-01-01,Pagadas,150000\n"
            "2026-01-02,Por Pagar,50000\n"
            "2026-01-03,Pagos parciales,100000\n",
            encoding="utf-8",
        )
        self.service = DatasetPreparationService()

    def test_inspection_returns_sheet_and_header_suggestions_without_building_dataset(self):
        result = self.service.prepare(self.source)

        self.assertEqual(result.status, PreparationStatus.SELECTION_REQUIRED)
        self.assertEqual(len(result.sheets), 1)
        self.assertEqual(result.sheets[0].name, "pagos")
        self.assertTrue(result.sheets[0].header_detection.requires_confirmation)
        self.assertIsNone(result.dataset)
        self.assertIsNone(result.profile)
        self.assertIsNone(result.quality_report)

    def test_html_xls_uses_the_uploaded_display_name_for_its_sheet(self):
        source = Path(self.temp_dir.name) / "managed-id.xls"
        source.write_text(
            "<html><body><table>"
            "<tr><td>Cuenta</td><td>Saldo</td></tr>"
            "<tr><td>Caja</td><td>100</td></tr>"
            "</table></body></html>",
            encoding="utf-8",
        )

        result = self.service.prepare(
            source,
            source_display_name="cartera.xls",
        )

        self.assertEqual(result.sheets[0].name, "cartera")

    def test_explicit_sheet_and_header_build_profile_and_quality_report(self):
        result = self.service.prepare(
            self.source,
            selected_sheet_name="pagos",
            header_row_number=2,
        )

        self.assertEqual(result.status, PreparationStatus.MAPPING_REQUIRED)
        self.assertEqual(result.dataset.header_row_number, 2)
        self.assertEqual(result.dataset.row_count, 3)
        self.assertEqual(result.profile.row_count, 3)
        self.assertEqual(result.quality_report.row_count, 3)
        self.assertEqual(result.dataset.rows[0].values, ("2026-01-01", "Pagadas", "150000"))
        self.assertIsNone(result.mapping_validation)
        self.assertFalse(result.ready_for_semantic_analysis)

    def test_row_container_is_detected_automatically_without_dropping_internal_blanks(self):
        source = Path(self.temp_dir.name) / "con_filas_vacias.csv"
        source.write_text(
            "Cliente,Importe\n"
            "Ana,100\n"
            "\n"
            "Luis,200\n"
            "\n"
            "\n",
            encoding="utf-8",
        )
        original_bytes = source.read_bytes()

        result = self.service.prepare(
            source,
            selected_sheet_name="con_filas_vacias",
            header_row_number=1,
        )

        self.assertEqual(result.dataset.row_count, 3)
        self.assertEqual(
            tuple(row.source_row_number for row in result.dataset.rows),
            (2, 3, 4),
        )
        self.assertEqual(result.dataset.blank_row_count, 1)
        self.assertTrue(
            any("rango de datos se detectó automáticamente" in warning
                for warning in result.dataset.warnings)
        )
        self.assertEqual(source.read_bytes(), original_bytes)

    def test_confirmed_mapping_marks_dataset_ready_for_semantic_analysis(self):
        mappings = (
            ColumnMapping("column_0001", "payment_date", "date", "dimension", True),
            ColumnMapping("column_0002", "payment_status", "payment_status", "dimension", True),
            ColumnMapping("column_0003", "amount", "currency", "measure", True, currency="COP"),
        )

        result = self.service.prepare(
            self.source,
            selected_sheet_name="pagos",
            header_row_number=2,
            column_mappings=mappings,
        )

        self.assertEqual(result.status, PreparationStatus.READY_FOR_SEMANTIC_ANALYSIS)
        self.assertTrue(result.mapping_validation.valid)
        self.assertEqual(result.column_mappings, mappings)
        self.assertTrue(result.ready_for_semantic_analysis)

    def test_unconfirmed_or_incomplete_mapping_does_not_mark_dataset_ready(self):
        mappings = (
            ColumnMapping("column_0001", "payment_date", "date", "dimension", False),
        )

        result = self.service.prepare(
            self.source,
            selected_sheet_name="pagos",
            header_row_number=2,
            column_mappings=mappings,
        )

        self.assertEqual(result.status, PreparationStatus.MAPPING_INVALID)
        self.assertFalse(result.mapping_validation.valid)
        self.assertFalse(result.ready_for_semantic_analysis)

    def test_sheet_selection_without_header_returns_candidates_but_no_dataset(self):
        result = self.service.prepare(self.source, selected_sheet_name="pagos")

        self.assertEqual(result.status, PreparationStatus.SELECTION_REQUIRED)
        self.assertEqual(result.selected_sheet_name, "pagos")
        self.assertIsNone(result.dataset)

    def test_mapping_cannot_be_supplied_before_sheet_and_header_are_selected(self):
        mappings = (
            ColumnMapping("column_0001", "payment_date", "date", "dimension", True),
        )

        with self.assertRaises(PreparationError):
            self.service.prepare(self.source, column_mappings=mappings)

    def test_invalid_mapping_objects_are_rejected_at_the_service_boundary(self):
        with self.assertRaises(PreparationError):
            self.service.prepare(
                self.source,
                selected_sheet_name="pagos",
                header_row_number=2,
                column_mappings=("not-a-column-mapping",),
            )

    def test_header_cannot_be_selected_without_a_sheet(self):
        with self.assertRaises(PreparationError):
            self.service.prepare(self.source, header_row_number=2)

    def test_unknown_sheet_is_rejected(self):
        with self.assertRaises(PreparationError):
            self.service.prepare(
                self.source,
                selected_sheet_name="inexistente",
                header_row_number=1,
            )

    def test_expected_hash_is_checked_before_preparation(self):
        with self.assertRaises(ValueError):
            self.service.prepare(
                self.source,
                expected_sha256="0" * 64,
            )

    def test_source_file_is_never_modified_by_preparation(self):
        original = self.source.read_bytes()

        self.service.prepare(self.source)
        self.service.prepare(
            self.source,
            selected_sheet_name="pagos",
            header_row_number=2,
        )

        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(
            hashlib.sha256(self.source.read_bytes()).hexdigest(),
            hashlib.sha256(original).hexdigest(),
        )


if __name__ == "__main__":
    unittest.main()
