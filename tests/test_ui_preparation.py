import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import openpyxl

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QThreadPool
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QLineEdit, QScrollArea

from core.ai import AIDataInterpreter, AIGateway, ProviderResponse
from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from core.platform.runtime_config import RuntimeConfig
from ui.pages.preparation_dialog import PreparationDialog


class FakeProvider:
    provider_id = "ollama"
    is_local = True

    def __init__(self, response):
        self.response = response
        self.calls = []

    def complete(self, call):
        self.calls.append(call)
        return ProviderResponse(self.response)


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
            "prepare",
            side_effect=OSError(f"cannot open {marker}"),
        ):
            result = self.dialog.inspect_source()

        self.assertIsNone(result)
        self.assertNotIn(marker, self.dialog.status_label.text())
        self.assertIn("No se pudo inspeccionar", self.dialog.status_label.text())

    def test_single_sheet_is_selected_and_preview_uses_real_source_values(self):
        source_bytes = self.context.source_files.path_for(self.source_file).read_bytes()

        self.dialog.inspect_source()

        self.assertEqual(self.dialog.sheet_combo.count(), 1)
        self.assertTrue(self.dialog.sheet_combo.isHidden())
        self.assertEqual(self.dialog.preparation_result.selected_sheet_name, "pagos")
        self.assertEqual(self.dialog.preparation_result.dataset.row_count, 2)
        self.assertEqual(self.dialog.preview_table.horizontalHeaderItem(0).text(), "Estado de pago")
        self.assertEqual(self.dialog.preview_table.item(0, 0).text(), "Pagadas")
        self.assertEqual(self.dialog.preview_table.item(0, 1).text(), "150000")
        self.assertIn("3 filas", self.dialog.file_summary.text())
        self.assertTrue(self.dialog.can_continue)
        self.assertTrue(self.dialog.advanced_panel.isHidden())
        self.assertEqual(
            self.context.source_files.path_for(self.source_file).read_bytes(),
            source_bytes,
        )

    def test_phone_and_cellphone_columns_do_not_require_user_fields(self):
        source = Path(self.temp_dir.name) / "contactos.csv"
        source.write_text(
            "Teléfono,Celular,Cliente\n"
            "555-ABC,Sin dato,Ana\n"
            "9.876.543,123456789,Luis\n",
            encoding="utf-8",
        )
        self.source_file = self.context.source_files.register_source_file(
            self.project.id,
            source,
        )
        self.dialog.close()
        self.dialog = PreparationDialog(
            self.context.dataset_preparation,
            self.context.source_files,
            self.source_file,
        )
        self.addCleanup(self.dialog.close)

        self.dialog.inspect_source()

        mappings = self.dialog._collect_mappings(approve_suggestions=True)
        self.assertEqual(len(self.dialog._ambiguous_controls), 0)
        self.assertTrue(self.dialog.ambiguous_section.isHidden())
        if not self.dialog._header_confirmed:
            self.dialog.header_confirmation.setChecked(True)
        self.assertTrue(self.dialog.can_continue)
        self.assertEqual(
            tuple((mapping.semantic_type, mapping.role) for mapping in mappings[:2]),
            (("identifier", "identifier"), ("identifier", "identifier")),
        )

    def test_ai_interpretation_is_used_prepared_and_restored_from_draft(self):
        settings = RuntimeConfig(ai_model="local-test-model")
        response = {
            "summary": "Se identificaron estados de pago e importes.",
            "columns": [
                {
                    "column_id": "column_0001",
                    "meaning": "Estado de pago",
                    "semantic_name": "payment_status",
                    "semantic_type": "payment_status",
                    "role": "dimension",
                    "currency": None,
                    "evidence": ["El encabezado Estado de pago y la muestra Pagadas"],
                    "confidence": "high",
                    "warnings": [],
                    "ambiguities": [],
                    "related_column_ids": [],
                },
                {
                    "column_id": "column_0002",
                    "meaning": "Importe numérico",
                    "semantic_name": "importe",
                    "semantic_type": "number",
                    "role": "measure",
                    "currency": None,
                    "evidence": ["El encabezado Importe y la muestra 150000"],
                    "confidence": "high",
                    "warnings": [],
                    "ambiguities": [],
                    "related_column_ids": [],
                },
            ],
            "relationships": [],
            "warnings": [],
        }
        provider = FakeProvider(json.dumps(response, ensure_ascii=False))
        gateway = AIGateway(
            {"ollama": provider},
            settings_provider=lambda: settings,
        )
        self.dialog.ai_interpreter = AIDataInterpreter(
            gateway,
            lambda: settings,
        )
        completed = []
        self.dialog.interpretation_finished.connect(completed.append)

        self.dialog.inspect_source()
        for _ in range(100):
            if completed:
                break
            QTest.qWait(20)
        self.assertTrue(QThreadPool.globalInstance().waitForDone(3000))
        QApplication.processEvents()

        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(self.dialog._interpretation_source, "ai")
        self.assertTrue(self.dialog.can_continue)
        result = self.dialog.confirm_interpretation()
        self.assertTrue(result.ready_for_semantic_analysis)
        self.assertEqual(
            tuple(mapping.decision_source for mapping in result.column_mappings),
            ("ai", "ai"),
        )
        self.assertTrue(
            all(mapping.approved_automatically for mapping in result.column_mappings)
        )
        self.assertFalse(any(mapping.confirmed_by_user for mapping in result.column_mappings))

        restored = PreparationDialog(
            self.context.dataset_preparation,
            self.context.source_files,
            self.source_file,
        )
        self.addCleanup(restored.close)
        restored_result = restored.restore_draft_state(self.dialog.draft_state())

        self.assertTrue(
            restored_result.ready_for_semantic_analysis,
            f"{restored.status_label.text()} · {restored_result.mapping_validation}",
        )
        self.assertEqual(restored_result.interpretation_source, "ai")
        self.assertEqual(
            tuple(mapping.semantic_name for mapping in restored_result.column_mappings),
            ("payment_status", "importe"),
        )

    def test_ambiguous_header_requires_confirmation_before_continue(self):
        source = Path(self.temp_dir.name) / "ambiguous.csv"
        source.write_text(
            "Norte,Centro,Sur\nAna,Luis,Marta\nPedro,Sara,Juan\n",
            encoding="utf-8",
        )
        self.source_file = self.context.source_files.register_source_file(
            self.project.id, source
        )
        self.dialog.close()
        self.dialog = PreparationDialog(
            self.context.dataset_preparation,
            self.context.source_files,
            self.source_file,
        )
        self.addCleanup(self.dialog.close)

        self.dialog.inspect_source()

        self.assertFalse(self.dialog.header_confirmation.isHidden())
        self.assertIn("No estamos completamente seguros", self.dialog.header_ambiguity_label.text())
        self.assertEqual(self.dialog.interpretation_label.text(), "Revisión pendiente.")
        self.assertFalse(self.dialog.can_continue)
        self.dialog.header_confirmation.setChecked(True)
        self.assertTrue(self.dialog.can_continue)

    def test_multiple_sheets_recommend_data_and_discard_preview_when_sheet_has_no_header(self):
        source = Path(self.temp_dir.name) / "libro.xlsx"
        workbook = openpyxl.Workbook()
        notes = workbook.active
        notes.title = "Notas"
        notes.append(["Solo una nota"])
        data = workbook.create_sheet("Datos")
        data.append(["Cliente", "Saldo"])
        data.append(["Ana", 125])
        workbook.save(source)
        workbook.close()
        self.source_file = self.context.source_files.register_source_file(
            self.project.id, source
        )
        self.dialog.close()
        self.dialog = PreparationDialog(
            self.context.dataset_preparation,
            self.context.source_files,
            self.source_file,
        )
        self.addCleanup(self.dialog.close)

        self.dialog.inspect_source()

        self.assertEqual(self.dialog.sheet_combo.count(), 2)
        self.assertFalse(self.dialog.sheet_combo.isHidden())
        self.assertEqual(self.dialog.sheet_combo.currentData(), "Datos")
        self.assertEqual(self.dialog.preview_table.item(0, 0).text(), "Ana")
        notes_index = self.dialog.sheet_combo.findData("Notas")
        self.dialog.sheet_combo.setCurrentIndex(notes_index)
        self.assertEqual(self.dialog.preview_table.rowCount(), 0)
        self.assertFalse(self.dialog.can_continue)

    def test_header_change_clears_previous_preview_and_disables_continue(self):
        self.dialog.inspect_source()
        self.assertTrue(self.dialog.can_continue)
        self.assertGreater(self.dialog.preview_table.rowCount(), 0)

        self.dialog.header_row_spin.setValue(0)

        self.assertEqual(self.dialog.preview_table.rowCount(), 0)
        self.assertFalse(self.dialog.can_continue)
        self.dialog.header_row_spin.setValue(1)
        self.assertGreater(self.dialog.preview_table.rowCount(), 0)

    def test_ambiguous_numeric_mapping_needs_user_resolution(self):
        source = Path(self.temp_dir.name) / "montos.csv"
        source.write_text(
            "Importe,Referencia\n395.640,F-1\n1.000.000,F-2\n",
            encoding="utf-8",
        )
        self.source_file = self.context.source_files.register_source_file(
            self.project.id, source
        )
        self.dialog.close()
        self.dialog = PreparationDialog(
            self.context.dataset_preparation,
            self.context.source_files,
            self.source_file,
        )
        self.addCleanup(self.dialog.close)

        self.dialog.inspect_source()

        self.assertFalse(self.dialog.can_continue)
        self.assertEqual(
            self.dialog.ambiguous_mapping_label.text(),
            "Necesitamos confirmar algunos datos",
        )
        self.assertTrue(self.dialog.interpretation_label.isHidden())
        self.assertIn("column_0001", self.dialog._ambiguous_controls)
        self.assertIn("Importe", self.dialog._ambiguous_controls["column_0001"]["proposal"].text())
        self.dialog.advanced_toggle.click()
        self.assertFalse(self.dialog.advanced_panel.isHidden())
        choice = self.dialog._ambiguous_controls["column_0001"]["choice"]
        choice.setCurrentIndex(choice.findData("text"))
        self.assertEqual(self.dialog.mapping_table.cellWidget(0, 2).currentText(), "text")
        self.assertFalse(self.dialog.can_continue)
        choice.setCurrentIndex(choice.findData("suggested"))
        self.assertEqual(self.dialog.mapping_table.cellWidget(0, 2).currentText(), "number")
        self.dialog._ambiguous_controls["column_0001"]["confirmation"].setChecked(True)
        self.assertTrue(self.dialog.can_continue)
        self.assertTrue(self.dialog.ambiguous_section.isHidden())
        self.dialog.confirm_interpretation()
        self.assertTrue(self.dialog.preparation_result.ready_for_semantic_analysis)

    def test_six_financial_and_contact_columns_are_inferred_without_individual_fields(self):
        source = Path(self.temp_dir.name) / "facturas.xlsx"
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Facturas"
        sheet.append(("Celular", "Neto", "IVA", "Total", "Pagado", "Por Pagar"))
        sheet.append((951234567, 100000, 19000, 119000, 100000, 19000))
        sheet.append(("+56 9 8765 4321", "100.000", "19.000", "119.000", "100.000", "19.000"))
        workbook.save(source)
        workbook.close()
        self.source_file = self.context.source_files.register_source_file(
            self.project.id, source
        )
        self.dialog.close()
        self.dialog = PreparationDialog(
            self.context.dataset_preparation,
            self.context.source_files,
            self.source_file,
        )
        self.addCleanup(self.dialog.close)

        original_bytes = self.context.source_files.path_for(self.source_file).read_bytes()
        self.dialog.inspect_source()

        self.assertEqual(len(self.dialog._ambiguous_controls), 0)
        self.assertTrue(self.dialog.can_continue)
        self.assertTrue(self.dialog.ambiguous_section.isHidden())
        self.assertEqual(
            self.dialog.mapping_table.cellWidget(0, 3).currentText(),
            "identifier",
        )
        self.assertEqual(
            self.dialog.mapping_table.cellWidget(0, 2).currentText(),
            "identifier",
        )

        expected_names = {
            "Celular": ("celular", "identifier", "identifier"),
            "Neto": ("neto", "number", "measure"),
            "IVA": ("iva", "number", "measure"),
            "Total": ("total", "number", "measure"),
            "Pagado": ("pagado", "number", "measure"),
            "Por Pagar": ("por_pagar", "number", "measure"),
        }
        mappings = self.dialog._collect_mappings(approve_suggestions=True)
        by_source = {
            column.display_label: mapping
            for column, mapping in zip(
                self.dialog.preparation_result.dataset.columns,
                mappings,
            )
        }
        for label, (semantic_name, semantic_type, role) in expected_names.items():
            mapping = by_source[label]
            self.assertEqual(mapping.semantic_name, semantic_name)
            self.assertEqual(mapping.semantic_type, semantic_type)
            self.assertEqual(mapping.role, role)
            self.assertIsNone(mapping.currency)

        self.assertTrue(self.dialog.can_continue)
        result = self.dialog.confirm_interpretation()
        self.assertTrue(result.ready_for_semantic_analysis)
        self.assertTrue(all(mapping.approved_automatically for mapping in result.column_mappings))
        self.assertFalse(any(mapping.confirmed_by_user for mapping in result.column_mappings))
        self.assertEqual(
            self.context.source_files.path_for(self.source_file).read_bytes(),
            original_bytes,
        )

        saved_state = self.dialog.draft_state()
        restored = PreparationDialog(
            self.context.dataset_preparation,
            self.context.source_files,
            self.source_file,
        )
        self.addCleanup(restored.close)
        restored.restore_draft_state(saved_state)
        self.assertTrue(restored.preparation_result.ready_for_semantic_analysis)
        self.assertEqual(
            tuple(mapping.semantic_name for mapping in restored.preparation_result.column_mappings),
            ("celular", "neto", "iva", "total", "pagado", "por_pagar"),
        )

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
