import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from ui.main_window import MainWindow


class DesktopShellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.paths = AppPaths(Path(self.temp_dir.name) / "orquestador")
        self.context = ApplicationContext.initialize(self.paths)
        self.window = MainWindow(self.context)
        self.addCleanup(self.window.close)

    def test_main_window_exposes_approved_workspace_sections(self):
        expected = {
            "home",
            "projects",
            "data",
            "analysis",
            "reports",
            "history",
            "settings",
        }

        self.assertEqual(set(self.window.pages), expected)
        self.assertEqual(self.window.navigation_buttons.keys(), expected)

    def test_navigation_changes_the_active_workspace_page(self):
        self.window.navigate("analysis")

        self.assertEqual(self.window.current_page, "analysis")
        self.assertIs(
            self.window.page_stack.currentWidget(),
            self.window.pages["analysis"],
        )

    def test_project_page_creates_and_selects_project(self):
        page = self.window.pages["projects"]
        page.name_input.setText("  Informe financiero  ")
        page.description_input.setText("Cierre mensual")
        page.create_project()

        projects = self.context.projects.list_projects()

        self.assertEqual(len(projects), 1)
        self.assertEqual(projects[0].name, "Informe financiero")
        self.assertEqual(self.window.current_project.id, projects[0].id)

    def test_data_page_registers_source_in_managed_project_storage(self):
        project = self.context.projects.create_project("Prueba")
        source = Path(self.temp_dir.name) / "pagos.csv"
        source.write_text("Estado,Importe\nPagadas,100\n", encoding="utf-8")
        page = self.window.pages["data"]
        page.set_project(project)
        registered = page.import_source_file(source)

        self.assertEqual(registered.original_name, "pagos.csv")
        self.assertTrue(self.context.source_files.path_for(registered).is_file())
        self.assertEqual(page.file_list.count(), 1)
        self.assertEqual(self.window.current_source_file.id, registered.id)

    def test_data_page_has_an_explicit_empty_state_without_project(self):
        page = self.window.pages["data"]
        page.set_project(None)

        self.assertFalse(page.import_button.isEnabled())
        self.assertIn("Selecciona un proyecto", page.empty_state.text())


if __name__ == "__main__":
    unittest.main()
