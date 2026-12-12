import hashlib
import tempfile
import unittest
from pathlib import Path

from core.analytics.models import AnalysisRequest, MetricDefinition, MetricOperation
from core.analytics.workflow import AnalysisWorkflow
from core.ingestion.semantic_mapping import ColumnMapping
from core.platform.application import ApplicationContext
from core.platform.conversations import ConversationNotFoundError, ConversationValidationError
from core.platform.paths import AppPaths
from core.reporting.models import ReportArtifact, ReportFormat


class ConversationServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.context = ApplicationContext.initialize(AppPaths(self.root / "app"))
        self.project = self.context.projects.create_project("Ventas")
        self.source = self.root / "ventas.csv"
        self.source.write_text("Vendedor,Total\nAna,120\n", encoding="utf-8")
        self.source_file = self.context.source_files.register_source_file(
            self.project.id,
            self.source,
        )

    def test_persists_ordered_messages_and_uses_first_request_as_title(self):
        conversation = self.context.conversations.create_conversation()
        user = self.context.conversations.add_message(
            conversation.id,
            "user",
            "Analiza las ventas por vendedor",
        )
        assistant = self.context.conversations.add_message(
            conversation.id,
            "assistant",
            "Adjunta un archivo Excel o CSV para comenzar.",
            status="processing",
        )
        completed = self.context.conversations.update_message(
            assistant.id,
            "Estoy listo para analizar la fuente.",
            status="complete",
        )

        restored = self.context.conversations.get_conversation(conversation.id)
        messages = self.context.conversations.list_messages(conversation.id)

        self.assertEqual(restored.title, "Analiza las ventas por vendedor")
        self.assertEqual([message.id for message in messages], [user.id, assistant.id])
        self.assertEqual(completed.status, "complete")
        self.assertEqual(
            self.context.conversations.list_conversations()[0].id,
            conversation.id,
        )

    def test_message_keeps_source_file_reference_with_its_project(self):
        conversation = self.context.conversations.create_conversation()
        self.context.conversations.attach_project(conversation.id, self.project.id)

        message = self.context.conversations.add_message(
            conversation.id,
            "user",
            "Compara las ventas.",
            source_file_id=self.source_file.id,
        )

        self.assertEqual(message.source_file_id, self.source_file.id)
        self.assertEqual(
            self.context.conversations.get_conversation(conversation.id).project_id,
            self.project.id,
        )

    def test_rejects_source_file_from_another_project(self):
        other_project = self.context.projects.create_project("Otro trabajo")
        other_source = self.root / "otro.csv"
        other_source.write_text("Cliente\nA\n", encoding="utf-8")
        other_file = self.context.source_files.register_source_file(
            other_project.id,
            other_source,
        )
        conversation = self.context.conversations.create_conversation(
            project_id=self.project.id,
        )

        with self.assertRaises(ConversationValidationError):
            self.context.conversations.add_message(
                conversation.id,
                "user",
                "Analiza esto.",
                source_file_id=other_file.id,
            )

    def test_rejects_message_reference_before_project_is_attached(self):
        conversation = self.context.conversations.create_conversation()

        with self.assertRaises(ConversationValidationError):
            self.context.conversations.add_message(
                conversation.id,
                "user",
                "Analiza esto.",
                source_file_id=self.source_file.id,
            )

    def test_invalid_conversation_and_message_inputs_are_rejected(self):
        conversation = self.context.conversations.create_conversation(
            project_id=self.project.id,
        )

        with self.assertRaises(ConversationValidationError):
            self.context.conversations.add_message(
                conversation.id,
                "system",
                "No persistir roles arbitrarios.",
            )
        with self.assertRaises(ConversationValidationError):
            self.context.conversations.create_conversation(title=" " * 4)
        with self.assertRaises(ConversationNotFoundError):
            self.context.conversations.list_messages("missing")

    def test_updating_assistant_message_preserves_analysis_and_report_references(self):
        preparation = self.context.prepare_source_file(
            self.source_file.id,
            selected_sheet_name="ventas",
            header_row_number=1,
            column_mappings=(
                ColumnMapping("column_0001", "seller", "identifier", "dimension", True),
                ColumnMapping(
                    "column_0002",
                    "revenue",
                    "currency",
                    "measure",
                    True,
                    currency="COP",
                ),
            ),
        )
        request = AnalysisRequest(
            group_by=("column_0001",),
            metrics=(
                MetricDefinition(
                    "total_revenue",
                    "Ingresos totales",
                    MetricOperation.SUM,
                    "column_0002",
                ),
            ),
        )
        result = AnalysisWorkflow().execute(preparation, request)
        run = self.context.work_history.record_analysis_run(
            self.project.id,
            self.source_file.id,
            result,
            request,
        )
        report_path = self.context.paths.reports_dir / "informe.pdf"
        report_path.write_bytes(b"Informe final")
        artifact = ReportArtifact(
            artifact_id="conversation-report-001",
            title="Informe de ventas",
            report_type="business_analysis",
            format=ReportFormat.PDF,
            path=report_path,
            sha256=hashlib.sha256(report_path.read_bytes()).hexdigest(),
            source_sha256=result.analysis_result.source_sha256,
            data_fingerprint="a" * 64,
            brand_profile_id="marina_vital",
            brand_version="1.0",
            draft=False,
        )
        self.context.work_history.record_report_artifact(run.id, artifact)
        conversation = self.context.conversations.create_conversation(
            project_id=self.project.id,
        )
        message = self.context.conversations.add_message(
            conversation.id,
            "assistant",
            "Informe listo.",
            analysis_run_id=run.id,
            report_artifact_id=artifact.artifact_id,
        )

        updated = self.context.conversations.update_message(
            message.id,
            "Vista previa abierta.",
            status="complete",
        )

        self.assertEqual(updated.analysis_run_id, run.id)
        self.assertEqual(updated.report_artifact_id, artifact.artifact_id)


if __name__ == "__main__":
    unittest.main()
