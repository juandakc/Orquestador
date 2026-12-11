import tempfile
import unittest
from pathlib import Path

from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from core.platform.runtime_config import RuntimeConfig
from core.ingestion.preparation import DatasetPreparationService


class ApplicationContextTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.paths = AppPaths(Path(self.temp_dir.name) / "orquestador")

    def test_bootstrap_builds_one_shared_local_runtime(self):
        context = ApplicationContext.initialize(self.paths)

        self.assertIs(context.projects.database, context.database)
        self.assertIs(context.source_files.database, context.database)
        self.assertIs(context.config_store.database, context.database)
        self.assertIsInstance(context.dataset_preparation, DatasetPreparationService)
        self.assertEqual(context.config, RuntimeConfig())
        self.assertEqual(context.database.schema_version, 3)
        self.assertTrue(self.paths.projects_dir.is_dir())
        self.assertTrue(self.paths.backups_dir.is_dir())
        self.assertTrue(self.paths.logs_dir.is_dir())

    def test_bootstrap_loads_persisted_configuration(self):
        first = ApplicationContext.initialize(self.paths)
        configured = RuntimeConfig(backup_retention_days=120)
        first.config_store.save(configured)

        restarted = ApplicationContext.initialize(self.paths)

        self.assertEqual(restarted.config, configured)


if __name__ == "__main__":
    unittest.main()
