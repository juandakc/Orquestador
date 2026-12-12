import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from ui.main_window import WORKFLOW_STEPS, MainWindow
from ui.pages.preparation_dialog import PreparationDialog


class GuidedWorkflowTests(unittest.TestCase):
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

    def test_startup_is_upload_first_with_seven_guided_stages(self):
        self.assertEqual(
            tuple(step.key for step in WORKFLOW_STEPS),
            ("start", "files", "review", "analysis", "plan", "results", "report"),
        )
        self.assertEqual(self.window.current_step, "start")
        self.assertEqual(self.window.current_page, "chat")
        self.assertTrue(self.window._chat_mode)
        self.assertTrue(self.window.progress_label.isHidden())
        self.assertIs(
            self.window.page_stack.currentWidget(),
            self.window.pages["chat"],
        )
        self.assertIsNone(self.window.current_project)
        self.assertIsNone(self.window.current_source_file)
        self.assertTrue(self.window.pages["data"].import_button.isEnabled())
        self.assertTrue(self.window.workflow_footer.isHidden())
        self.assertFalse(hasattr(self.window, "navigation_buttons"))

    def test_first_file_creates_internal_project_and_enables_continue(self):
        source = Path(self.temp_dir.name) / "Cartera.csv"
        source.write_text("Estado,Importe\nPagada,100\n", encoding="utf-8")

        registered = self.window.pages["data"].import_source_file(source)
        self.window.navigate("start")

        self.assertIsNotNone(self.window.current_project)
        self.assertEqual(self.window.current_project.name, "Análisis - Cartera")
        self.assertEqual(self.window.current_source_file.id, registered.id)
        self.assertTrue(self.window.continue_button.isEnabled())

        self.window.continue_button.click()
        self.assertEqual(self.window.current_step, "files")
        self.assertEqual(self.window.progress_label.text(), "Paso 2 de 7 · Revisar archivo")
        self.assertFalse(self.window.workflow_status.text().startswith("Archivo seleccionado:"))

    def test_resumed_file_stage_shows_inspection_and_global_continue_advances(self):
        project = self.context.projects.create_project("Trabajo guardado")
        source = Path(self.temp_dir.name) / "Cartera.csv"
        source.write_text("Estado,Importe\nPagada,100\n", encoding="utf-8")
        registered = self.context.source_files.register_source_file(project.id, source)
        self.context.workflow_drafts.save(
            {
                "schema_version": 1,
                "step": "files",
                "project_id": project.id,
                "source_file_id": registered.id,
                "state": {},
            }
        )
        resumed = MainWindow(self.context)
        self.addCleanup(resumed.close)

        self.assertTrue(resumed._chat_mode)
        self.assertIs(resumed.page_stack.currentWidget(), resumed.pages["chat"])
        resumed.navigate("files")
        page = resumed.pages["review"]
        self.assertEqual(resumed.current_step, "files")
        self.assertIs(resumed.page_stack.currentWidget(), page)
        self.assertEqual(page.sheet_combo.count(), 1)
        page.sheet_combo.setCurrentIndex(0)
        page.header_row_spin.setValue(1)
        self.assertTrue(resumed.continue_button.isEnabled())

        resumed.continue_button.click()

        self.assertEqual(resumed.current_step, "review")
        self.assertIsNotNone(page.preparation_result.dataset)

    def test_preparation_is_embedded_and_unlocks_the_next_stage_only_when_ready(self):
        source = Path(self.temp_dir.name) / "pagos.csv"
        source.write_text(
            "Estado de pago,Importe\nPagadas,150000\nPor Pagar,50000\n",
            encoding="utf-8",
        )
        self.window.pages["data"].import_source_file(source)
        self.window.navigate("start")
        self.window.continue_button.click()

        preparation_page = self.window._ensure_preparation_page()
        self.assertIsInstance(preparation_page, PreparationDialog)
        self.assertFalse(preparation_page.isWindow())
        self.assertEqual(self.window.current_step, "files")
        self.assertIs(
            self.window.page_stack.currentWidget(),
            preparation_page,
        )
        self.assertEqual(preparation_page.sheet_combo.count(), 1)
        preparation_page.sheet_combo.setCurrentIndex(0)
        preparation_page.header_row_spin.setValue(1)
        self.assertTrue(self.window.continue_button.isEnabled())
        preparation_page.header_row_spin.setValue(0)
        self.assertFalse(self.window.continue_button.isEnabled())
        preparation_page.header_row_spin.setValue(1)
        self.assertTrue(self.window.continue_button.isEnabled())
        self.window.continue_button.click()

        self.assertEqual(self.window.current_step, "review")
        self.assertTrue(
            preparation_page.preparation_result.ready_for_semantic_analysis
        )
        self.assertTrue(self.window.continue_button.isEnabled())

        self.window.continue_button.click()
        self.assertEqual(self.window.current_step, "analysis")
        analysis = self.window.pages["analysis"]
        self.assertTrue(analysis.preparation.ready_for_semantic_analysis)
        self.assertTrue(analysis.advanced_content.isHidden())

    def test_back_from_structure_review_preserves_selected_header_and_preview(self):
        source = Path(self.temp_dir.name) / "ambiguous.csv"
        source.write_text(
            "Norte,Centro,Sur\nAna,Luis,Marta\nPedro,Sara,Juan\n",
            encoding="utf-8",
        )
        self.window.pages["data"].import_source_file(source)
        self.window.continue_button.click()

        page = self.window._ensure_preparation_page()
        page.header_row_spin.setValue(2)
        self.assertTrue(self.window.continue_button.isEnabled())
        self.assertEqual(page.preview_table.horizontalHeaderItem(0).text(), "Ana")

        self.window.back_button.click()
        self.window.continue_button.click()

        self.assertEqual(self.window.current_step, "files")
        self.assertEqual(page.header_row_spin.value(), 2)
        self.assertEqual(page.preview_table.horizontalHeaderItem(0).text(), "Ana")
        self.assertTrue(self.window.continue_button.isEnabled())

    def test_back_preserves_analysis_request_and_preparation(self):
        project = self.context.projects.create_project("Trabajo recuperable")
        source = Path(self.temp_dir.name) / "pagos.csv"
        source.write_text("Estado,Importe\nPagada,50\n", encoding="utf-8")
        self.window._on_project_selected(project)
        self.window.pages["data"].import_source_file(source)
        self.window.navigate("review")

        preparation_page = self.window._ensure_preparation_page()
        preparation_page.inspect_source()
        preparation_page.sheet_combo.setCurrentIndex(0)
        preparation_page.header_row_spin.setValue(1)
        preparation_page.build_dataset()
        for row in range(preparation_page.mapping_table.rowCount()):
            preparation_page.mapping_table.cellWidget(row, 5).setChecked(True)
        preparation_page.validate_mappings()
        self.window.continue_button.click()

        analysis = self.window.pages["analysis"]
        analysis.plan_request_input.setPlainText("Comparar el total de pagos")
        self.window.back_button.click()
        self.window.continue_button.click()

        self.assertEqual(self.window.current_step, "analysis")
        self.assertEqual(
            analysis.plan_request_input.toPlainText(),
            "Comparar el total de pagos",
        )

    def test_more_menu_keeps_history_and_settings_available(self):
        actions = {action.text() for action in self.window.more_menu.actions()}
        self.assertIn("Conversaciones recientes", actions)
        self.assertIn("Historial de análisis", actions)
        self.assertIn("Configuración", actions)

    def test_results_and_report_remain_blocked_without_reportable_audit(self):
        self.window.navigate("results")
        self.assertFalse(self.window.continue_button.isEnabled())
        self.window.navigate("report")
        self.assertFalse(self.window.continue_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
