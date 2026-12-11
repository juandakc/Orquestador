import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QLineEdit, QScrollArea

from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from ui.pages.preparation_dialog import PreparationDialog


class PreparationDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.context = ApplicationContext.initialize(
            AppPaths(Path(self.temp_dir.name) / "orquestador")
        )
        self.project = self.context.projects.create_project("Prueba")
        source = Path(self.temp_dir.name) / "pagos.csv"
        source.write_text(
            "Estado de pago,Importe\nPagadas,150000\nPor Pagar,50000\n",
            encoding="utf-8",
        )
        self.source_file = self.context.source_files.register_source_file(
            self.project.id, source
        )
        self.dialog = PreparationDialog(
            self.context.dataset_preparation,
            self.context.source_files,
            self.source_file,
        )
        self.addCleanup(self.dialog.close)

    def test_preparation_content_is_scrollable_on_compact_displays(self):
        scroll = self.dialog.findChild(QScrollArea, "preparationScroll")

        self.assertIsNotNone(scroll)
        self.assertTrue(scroll.widgetResizable())
        self.assertEqual(self.dialog.minimumWidth(), 760)
        self.assertEqual(self.dialog.minimumHeight(), 560)

    def test_mapping_table_uses_the_shared_readable_table_behavior(self):
        table = self.dialog.mapping_table

        self.assertTrue(table.alternatingRowColors())
        self.assertFalse(table.wordWrap())
        self.assertFalse(table.showGrid())
        self.assertTrue(table.verticalHeader().isHidden())

    def test_source_inspection_does_not_expose_local_path_errors(self):
        marker = "PRIVATE_PATH_C_Users_analyst_managed_source_xlsx"
        with patch.object(
            self.context.dataset_preparation,
            "inspect_source",
            side_effect=OSError(f"cannot open {marker}"),
        ):
            result = self.dialog.inspect_source()

        self.assertIsNone(result)
        self.assertNotIn(marker, self.dialog.status_label.text())
        self.assertIn("No se pudo inspeccionar", self.dialog.status_label.text())

    def test_inspection_and_dataset_build_require_explicit_sheet_and_header(self):
        self.dialog.inspect_source()

        self.assertEqual(self.dialog.sheet_combo.count(), 1)
        self.assertIsNone(self.dialog.preparation_result.dataset)
        self.assertFalse(self.dialog.build_button.isEnabled())

        self.dialog.sheet_combo.setCurrentIndex(0)
        self.assertIsNone(self.dialog.build_dataset())
        self.assertIsNone(self.dialog.preparation_result.dataset)
        self.dialog.header_row_spin.setValue(1)
        self.dialog.build_dataset()

        self.assertEqual(self.dialog.preparation_result.status.value, "mapping_required")
        self.assertEqual(self.dialog.preparation_result.dataset.row_count, 2)
        self.assertIn("2 filas", self.dialog.profile_label.text())
        self.assertEqual(self.dialog.mapping_table.rowCount(), 2)

    def test_mapping_is_not_confirmed_until_user_checks_each_column(self):
        self.dialog.inspect_source()
        self.dialog.sheet_combo.setCurrentIndex(0)
        self.dialog.header_row_spin.setValue(1)
        self.dialog.build_dataset()

        self.dialog.validate_mappings()
        self.assertEqual(self.dialog.preparation_result.status.value, "mapping_invalid")
        self.assertFalse(self.dialog.preparation_result.ready_for_semantic_analysis)

        for row in range(self.dialog.mapping_table.rowCount()):
            checkbox = self.dialog.mapping_table.cellWidget(row, 5)
            self.assertIsInstance(checkbox, QCheckBox)
            checkbox.setChecked(True)

        self.dialog.validate_mappings()
        self.assertTrue(self.dialog.preparation_result.ready_for_semantic_analysis)
        self.assertEqual(self.dialog.preparation_result.status.value, "ready_for_semantic_analysis")
        self.assertEqual(self.dialog.preparation_result.column_mappings[0].semantic_name, "estado_de_pago")
        self.assertEqual(self.dialog.preparation_result.column_mappings[1].semantic_name, "importe")

    def test_currency_mapping_requires_an_explicit_iso_currency(self):
        self.dialog.inspect_source()
        self.dialog.sheet_combo.setCurrentIndex(0)
        self.dialog.header_row_spin.setValue(1)
        self.dialog.build_dataset()

        currency_type = self.dialog.mapping_table.cellWidget(1, 2)
        currency_code = self.dialog.mapping_table.cellWidget(1, 4)
        confirmation = self.dialog.mapping_table.cellWidget(1, 5)
        self.assertIsInstance(currency_type, QComboBox)
        self.assertIsInstance(currency_code, QLineEdit)
        self.assertIsInstance(confirmation, QCheckBox)
        currency_type.setCurrentText("currency")
        currency_code.setText("COP")
        for row in range(self.dialog.mapping_table.rowCount()):
            self.dialog.mapping_table.cellWidget(row, 5).setChecked(True)

        self.dialog.validate_mappings()

        self.assertTrue(self.dialog.preparation_result.ready_for_semantic_analysis)
        self.assertEqual(self.dialog.preparation_result.column_mappings[1].currency, "COP")


if __name__ == "__main__":
    unittest.main()
