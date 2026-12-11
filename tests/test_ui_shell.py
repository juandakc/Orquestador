import os
import sqlite3
import tempfile
import time
from dataclasses import replace
import unittest
from pathlib import Path
from unittest.mock import patch
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QMessageBox,
    QTableWidget,
)

from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from ui.main_window import MainWindow
from ui.pages.backups_page import BackupsPage, _BackupTask


class FakeOllamaModelCatalog:
    def __init__(self, models=None, error=None):
        self.models = tuple(models or ())
        self.error = error
        self.calls = 0

    def list_models(self):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.models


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
        self.addCleanup(
            self._wait_for_backup_task,
            self.window.pages["settings"],
        )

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

    def test_layout_adapts_to_medium_and_compact_window_widths(self):
        self.window.show()
        self.window.resize(1100, 760)
        QApplication.processEvents()

        self.assertTrue(self.window.context_panel.isHidden())
        self.assertTrue(self.window.sidebar.isHidden())
        self.assertTrue(self.window.project_summary.isHidden())
        self.assertIs(
            self.window.workspace_scroll.widget(),
            self.window.page_stack,
        )

        self.window.resize(900, 680)
        QApplication.processEvents()

        self.assertTrue(self.window.context_panel.isHidden())
        self.assertTrue(self.window.sidebar.isHidden())
        compact_home = self.window.navigation_buttons["home"]
        self.assertEqual(compact_home.text(), "Inicio")
        self.assertFalse(compact_home.icon().isNull())
        self.assertEqual(compact_home.accessibleName(), "Inicio")
        self.assertEqual(self.window.product_identity.text(), "ORQUESTADOR")
        self.assertEqual(self.window.product_identity.toolTip(), "Orquestador")
        self.assertTrue(self.window.sidebar_footer.isHidden())
        self.assertTrue(self.window.project_summary.isHidden())
        self.assertEqual(
            self.window.navigation_buttons["home"].toolTip(),
            "Inicio",
        )

    def test_responsive_breakpoints_and_minimum_window_size_are_enforced(self):
        self.window.show()

        self.window.resize(980, 680)
        QApplication.processEvents()
        self.assertEqual(self.window.sidebar.width(), 238)

        self.window.resize(979, 680)
        QApplication.processEvents()
        self.assertEqual(self.window.sidebar.width(), 76)

        self.window.resize(1239, 760)
        QApplication.processEvents()
        self.assertTrue(self.window.context_panel.isHidden())

        self.window.resize(1240, 760)
        QApplication.processEvents()
        self.assertTrue(self.window.context_panel.isHidden())

        self.window.resize(800, 500)
        QApplication.processEvents()
        self.assertGreaterEqual(self.window.width(), 860)
        self.assertGreaterEqual(self.window.height(), 600)

    def test_long_project_name_remains_available_in_summary_tooltip(self):
        project_name = "Cierre financiero trimestral y conciliación de cartera"
        project = self.context.projects.create_project(project_name)
        self.window._on_project_selected(project)
        self.window.show()

        self.window.resize(1100, 760)
        QApplication.processEvents()
        self.assertEqual(self.window.project_summary.toolTip(), project_name)

        self.window.resize(900, 680)
        QApplication.processEvents()
        self.assertTrue(self.window.project_summary.isHidden())
        self.assertEqual(self.window.project_summary.toolTip(), project_name)

    def test_layout_restores_full_navigation_and_context_panel(self):
        self.window.show()
        self.window.resize(900, 680)
        QApplication.processEvents()
        self.assertTrue(self.window.context_panel.isHidden())

        self.window.resize(1400, 850)
        QApplication.processEvents()

        self.assertFalse(self.window.context_panel.isHidden())
        self.assertEqual(self.window.sidebar.width(), 238)
        full_home = self.window.navigation_buttons["home"]
        self.assertEqual(full_home.text(), "Inicio")
        self.assertFalse(full_home.icon().isNull())
        self.assertEqual(full_home.accessibleName(), "Inicio")

    def test_all_data_tables_use_consistent_compact_readable_behavior(self):
        tables = [
            table
            for page in self.window.pages.values()
            for table in page.findChildren(QTableWidget)
        ]

        self.assertEqual(len(tables), 7)
        for table in tables:
            with self.subTest(table=table.objectName() or type(table).__name__):
                self.assertTrue(table.alternatingRowColors())
                self.assertFalse(table.wordWrap())
                self.assertFalse(table.showGrid())
                self.assertEqual(
                    table.horizontalScrollMode(),
                    QAbstractItemView.ScrollMode.ScrollPerPixel,
                )
                self.assertEqual(
                    table.verticalScrollMode(),
                    QAbstractItemView.ScrollMode.ScrollPerPixel,
                )
                self.assertTrue(table.verticalHeader().isHidden())

    def test_navigation_changes_the_active_workspace_page(self):
        self.window.navigate("analysis")

        self.assertEqual(self.window.current_page, "analysis")
        self.assertIs(
            self.window.page_stack.currentWidget(),
            self.window.pages["analysis"],
        )

    def test_project_form_has_persistent_accessible_field_labels(self):
        page = self.window.pages["projects"]

        self.assertIs(page.name_label.buddy(), page.name_input)
        self.assertIs(page.description_label.buddy(), page.description_input)
        self.assertEqual(page.name_input.accessibleName(), "Nombre del análisis")
        self.assertEqual(
            page.description_input.accessibleName(),
            "Descripción (opcional)",
        )

    def test_project_page_explains_when_no_projects_exist(self):
        page = self.window.pages["projects"]

        self.assertFalse(page.empty_state.isHidden())
        self.assertTrue(page.project_list.isHidden())
        self.assertIn("Escribe un nombre arriba", page.empty_state.text())

        page.name_input.setText("Cartera mensual")
        page.create_project()

        self.assertTrue(page.empty_state.isHidden())
        self.assertFalse(page.project_list.isHidden())
        self.assertEqual(page.project_list.count(), 1)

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

    def test_long_source_file_name_remains_available_in_its_tooltip(self):
        project = self.context.projects.create_project("Fuentes")
        filename = (
            "Informe_financiero_consolidado_cuentas_por_cobrar_y_pagar_"
            "cierre_anual_2026_version_final.csv"
        )
        source = Path(self.temp_dir.name) / filename
        source.write_text("Estado,Importe\\nPagadas,100\\n", encoding="utf-8")
        page = self.window.pages["data"]
        page.set_project(project)
        page.import_source_file(source)

        self.assertIn(filename, page.file_list.item(0).toolTip())

    def test_project_creation_does_not_expose_local_storage_paths(self):
        page = self.window.pages["projects"]
        page.name_input.setText("Proyecto de prueba")
        marker = "PRIVATE_PATH_C_Users_analyst_projects_sqlite3"

        with patch.object(
            self.context.projects,
            "create_project",
            side_effect=OSError(f"cannot write {marker}"),
        ):
            result = page.create_project()

        self.assertIsNone(result)
        self.assertNotIn(marker, page.message_label.text())
        self.assertIn("No se pudo crear", page.message_label.text())

    def test_long_project_name_remains_available_in_project_list_tooltip(self):
        name = (
            "Consolidación financiera regional de cuentas por cobrar "
            "y conciliación intercompañías del cierre anual 2026"
        )
        page = self.window.pages["projects"]
        page.name_input.setText(name)
        project = page.create_project()

        item = page.project_list.item(0)
        self.assertEqual(item.text(), name)
        self.assertIn(name, item.toolTip())

    def test_file_import_does_not_expose_local_storage_paths(self):
        project = self.context.projects.create_project("Importación")
        page = self.window.pages["data"]
        page.set_project(project)
        marker = "PRIVATE_PATH_C_Users_analyst_source_csv"
        source_path = Path(self.temp_dir.name) / "source.csv"

        with (
            patch(
                "ui.pages.files_page.QFileDialog.getOpenFileName",
                return_value=(str(source_path), "CSV (*.csv)"),
            ),
            patch(
                "ui.pages.files_page.QMessageBox.warning"
            ) as warning,
            patch.object(
                self.context.source_files,
                "register_source_file",
                side_effect=OSError(f"cannot read {marker}"),
            ),
        ):
            page._choose_file()

        message = warning.call_args.args[2]
        self.assertNotIn(marker, message)
        self.assertIn("Verifica que exista", message)

    def test_data_page_has_an_explicit_empty_state_without_project(self):
        page = self.window.pages["data"]
        page.set_project(None)

        self.assertFalse(page.import_button.isEnabled())
        self.assertIn("Selecciona un proyecto", page.empty_state.text())

    def test_settings_page_lists_and_confirms_restoration_of_valid_backup(self):
        page = self.window.pages["settings"]
        self._wait_for_backup_task(page)
        backup = self.context.backup_service.create_backup(reason="manual")
        page.refresh()
        self._wait_for_backup_task(page)

        self.assertIsInstance(page, BackupsPage)
        self.assertEqual(page.backup_table.rowCount(), 2)
        for row in range(page.backup_table.rowCount()):
            tooltip = page.backup_table.item(row, 4).toolTip()
            self.assertEqual(tooltip, "Archivo de respaldo almacenado localmente.")
            self.assertNotIn(str(self.paths.root), tooltip)
        self.assertIn(
            "Manual",
            {page.backup_table.item(row, 2).text() for row in range(2)},
        )
        self.assertIn(
            "Íntegro",
            {page.backup_table.item(row, 3).text() for row in range(2)},
        )
        self.assertTrue(page.restore_button.isEnabled())

        with patch(
            "ui.pages.backups_page.QMessageBox.question",
            return_value=QMessageBox.StandardButton.No,
        ) as confirm:
            page.restore_selected()

        self.assertTrue(confirm.called)
        self.assertIsNone(page._task)

        with patch(
            "ui.pages.backups_page.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            page.restore_selected()
            self._wait_for_backup_task(page)
            QTest.qWait(20)
            QApplication.processEvents()
            self._wait_for_backup_task(page)

        self.assertIn("Respaldo de seguridad creado", page.status_label.text())
        self.assertTrue(backup.path.exists())

    def test_settings_page_saves_validated_backup_schedule_and_retention(self):
        page = self.window.pages["settings"]
        self._wait_for_backup_task(page)

        self.assertEqual(page.backup_interval_input.value(), 24)
        self.assertEqual(page.backup_retention_input.value(), 90)
        self.assertEqual(page.ai_model_input.text(), "")
        self.assertEqual(page.backup_interval_input.minimum(), 1)
        self.assertEqual(page.backup_interval_input.maximum(), 168)
        self.assertEqual(page.backup_retention_input.minimum(), 1)
        self.assertEqual(page.backup_retention_input.maximum(), 3650)
        self.assertIn("IA externa: desactivada", page.security_summary_label.text())
        self.assertIn(
            "autorización por operación",
            page.security_summary_label.text(),
        )
        self.assertIn("SQLite local de usuario único", page.security_summary_label.text())

        page.backup_interval_input.setValue(6)
        page.backup_retention_input.setValue(45)
        page.ai_model_input.setText("qwen2.5:7b")
        page.save_configuration()

        saved = self.context.config_store.load()
        self.assertEqual(saved.backup_interval_hours, 6)
        self.assertEqual(saved.backup_retention_days, 45)
        self.assertEqual(saved.ai_model, "qwen2.5:7b")
        self.assertFalse(saved.external_ai_enabled)
        self.assertTrue(saved.require_external_approval_per_operation)
        self.assertTrue(saved.logs_local_only)
        self.assertIn("Configuración guardada", page.config_status_label.text())

    def test_settings_page_discovers_and_selects_installed_local_models(self):
        page = self.window.pages["settings"]
        self.assertEqual(
            page.detect_models_button.accessibleName(),
            "Detectar modelos locales de Ollama",
        )
        self.assertEqual(
            page.ai_model_combo.accessibleName(),
            "Modelo local de IA",
        )
        self.assertIn("servicio local", page.detect_models_button.toolTip())
        page.ollama_provider = FakeOllamaModelCatalog(
            ("qwen2.5:7b", "llama3.2:3b")
        )
        page.detect_models_button.setEnabled(True)
        page.ai_model_input.setText("qwen2.5:7b")

        page.refresh_ai_models()
        for _ in range(100):
            if not page.models_in_progress:
                break
            QTest.qWait(10)
            QApplication.processEvents()

        self.assertFalse(page.models_in_progress)
        self.assertEqual(
            [page.ai_model_combo.itemText(index) for index in range(page.ai_model_combo.count())],
            ["qwen2.5:7b", "llama3.2:3b"],
        )
        self.assertEqual(page.ai_model_input.text(), "qwen2.5:7b")
        self.assertIn("2 modelo", page.model_discovery_status.text())

    def test_settings_page_does_not_discover_models_when_local_ai_is_disabled(self):
        page = self.window.pages["settings"]
        self._wait_for_backup_task(page)
        provider = FakeOllamaModelCatalog(("qwen2.5:7b",))
        page.ollama_provider = provider
        page.runtime_config = replace(
            page.runtime_config,
            local_ai_enabled=False,
        )
        page.detect_models_button.setEnabled(False)

        result = page.refresh_ai_models()

        self.assertIsNone(result)
        self.assertEqual(provider.calls, 0)
        self.assertFalse(page.detect_models_button.isEnabled())
        self.assertIn("IA local está desactivada", page.model_discovery_status.text())

    def test_settings_page_shows_safe_feedback_when_ollama_is_unavailable(self):
        page = self.window.pages["settings"]
        marker = "PRIVATE_LOCAL_ENDPOINT_DETAIL"
        page.ollama_provider = FakeOllamaModelCatalog(
            error=RuntimeError(marker)
        )
        page.detect_models_button.setEnabled(True)

        page.refresh_ai_models()
        for _ in range(100):
            if not page.models_in_progress:
                break
            QTest.qWait(10)
            QApplication.processEvents()

        self.assertFalse(page.models_in_progress)
        self.assertNotIn(marker, page.model_discovery_status.text())
        self.assertIn("Verifica que Ollama esté iniciado", page.model_discovery_status.text())

    def test_main_window_does_not_close_while_model_discovery_is_running(self):
        self._wait_for_backup_task(self.window.pages["settings"])

        class RunningTask:
            def isRunning(self):
                return True

        page = self.window.pages["settings"]
        page._models_task = RunningTask()
        try:
            with patch("ui.main_window.QMessageBox.information") as information:
                self.window.close()

            information.assert_called_once()
            self.assertEqual(
                information.call_args.args[1],
                "Consulta de modelos en curso",
            )
        finally:
            page._models_task = None

    def test_settings_page_receives_the_local_ollama_model_catalog_provider(self):
        page = self.window.pages["settings"]

        self.assertIs(page.ollama_provider, self.context.ollama_provider)

    def test_settings_page_rejects_invalid_local_model_identifiers(self):
        page = self.window.pages["settings"]
        self._wait_for_backup_task(page)
        page.ai_model_input.setText("qwen 2.5:7b")

        self.assertFalse(page.ai_model_input.hasAcceptableInput())
        with patch.object(self.context.config_store, "save") as save:
            page.save_configuration()

        save.assert_not_called()
        self.assertEqual(self.context.config_store.load().ai_model, "")
        self.assertIn("identificador del modelo", page.config_status_label.text().casefold())

    def test_settings_page_surfaces_configuration_persistence_errors(self):
        page = self.window.pages["settings"]
        self._wait_for_backup_task(page)
        page.backup_interval_input.setValue(8)

        with patch.object(
            self.context.config_store,
            "save",
            side_effect=sqlite3.OperationalError("database is locked"),
        ):
            page.save_configuration()

        self.assertIn("No se pudo guardar", page.config_status_label.text())
        self.assertNotIn("Configuración guardada", page.config_status_label.text())

    def test_settings_page_does_not_expose_persistence_exception_details(self):
        page = self.window.pages["settings"]
        self._wait_for_backup_task(page)
        marker = "PRIVATE_PATH_C_Users_analyst_database_sqlite3"
        page.backup_interval_input.setValue(8)

        with self.assertLogs("ui.pages.backups_page", level="WARNING") as captured:
            with patch.object(
                self.context.config_store,
                "save",
                side_effect=sqlite3.OperationalError(
                    f"database is locked: {marker}"
                ),
            ):
                page.save_configuration()

        self.assertNotIn(marker, page.config_status_label.text())
        self.assertIn("No se pudo guardar", page.config_status_label.text())
        self.assertNotIn(marker, "\\n".join(captured.output))

    def test_backup_task_does_not_expose_exception_details(self):
        marker = "PRIVATE_PATH_C_Users_analyst_database_sqlite3"
        task = _BackupTask(
            "create",
            lambda: (_ for _ in ()).throw(OSError(f"cannot access {marker}")),
        )
        failures = []
        task.failed.connect(
            lambda operation, message: failures.append((operation, message))
        )

        with self.assertLogs("ui.pages.backups_page", level="WARNING") as captured:
            task.run()

        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0][0], "create")
        self.assertNotIn(marker, failures[0][1])
        self.assertNotIn(marker, "\\n".join(captured.output))
        self.assertIn("No se pudo", failures[0][1])

    def test_backup_task_sanitizes_unexpected_exception_details(self):
        marker = "PRIVATE_TOKEN_or_internal_stack_detail"
        task = _BackupTask(
            "restore",
            lambda: (_ for _ in ()).throw(RuntimeError(marker)),
        )
        failures = []
        task.failed.connect(
            lambda operation, message: failures.append((operation, message))
        )

        with self.assertLogs("ui.pages.backups_page", level="ERROR") as captured:
            task.run()

        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0][0], "restore")
        self.assertNotIn(marker, failures[0][1])
        self.assertNotIn(marker, "\\n".join(captured.output))
        self.assertIn("error inesperado", failures[0][1].lower())

    def test_settings_page_displays_corrupt_backup_and_disables_restoration(self):
        backup = self.context.backup_service.create_backup(reason="manual")
        with zipfile.ZipFile(backup.path, "a") as archive:
            archive.writestr("data/reports/injected.pdf", b"contenido agregado")

        page = self.window.pages["settings"]
        self._wait_for_backup_task(page)
        page.refresh()
        self._wait_for_backup_task(page)

        self.assertEqual(page.backup_table.rowCount(), 2)
        self.assertIn(
            "No íntegro",
            {page.backup_table.item(row, 3).text() for row in range(2)},
        )
        self.assertTrue(page.verify_button.isEnabled())
        invalid_row = next(
            row
            for row in range(2)
            if page.backup_table.item(row, 3).text() == "No íntegro"
        )
        page.backup_table.selectRow(invalid_row)
        self.assertFalse(page.restore_button.isEnabled())
        integrity_tooltip = page.backup_table.item(invalid_row, 3).toolTip()
        self.assertEqual(
            integrity_tooltip,
            "El archivo no superó la verificación de integridad.",
        )

    @staticmethod
    def _wait_for_backup_task(page):
        deadline = time.monotonic() + 10
        while True:
            QApplication.processEvents()
            if time.monotonic() >= deadline:
                raise AssertionError(
                    "La operación de respaldos excedió el tiempo esperado."
                )
            if (
                page._task is None
                and not page._startup_backup_check_pending
            ):
                break
            QTest.qWait(10)
        QApplication.processEvents()


if __name__ == "__main__":
    unittest.main()


class GuidedWorkflowTests(unittest.TestCase):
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
        self.window.show()
        QApplication.processEvents()

    def test_primary_experience_is_one_guided_window_without_module_sidebar(self):
        self.assertEqual(self.window.current_page, "projects")
        self.assertTrue(self.window.sidebar.isHidden())
        self.assertTrue(self.window.context_panel.isHidden())
        self.assertTrue(self.window.project_summary.isHidden())
        self.assertTrue(self.window.workflow_footer.isVisible())
        self.assertEqual(self.window.workflow_progress.maximum(), 4)
        self.assertEqual(self.window.workflow_progress.value(), 1)
        self.assertEqual(self.window.page_title.text(), "Comenzar")
        self.assertTrue(self.window.pages["projects"].create_button.isHidden())
        self.assertTrue(self.window.pages["data"].prepare_button.isHidden())

    def test_more_menu_contains_only_secondary_destinations(self):
        actions = [
            action.text() for action in self.window.more_menu.actions()
            if not action.isSeparator()
        ]
        self.assertEqual(
            actions,
            ["Historial", "Configuración", "Volver al trabajo"],
        )

    def test_continue_creates_the_analysis_container_and_advances(self):
        page = self.window.pages["projects"]
        page.name_input.setText("Cierre financiero mensual")
        self.window._update_workflow_controls()
        self.assertTrue(self.window.continue_button.isEnabled())
        self.window._continue_workflow()
        self.assertEqual(self.window.current_page, "data")
        self.assertEqual(self.window.current_project.name, "Cierre financiero mensual")

    def test_back_returns_to_previous_stage_without_losing_project(self):
        project = self.context.projects.create_project("Cartera mensual")
        self.window._on_project_selected(project)
        self.window.navigate("data")
        self.window._go_back()
        self.assertEqual(self.window.current_page, "projects")
        self.assertEqual(self.window.current_project.id, project.id)

    def test_data_stage_requires_a_source_before_enabling_continue(self):
        project = self.context.projects.create_project("Cartera mensual")
        self.window._on_project_selected(project)
        self.window.navigate("data")
        self.assertFalse(self.window.continue_button.isEnabled())
        source_path = Path(self.temp_dir.name) / "cartera.csv"
        source_path.write_text("Estado,Importe\\nPagadas,100\\n", encoding="utf-8")
        self.window.pages["data"].import_source_file(source_path)
        self.assertTrue(self.window.continue_button.isEnabled())
        self.assertEqual(self.window.continue_button.text(), "Revisar información")
