import tempfile
import unittest
from pathlib import Path

from core.platform.database import SQLiteDatabase
from core.platform.paths import AppPaths
from core.platform.projects import ProjectService


class ProjectPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.paths = AppPaths(Path(self.temp_dir.name) / "orquestador")

    def test_database_is_created_and_schema_is_versioned(self):
        database = SQLiteDatabase(self.paths.database_path)

        self.assertTrue(self.paths.database_path.is_file())
        self.assertEqual(database.schema_version, 3)

    def test_create_project_persists_metadata_and_managed_directories(self):
        service = ProjectService(self.paths)

        project = service.create_project(
            "  Análisis comercial  ",
            description="  Seguimiento mensual de ventas  ",
        )

        self.assertEqual(project.name, "Análisis comercial")
        self.assertEqual(project.description, "Seguimiento mensual de ventas")
        self.assertEqual(project.status, "active")
        self.assertTrue(self.paths.project_originals(project.id).is_dir())
        self.assertEqual(service.get_project(project.id), project)
        self.assertEqual(service.list_projects(), [project])

    def test_project_is_available_after_service_restarts(self):
        first_service = ProjectService(self.paths)
        created = first_service.create_project("Cartera")

        second_service = ProjectService(self.paths)

        self.assertEqual(second_service.get_project(created.id), created)

    def test_project_name_cannot_be_empty(self):
        service = ProjectService(self.paths)

        with self.assertRaises(ValueError):
            service.create_project("   ")

    def test_project_paths_reject_non_uuid_identifiers(self):
        with self.assertRaises(ValueError):
            self.paths.project_root("../outside")

    def test_managed_base_directory_cannot_be_a_symlink(self):
        outside = Path(self.temp_dir.name) / "outside"
        outside.mkdir()
        self.paths.root.mkdir(parents=True)
        try:
            self.paths.projects_dir.symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"El entorno no permite crear enlaces simbólicos: {exc}")

        with self.assertRaises(ValueError):
            self.paths.ensure_base_directories()


if __name__ == "__main__":
    unittest.main()
