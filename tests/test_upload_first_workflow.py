import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from ui.main_window import MainWindow


class UploadFirstWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.context = ApplicationContext.initialize(
            AppPaths(Path(self.temp_dir.name) / "orquestador")
        )
        self.window = MainWindow(self.context)
        self.addCleanup(self.window.close)

    def test_application_starts_on_file_upload_without_project_form(self):
        self.assertEqual(self.window.current_page, "data")
        self.assertEqual(self.window.page_title.text(), "Cargar archivo")
        self.assertEqual(self.window.workspace_identity.text(), "ORQUESTADOR")
        self.assertEqual(self.window.workflow_progress.maximum(), 7)
        self.assertEqual(self.window.workflow_progress.value(), 1)
        self.assertIsNone(self.window.current_project)
        self.assertIsNone(self.window.current_source_file)
        self.assertTrue(self.window.pages["data"].import_button.isEnabled())
        self.assertTrue(self.window.pages["projects"].isHidden())

    def test_first_file_creates_internal_workspace_and_registers_source(self):
        source = Path(self.temp_dir.name) / "Cartera.xlsx"
        source.write_bytes(b"placeholder workbook bytes")

        registered = self.window.pages["data"].import_source_file(source)

        self.assertIsNotNone(self.window.current_project)
        self.assertEqual(self.window.current_project.name, "Análisis - Cartera")
        self.assertEqual(registered.original_name, "Cartera.xlsx")
        self.assertEqual(self.window.current_source_file.id, registered.id)
        self.assertTrue(self.context.source_files.path_for(registered).is_file())
        self.assertTrue(self.window.continue_button.isEnabled())

    def test_invalid_file_does_not_create_an_internal_workspace(self):
        source = Path(self.temp_dir.name) / "notas.txt"
        source.write_text("No es una fuente admitida", encoding="utf-8")

        with self.assertRaises(ValueError):
            self.window.pages["data"].import_source_file(source)

        self.assertIsNone(self.window.current_project)
        self.assertEqual(self.context.projects.list_projects(), [])

    def test_drop_zone_accepts_supported_local_files(self):
        page = self.window.pages["data"]
        self.assertTrue(page.drop_zone.acceptDrops())
        self.assertIn("Excel", page.drop_zone.text())
        self.assertTrue(page.import_button.isEnabled())

    def test_dropped_file_is_imported_without_a_project_form(self):
        source = Path(self.temp_dir.name) / "ventas.csv"
        source.write_text("Mes,Total\\nEnero,100\\n", encoding="utf-8")

        self.window.pages["data"]._import_dropped_paths([source])

        self.assertEqual(self.window.pages["data"].file_list.count(), 1)
        self.assertEqual(self.window.current_source_file.original_name, "ventas.csv")
        self.assertIsNotNone(self.window.current_project)

    def test_multiple_dropped_files_are_not_combined_silently(self):
        first = Path(self.temp_dir.name) / "ventas.csv"
        second = Path(self.temp_dir.name) / "costos.csv"
        first.write_text("Mes,Total\\nEnero,100\\n", encoding="utf-8")
        second.write_text("Mes,Total\\nEnero,40\\n", encoding="utf-8")

        from unittest.mock import patch
        with patch("ui.pages.files_page.QMessageBox.information") as information:
            imported = self.window.pages["data"]._import_dropped_paths([first, second])

        self.assertEqual(imported, [])
        self.assertEqual(self.context.projects.list_projects(), [])
        information.assert_called_once()
        self.assertIn("no se combinarán", information.call_args.args[2])

    def test_data_review_is_embedded_in_the_same_window(self):
        source = Path(self.temp_dir.name) / "Cartera.csv"
        source.write_text("Estado,Importe\\nPagadas,100\\n", encoding="utf-8")
        page = self.window.pages["data"]
        page.import_source_file(source)

        page._open_preparation()

        self.assertIsNotNone(page.preparation_dialog)
        self.assertFalse(page.preparation_dialog.isWindow())
        self.assertFalse(page.preparation_dialog.isHidden())
        self.assertTrue(page.upload_surface.isHidden())
        self.assertFalse(self.window.continue_button.isHidden())
        self.assertEqual(self.window.continue_button.text(), "Generar vista previa")
        self.assertEqual(self.window.workflow_progress.value(), 2)
        self.assertEqual(self.window.page_title.text(), "Revisar estructura")
        self.assertTrue(self.window.back_button.isEnabled())

        page.preparation_dialog._request_back()

        self.assertTrue(page.upload_surface.isVisible() or not page.upload_surface.isHidden())
        self.assertTrue(self.window.continue_button.isVisible() or not self.window.continue_button.isHidden())
        self.assertTrue(self.window.continue_button.isEnabled())
        self.assertEqual(self.window.workflow_progress.value(), 1)
        self.assertEqual(self.window.page_title.text(), "Cargar archivo")

    def test_confirming_inline_review_advances_to_analysis(self):
        source = Path(self.temp_dir.name) / "Cartera.csv"
        source.write_text(
            "Estado de pago,Importe\nPagadas,150000\nPor Pagar,50000\n",
            encoding="utf-8",
        )
        page = self.window.pages["data"]
        page.import_source_file(source)
        page._open_preparation()
        review = page.preparation_dialog
        preparation_events = []
        review_events = []
        page.preparation_completed.connect(preparation_events.append)
        review.preparation_ready.connect(review_events.append)

        self.assertEqual(review.sheet_combo.currentIndex(), 0)
        review.build_dataset()
        review.confirm_all_checkbox.setChecked(True)
        result = review.validate_mappings()

        self.assertIsNotNone(result)
        self.assertTrue(
            result.ready_for_semantic_analysis,
            getattr(result.mapping_validation, "errors", None),
        )
        self.assertEqual(len(review_events), 1)
        self.assertEqual(len(preparation_events), 1)
        self.assertEqual(self.window.current_page, "analysis")
        self.assertEqual(self.window.workflow_progress.value(), 4)
        self.assertTrue(self.window.current_preparation.ready_for_semantic_analysis)
        self.assertTrue(review.isHidden())

    def test_workflow_has_seven_meaningful_stages_in_one_window(self):
        self.assertEqual(
            self.window.workflow_stage_labels,
            (
                "Cargar archivo",
                "Revisar estructura",
                "Preparar datos",
                "Definir análisis",
                "Revisar plan",
                "Resultados y auditoría",
                "Informe",
            ),
        )
        self.assertTrue(self.window.sidebar.isHidden())
        self.assertTrue(self.window.context_panel.isHidden())
        self.assertEqual(self.window.page_stack.count(), 7)

    def test_preparation_review_exposes_one_primary_continue_action(self):
        source = Path(self.temp_dir.name) / "Cartera.csv"
        source.write_text(
            "Estado de pago,Importe\\nPagadas,150000\\nPor Pagar,50000\\n",
            encoding="utf-8",
        )
        self.window.pages["data"].import_source_file(source)
        self.window._continue_workflow()

        review = self.window.pages["data"].preparation_dialog
        self.assertEqual(self.window.workflow_step, 1)
        self.assertEqual(self.window.continue_button.text(), "Generar vista previa")
        self.assertTrue(review.mapping_table.isHidden())
        self.assertTrue(review.validate_button.isHidden())

        review.build_dataset()

        self.assertEqual(self.window.workflow_step, 2)
        self.assertFalse(review.mapping_table.isHidden())
        self.assertEqual(
            self.window.continue_button.text(),
            "Confirmar columnas y continuar",
        )
        self.assertTrue(review.confirm_all_checkbox.isEnabled())

    def test_global_continue_button_drives_structure_and_mapping_confirmation(self):
        source = Path(self.temp_dir.name) / "Cartera.csv"
        source.write_text(
            "Estado de pago,Importe\nPagadas,150000\nPor Pagar,50000\n",
            encoding="utf-8",
        )
        self.window.pages["data"].import_source_file(source)

        self.window.continue_button.click()
        review = self.window.pages["data"].preparation_dialog
        self.assertEqual(self.window.workflow_step, 1)
        self.assertEqual(self.window.continue_button.text(), "Generar vista previa")

        self.window.continue_button.click()
        self.assertEqual(self.window.workflow_step, 2)
        self.assertEqual(
            self.window.continue_button.text(),
            "Confirmar columnas y continuar",
        )

        review.confirm_all_checkbox.setChecked(True)
        self.window.continue_button.click()

        self.assertEqual(self.window.current_page, "analysis")
        self.assertEqual(self.window.workflow_step, 3)
        self.assertTrue(self.window.current_preparation.ready_for_semantic_analysis)
        self.assertEqual(self.window.workflow_progress.value(), 4)

    def test_report_stage_uses_one_primary_action_for_bi_preview_and_approval(self):
        from types import SimpleNamespace

        reports = self.window.pages["reports"]
        self.window.current_page = "reports"
        self.window.workflow_step = 6
        self.window.current_workflow_result = SimpleNamespace(reportable=True)
        reports.business_result = None
        reports.preview = None
        reports.preview_opened = False
        reports.artifact = None
        self.window._update_workflow_controls()

        self.assertEqual(self.window.continue_button.text(), "Preparar informe")
        self.assertTrue(self.window.continue_button.isEnabled())
        self.assertTrue(reports.build_insights_button.isHidden())
        self.assertTrue(reports.preview_button.isHidden())
        self.assertTrue(reports.open_preview_button.isHidden())
        self.assertTrue(reports.finalize_button.isHidden())

        reports.business_result = SimpleNamespace(reportable=True)
        self.window._update_workflow_controls()
        self.assertEqual(self.window.continue_button.text(), "Generar vista previa")

        reports.preview = object()
        self.window._update_workflow_controls()
        self.assertEqual(self.window.continue_button.text(), "Abrir vista previa")

        reports.preview_opened = True
        reports.approval_check.setEnabled(True)
        reports.approval_check.setChecked(False)
        self.window._update_workflow_controls()
        self.assertFalse(self.window.continue_button.isEnabled())

        reports.approval_check.setChecked(True)
        self.assertEqual(
            self.window.continue_button.text(),
            "Aprobar y generar informe",
        )
        self.assertTrue(self.window.continue_button.isEnabled())

    def test_non_reportable_analysis_stays_in_results_and_blocks_report_step(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        self.window.current_page = "analysis"
        with patch.object(self.window.pages["reports"], "set_workflow_result"):
            self.window._on_analysis_completed(SimpleNamespace(reportable=False))

        self.assertEqual(self.window.workflow_step, 5)
        self.assertEqual(self.window.workflow_progress.value(), 6)
        self.assertFalse(self.window.continue_button.isEnabled())

    def test_continue_opens_preparation_from_upload_stage(self):
        source = Path(self.temp_dir.name) / "Cartera.csv"
        source.write_text("Estado,Importe\nPagadas,100\n", encoding="utf-8")
        self.window.pages["data"].import_source_file(source)

        calls = []
        self.window.pages["data"]._open_preparation = lambda: calls.append("prepare")
        self.window._continue_workflow()

        self.assertEqual(calls, ["prepare"])
        self.assertEqual(self.window.current_page, "data")


if __name__ == "__main__":
    unittest.main()
