import hashlib
import tempfile
import unittest
from pathlib import Path

import openpyxl

from core.ingestion.reader import (
    IngestionError,
    IngestionIntegrityError,
    WorkbookReader,
)


class WorkbookReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.reader = WorkbookReader()

    def test_csv_preserves_delimiter_encoding_blank_rows_and_physical_row_numbers(self):
        source = self.root / "ventas.csv"
        raw = (
            "Fecha;Cliente;Total\n"
            "2026-01-01;Peña;125000\n"
            "\n"
            '2026-01-02;\"Cliente; especial\";95000\n'
        ).encode("utf-8")
        source.write_bytes(raw)

        workbook = self.reader.read(source)

        self.assertEqual(workbook.source_format, "csv")
        self.assertEqual(workbook.sha256, hashlib.sha256(raw).hexdigest())
        self.assertEqual(len(workbook.sheets), 1)
        sheet = workbook.sheets[0]
        self.assertEqual(sheet.name, "ventas")
        self.assertEqual(sheet.row_numbers, (1, 2, 3, 4))
        self.assertEqual(sheet.rows[1], ("2026-01-01", "Peña", "125000"))
        self.assertEqual(sheet.rows[2], ())
        self.assertEqual(sheet.rows[3], ("2026-01-02", "Cliente; especial", "95000"))

    def test_tab_delimited_cp1252_files_are_supported_with_a_warning(self):
        source = self.root / "clientes.txt"
        source.write_bytes(
            ("Cliente" + chr(9) + "Monto" + chr(10) + "José" + chr(9) + "120").encode("cp1252")
        )

        workbook = self.reader.read(source)

        self.assertEqual(workbook.sheets[0].rows[1], ("José", "120"))
        self.assertTrue(any("Windows-1252" in warning for warning in workbook.warnings))

    def test_html_xls_export_reads_the_largest_table(self):
        source = self.root / "export.xls"
        source.write_text(
            "<html><body>"
            "<table><tr><td>Documento</td><td>Folio</td></tr>"
            "<tr><td>FACTURA</td><td>11060</td></tr></table>"
            "</body></html>",
            encoding="utf-8",
        )

        workbook = self.reader.read(source)

        self.assertEqual(workbook.source_format, "xls")
        sheet = workbook.sheets[0]
        self.assertEqual(sheet.rows[0], ("Documento", "Folio"))
        self.assertEqual(sheet.rows[1], ("FACTURA", "11060"))
        self.assertTrue(any("exportación HTML" in warning for warning in workbook.warnings))

    def test_csv_preserves_ragged_rows_without_padding_or_discarding_values(self):
        source = self.root / "irregular.csv"
        source.write_text("A,B,C\n1,2\n3,4,5,6\n", encoding="utf-8")

        sheet = self.reader.read(source).sheets[0]

        self.assertEqual(sheet.rows[1], ("1", "2"))
        self.assertEqual(sheet.rows[2], ("3", "4", "5", "6"))
        self.assertEqual(sheet.column_count, 4)

    def test_xlsx_reads_all_sheets_and_preserves_formula_expressions(self):
        source = self.root / "libro.xlsx"
        workbook = openpyxl.Workbook()
        data = workbook.active
        data.title = "Datos"
        data.append(["Concepto", "Valor"])
        data.append(["Venta", 100])
        data.append(["Total", "=SUM(B2:B2)"])
        hidden = workbook.create_sheet("Auxiliar")
        hidden.sheet_state = "hidden"
        hidden.append(["Dato"])
        hidden.append(["Interno"])
        workbook.save(source)
        workbook.close()

        result = self.reader.read(source)

        self.assertEqual([sheet.name for sheet in result.sheets], ["Datos", "Auxiliar"])
        self.assertEqual(result.sheets[0].rows[2], ("Total", "=SUM(B2:B2)"))
        self.assertEqual(result.sheets[1].visibility, "hidden")
        self.assertEqual(result.sheets[0].formula_cells, ((3, 2),))
        self.assertTrue(any("fórmula" in warning.lower() for warning in result.warnings))

    def test_expected_hash_detects_source_file_changes(self):
        source = self.root / "balance.csv"
        source.write_text("Cuenta,Saldo\nCaja,100", encoding="utf-8")

        with self.assertRaises(IngestionIntegrityError):
            self.reader.read(source, expected_sha256="0" * 64)

    def test_unsupported_formats_are_rejected_with_a_clear_error(self):
        source = self.root / "documento.pdf"
        source.write_bytes(b"%PDF")

        with self.assertRaises(IngestionError):
            self.reader.read(source)

    def test_corrupt_excel_files_return_a_domain_error(self):
        source = self.root / "corrupt.xlsx"
        source.write_bytes(b"not a valid Excel workbook")

        with self.assertRaises(IngestionError):
            self.reader.read(source)

    def test_missing_files_are_rejected(self):
        with self.assertRaises(FileNotFoundError):
            self.reader.read(self.root / "no-existe.xlsx")


if __name__ == "__main__":
    unittest.main()
