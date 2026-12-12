import tempfile
import unittest
from pathlib import Path

from core.analytics.engine import AnalysisEngine
from core.analytics.workflow import AnalysisWorkflow
from core.business_intelligence.engine import BusinessIntelligenceEngine
from core.branding.service import BrandingService
from core.reporting.generator import ReportGenerator
from core.audit.engine import AuditEngine
from core.ai import AIGateway
from core.ai.analysis_planner import AIAnalysisPlanner
from core.ingestion.preparation import DatasetPreparationService
from core.platform.application import ApplicationContext
from core.platform.backups import BackupService
from core.platform.paths import AppPaths
from core.platform.runtime_config import RuntimeConfig


class ApplicationContextTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.paths = AppPaths(Path(self.temp_dir.name) / "orquestador")

    def test_bootstrap_builds_one_shared_local_runtime(self):
        context = ApplicationContext.initialize(self.paths)

        self.assertIs(context.projects.database, context.database)
        self.assertIs(context.source_files.database, context.database)
        self.assertIs(context.workflow_drafts.database, context.database)
        self.assertIs(context.config_store.database, context.database)
        self.assertIsInstance(context.dataset_preparation, DatasetPreparationService)
        self.assertIsInstance(context.analytics_engine, AnalysisEngine)
        self.assertIsInstance(context.audit_engine, AuditEngine)
        self.assertIsInstance(context.analysis_workflow, AnalysisWorkflow)
        self.assertIsInstance(context.business_intelligence, BusinessIntelligenceEngine)
        self.assertIsInstance(context.branding_service, BrandingService)
        self.assertIsInstance(context.report_generator, ReportGenerator)
        self.assertIsInstance(context.backup_service, BackupService)
        self.assertIsInstance(context.ai_gateway, AIGateway)
        self.assertIsInstance(context.ai_analysis_planner, AIAnalysisPlanner)
        self.assertIs(context.ai_analysis_planner._gateway, context.ai_gateway)
        self.assertEqual(context.report_generator.output_root, self.paths.reports_dir)
        self.assertEqual(context.config, RuntimeConfig())
        self.assertEqual(context.database.schema_version, 5)
        self.assertTrue(self.paths.projects_dir.is_dir())
        self.assertTrue(self.paths.backups_dir.is_dir())
        self.assertTrue(self.paths.logs_dir.is_dir())

    def test_registered_source_file_is_prepared_from_managed_copy_with_hash_verification(self):
        context = ApplicationContext.initialize(self.paths)
        project = context.projects.create_project("Análisis financiero")
        original = self.paths.root.parent / "ventas.csv"
        original.write_text(
            "Fecha,Importe\n2026-01-01,150000\n",
            encoding="utf-8",
        )
        source_file = context.source_files.register_source_file(project.id, original)

        inspection = context.prepare_source_file(source_file.id)
        prepared = context.prepare_source_file(
            source_file.id,
            selected_sheet_name="ventas",
            header_row_number=1,
        )

        self.assertEqual(inspection.source_sha256, source_file.sha256)
        self.assertEqual(inspection.status.value, "selection_required")
        self.assertEqual(prepared.dataset.source_name, "ventas.csv")
        self.assertEqual(prepared.dataset.rows[0].values, ("2026-01-01", "150000"))
        self.assertEqual(original.read_text(encoding="utf-8"), "Fecha,Importe\n2026-01-01,150000\n")

    def test_registered_source_file_tampering_is_detected_before_preparation(self):
        context = ApplicationContext.initialize(self.paths)
        project = context.projects.create_project("Integridad")
        original = self.paths.root.parent / "origen.csv"
        original.write_text("Cuenta,Saldo\nCaja,100\n", encoding="utf-8")
        source_file = context.source_files.register_source_file(project.id, original)
        managed_copy = context.source_files.path_for(source_file)
        managed_copy.write_text("Cuenta,Saldo\nCaja,999\n", encoding="utf-8")

        with self.assertRaises(ValueError):
            context.prepare_source_file(source_file.id)

    def test_bootstrap_loads_persisted_configuration(self):
        first = ApplicationContext.initialize(self.paths)
        configured = RuntimeConfig(backup_retention_days=120)
        first.config_store.save(configured)

        restarted = ApplicationContext.initialize(self.paths)

        self.assertEqual(restarted.config, configured)


if __name__ == "__main__":
    unittest.main()
