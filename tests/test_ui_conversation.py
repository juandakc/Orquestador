import os
import sqlite3
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from core.ai.analysis_planner import AIAnalysisPlan
from core.analytics.models import MetricDefinition, MetricOperation
from core.ingestion.semantic_mapping import ColumnMapping
from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from ui.main_window import MainWindow


class ConversationWindowTests(unittest.TestCase):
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
        self.addCleanup(self._close_window)
        self._wait_for_background_tasks()

    def _wait_for_background_tasks(self):
        page = self.window.pages["settings"]
        deadline = time.monotonic() + 10
        while page.operation_in_progress or page.models_in_progress:
            if time.monotonic() >= deadline:
                self.fail("La operación de configuración excedió el tiempo esperado.")
            QApplication.processEvents()
            QTest.qWait(10)

    def _close_window(self):
        self._wait_for_background_tasks()
        self.window.close()

    def test_chat_is_primary_and_conversations_are_available_under_more(self):
        self.assertTrue(self.window._chat_mode)
        self.assertIs(
            self.window.page_stack.currentWidget(),
            self.window.pages["chat"],
        )
        self.assertTrue(self.window.progress_label.isHidden())
        self.assertEqual(
            {action.text() for action in self.window.more_menu.actions()},
            {
                "Conversaciones recientes",
                "Historial de análisis",
                "Configuración",
            },
        )

    def test_text_only_message_is_saved_and_requests_a_source_file(self):
        chat = self.window.pages["chat"]
        chat.prompt_input.setPlainText("¿Qué análisis puedes realizar?")
        chat.send_button.click()

        conversation = self.context.conversations.list_conversations()[0]
        messages = self.context.conversations.list_messages(conversation.id)

        self.assertEqual([message.role for message in messages], ["user", "assistant"])
        self.assertIn("adjunta un archivo", messages[1].content)
        self.assertTrue(self.window._active_conversation_id)
        self.assertEqual(chat.prompt_input.toPlainText(), "")

    def test_attached_file_creates_internal_project_and_persists_source_reference(self):
        source = Path(self.temp_dir.name) / "ventas.csv"
        source.write_text(
            "Fecha,Producto,Ventas\n2026-01-01,Café,120\n",
            encoding="utf-8",
        )
        chat = self.window.pages["chat"]
        self.assertTrue(chat.set_attachment(source))
        chat.prompt_input.setPlainText("Analiza las ventas y explica los hallazgos.")
        plan_starts = []

        with patch.object(
            self.window,
            "_start_conversation_plan",
            side_effect=plan_starts.append,
        ):
            chat.send_button.click()
            QApplication.processEvents()

        conversation = self.context.conversations.get_conversation(
            self.window._active_conversation_id
        )
        messages = self.context.conversations.list_messages(conversation.id)
        self.assertIsNotNone(self.window.current_project)
        self.assertEqual(conversation.project_id, self.window.current_project.id)
        self.assertEqual(
            messages[0].source_file_id,
            self.window.current_source_file.id,
        )
        self.assertEqual(messages[0].content, "Analiza las ventas y explica los hallazgos.")
        self.assertIn(
            self.window._conversation_operation["stage"],
            {"review", "planning"},
        )
        if self.window._conversation_operation["stage"] == "planning":
            self.assertEqual(len(plan_starts), 1)
        self.window._set_chat_busy(False)

    def test_plan_must_be_explicitly_approved_before_analysis(self):
        self.window._on_conversation_message_submitted("Analiza el archivo.", None)
        conversation_id = self.window._active_conversation_id
        assistant = self.context.conversations.add_message(
            conversation_id,
            "assistant",
            "Plan listo.",
            status="processing",
        )
        self.window.pages["chat"].add_message(assistant)
        self.window._conversation_operation = {
            "assistant_message_id": assistant.id,
            "conversation_id": conversation_id,
            "generation": 1,
            "stage": "planning",
        }
        analysis = self.window.pages["analysis"]
        analysis.plan_preview.setPlainText("Indicador: suma de ventas")
        plan = SimpleNamespace(
            is_executable=True,
            clarification_questions=(),
            blocking_capabilities=(),
        )

        self.window._on_plan_ready(plan)

        saved = self.context.conversations.get_message(assistant.id)
        self.assertEqual(
            self.window._conversation_operation["stage"],
            "awaiting_plan_approval",
        )
        self.assertIn("El motor no ejecutará", saved.content)

        with patch.object(analysis, "approve_ai_plan_async", return_value=object()) as approve:
            self.window._on_conversation_action(assistant.id, "approve_plan")

        approve.assert_called_once_with()
        self.assertEqual(self.window._conversation_operation["stage"], "analysis")
        self.assertFalse(self.window.pages["chat"].send_button.isEnabled())
        self.window._set_chat_busy(False)

    def test_approved_plan_runs_deterministic_analysis_and_independent_audit(self):
        project = self.context.projects.create_project("Ventas")
        source = Path(self.temp_dir.name) / "ventas.csv"
        source.write_text(
            "Estado de pago,Importe\nPagadas,100\nPor Pagar,50\n",
            encoding="utf-8",
        )
        source_file = self.context.source_files.register_source_file(project.id, source)
        preparation = self.context.prepare_source_file(
            source_file.id,
            selected_sheet_name="ventas",
            header_row_number=1,
            column_mappings=(
                ColumnMapping(
                    "column_0001",
                    "payment_status",
                    "payment_status",
                    "dimension",
                    True,
                ),
                ColumnMapping(
                    "column_0002",
                    "amount",
                    "currency",
                    "measure",
                    True,
                    currency="COP",
                ),
            ),
        )
        self.window._on_project_selected(project)
        self.window._on_source_file_selected(source_file)
        self.window.pages["analysis"].set_preparation(preparation)
        conversation = self.context.conversations.create_conversation(
            project_id=project.id,
        )
        self.window._active_conversation_id = conversation.id
        self.context.conversations.add_message(
            conversation.id,
            "user",
            "Suma los importes por estado e informa los resultados.",
            source_file_id=source_file.id,
        )
        assistant = self.context.conversations.add_message(
            conversation.id,
            "assistant",
            "Plan listo.",
            status="processing",
            source_file_id=source_file.id,
        )
        self.window.pages["chat"].add_message(assistant)
        self.window._conversation_operation = {
            "assistant_message_id": assistant.id,
            "conversation_id": conversation.id,
            "generation": 1,
            "source_file_id": source_file.id,
            "request_text": "Suma los importes por estado.",
            "latest_request": "Suma los importes por estado.",
            "wants_report": False,
            "history_persisted": False,
            "stage": "awaiting_plan_approval",
        }
        analysis = self.window.pages["analysis"]
        analysis.ai_plan = AIAnalysisPlan(
            source_id="current_dataset",
            selected_column_ids=("column_0001", "column_0002"),
            dimensions=("column_0001",),
            indicators=(
                MetricDefinition(
                    "total_amount",
                    "Total importe",
                    MetricOperation.SUM,
                    "column_0002",
                ),
            ),
            filters=(),
            include_grand_total=True,
            periods=(),
            comparisons=(),
            visualizations=(),
            report_structure=(
                "title",
                "analysis_summary",
                "verified_results",
                "limitations",
                "audit_evidence",
                "source_lineage",
            ),
            assumptions=(),
            clarification_questions=(),
        )

        self.window._on_conversation_action(assistant.id, "approve_plan")

        deadline = time.monotonic() + 10
        while (
            analysis.analysis_in_progress
            or self.window._conversation_operation["stage"] == "analysis"
        ):
            if time.monotonic() >= deadline:
                self.fail("El cálculo determinista y la auditoría excedieron el tiempo esperado.")
            QApplication.processEvents()
            QTest.qWait(10)

        self.assertTrue(self.window.current_workflow_result.reportable)
        self.assertIsNotNone(self.window.current_analysis_run_id)
        self.assertTrue(
            self.window._conversation_operation["history_persisted"]
        )
        saved = self.context.conversations.get_message(assistant.id)
        self.assertEqual(saved.status, "complete")
        self.assertEqual(saved.analysis_run_id, self.window.current_analysis_run_id)
        self.assertIn("Hechos verificados", saved.content)

        self.window._on_conversation_action(assistant.id, "generate_report")
        reports = self.window.pages["reports"]
        self.assertEqual(
            self.window._conversation_operation["stage"],
            "review_report",
        )
        self.assertIsNotNone(reports.preview)

        def mark_preview_opened():
            reports.preview_opened = True
            return True

        with patch.object(reports, "open_preview", side_effect=mark_preview_opened):
            self.window._on_conversation_action(assistant.id, "open_preview")
        self.window._on_conversation_action(assistant.id, "approve_report")

        finalized = self.context.conversations.get_message(assistant.id)
        self.assertEqual(self.window._conversation_operation["stage"], "completed")
        self.assertEqual(finalized.status, "complete")
        self.assertEqual(finalized.analysis_run_id, self.window.current_analysis_run_id)
        self.assertIsNotNone(finalized.report_artifact_id)
        report_path = self.context.work_history.verify_report_path(
            finalized.report_artifact_id
        )
        self.assertTrue(report_path.is_file())
        self.window._set_chat_busy(False)

    def test_failed_or_missing_audit_never_offers_report_generation(self):
        self.window._on_conversation_message_submitted("Analiza el archivo.", None)
        conversation_id = self.window._active_conversation_id
        assistant = self.context.conversations.add_message(
            conversation_id,
            "assistant",
            "Analizando.",
            status="processing",
        )
        self.window.pages["chat"].add_message(assistant)
        self.window._conversation_operation = {
            "assistant_message_id": assistant.id,
            "conversation_id": conversation_id,
            "generation": 1,
            "stage": "analysis",
        }
        failed_result = SimpleNamespace(
            reportable=False,
            audit_report=SimpleNamespace(
                findings=(SimpleNamespace(message="La auditoría no pasó."),)
            ),
            warnings=(),
        )

        self.window._on_analysis_completed(failed_result)

        saved = self.context.conversations.get_message(assistant.id)
        self.assertEqual(saved.status, "failed")
        self.assertNotEqual(
            self.window._conversation_operation["stage"],
            "review_report",
        )
        card = self.window.pages["chat"]._cards[assistant.id]
        self.assertEqual(card.actions_layout.count(), 1)

    def test_audited_results_without_history_are_not_reported_as_traceable(self):
        self.window._on_conversation_message_submitted("Analiza el archivo.", None)
        conversation_id = self.window._active_conversation_id
        assistant = self.context.conversations.add_message(
            conversation_id,
            "assistant",
            "Calculando.",
            status="processing",
        )
        self.window.pages["chat"].add_message(assistant)
        self.window._conversation_operation = {
            "assistant_message_id": assistant.id,
            "conversation_id": conversation_id,
            "generation": 1,
            "history_persisted": False,
            "stage": "analysis",
        }

        self.window._present_conversation_results(
            SimpleNamespace(reportable=True)
        )

        saved = self.context.conversations.get_message(assistant.id)
        self.assertEqual(saved.status, "failed")
        self.assertIn("no pude guardar su ejecución", saved.content.casefold())
        self.assertEqual(self.window._conversation_operation["stage"], "failed")
        self.assertEqual(
            self.window.pages["chat"]._cards[assistant.id].actions_layout.count(),
            1,
        )

    def test_async_plan_failure_unblocks_chat_and_offers_configuration(self):
        self.window._on_conversation_message_submitted("Analiza el archivo.", None)
        conversation_id = self.window._active_conversation_id
        assistant = self.context.conversations.add_message(
            conversation_id,
            "assistant",
            "Preparando el plan.",
            status="processing",
        )
        self.window.pages["chat"].add_message(assistant)
        self.window._conversation_operation = {
            "assistant_message_id": assistant.id,
            "conversation_id": conversation_id,
            "generation": 1,
            "stage": "planning",
        }
        self.window._set_chat_busy(True)

        self.window.pages["analysis"].plan_failed.emit("Ollama no está configurado.")

        saved = self.context.conversations.get_message(assistant.id)
        self.assertEqual(saved.status, "failed")
        self.assertEqual(self.window._conversation_operation["stage"], "failed")
        self.assertTrue(self.window.pages["chat"].send_button.isEnabled())
        self.assertIn(
            "Ollama no está configurado",
            saved.content,
        )
        self.assertTrue(
            any(
                button.text() == "Abrir configuración"
                for button in self.window.pages["chat"]._cards[
                    assistant.id
                ].findChildren(QPushButton)
            )
        )

    def test_chat_report_requires_preview_before_final_approval(self):
        self.window._on_conversation_message_submitted("Genera un informe.", None)
        conversation_id = self.window._active_conversation_id
        assistant = self.context.conversations.add_message(
            conversation_id,
            "assistant",
            "Resultados verificados.",
            status="processing",
        )
        self.window.pages["chat"].add_message(assistant)
        self.window.current_workflow_result = SimpleNamespace(reportable=True)
        self.window.current_analysis_run_id = "saved-run"
        operation = {
            "assistant_message_id": assistant.id,
            "conversation_id": conversation_id,
            "generation": 1,
            "latest_request": "Genera un informe.",
            "history_persisted": True,
            "stage": "completed",
        }
        self.window._conversation_operation = operation
        reports = self.window.pages["reports"]
        reports.business_result = object()

        with patch.object(reports, "generate_preview", return_value=object()):
            self.window._prepare_conversation_report(operation)

        self.assertEqual(operation["stage"], "review_report")
        with patch.object(reports, "finalize_report") as finalize:
            self.window._on_conversation_action(assistant.id, "approve_report")
        finalize.assert_not_called()
        self.assertIn("Abre primero", self.window.pages["chat"].status_label.text())

        def open_preview():
            reports.preview_opened = True
            return True

        with patch.object(reports, "open_preview", side_effect=open_preview):
            self.window._on_conversation_action(assistant.id, "open_preview")
        with patch.object(reports, "finalize_report", return_value=None) as finalize:
            self.window._on_conversation_action(assistant.id, "approve_report")
        finalize.assert_called_once_with()

    def test_loading_conversation_restores_its_file_reference(self):
        project = self.context.projects.create_project("Ventas")
        source = Path(self.temp_dir.name) / "ventas.csv"
        source.write_text("Zona,Ingresos\nNorte,120\n", encoding="utf-8")
        source_file = self.context.source_files.register_source_file(project.id, source)
        conversation = self.context.conversations.create_conversation(
            project_id=project.id,
        )
        message = self.context.conversations.add_message(
            conversation.id,
            "user",
            "Analiza los ingresos por zona.",
            source_file_id=source_file.id,
        )

        self.assertTrue(self.window._load_conversation(conversation.id))

        self.assertEqual(self.window.current_project.id, project.id)
        self.assertEqual(self.window.current_source_file.id, source_file.id)
        self.assertIn(message.id, self.window.pages["chat"]._cards)
        self.assertIn(
            source_file.original_name,
            self.window.pages["chat"]._cards[message.id].attachment_label.text(),
        )

    def test_start_new_work_preserves_conversation_when_draft_cleanup_fails(self):
        self.window._on_conversation_message_submitted("Pregunta guardada.", None)
        conversation_id = self.window._active_conversation_id

        with patch.object(
            self.context.workflow_drafts,
            "clear",
            side_effect=sqlite3.OperationalError("database is locked"),
        ):
            self.assertFalse(self.window._start_new_work())

        self.assertEqual(self.window._active_conversation_id, conversation_id)
        self.assertIn(
            "no se pudo limpiar",
            self.window.pages["chat"].status_label.text().casefold(),
        )

    def test_saved_local_model_updates_chat_provider_status(self):
        current = self.context.config_store.load()
        self.context.config_store.save(
            replace(current, local_ai_enabled=True)
        )
        settings = self.window.pages["settings"]
        settings.ai_model_input.setText("qwen2.5:7b")

        settings.save_configuration()

        self.assertIn("Ollama", self.window.pages["chat"].status_label.text())
        self.assertIn("qwen2.5:7b", self.window.pages["chat"].status_label.text())


if __name__ == "__main__":
    unittest.main()
