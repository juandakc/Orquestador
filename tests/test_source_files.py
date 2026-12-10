import hashlib
import shutil
from dataclasses import replace
import tempfile
import unittest
from pathlib import Path

from core.platform.paths import AppPaths
from core.platform.projects import ProjectService
from core.platform.source_files import SourceFileService


class SourceFilePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.paths = AppPaths(self.root / "orquestador")
        self.projects = ProjectService(self.paths)
        self.project = self.projects.create_project("Análisis financiero")
        self.files = SourceFileService(self.paths)

    def test_import_copies_original_and_records_hash_and_size(self):
        source = self.root / "ventas enero.csv"
        original_content = b"fecha,total\n2026-01-01,125000\n"
        source.write_bytes(original_content)

        record = self.files.register_source_file(self.project.id, source)
        stored = self.files.path_for(record)

        self.assertEqual(source.read_bytes(), original_content)
        self.assertEqual(stored.read_bytes(), original_content)
        self.assertEqual(record.sha256, hashlib.sha256(original_content).hexdigest())
        self.assertEqual(record.size_bytes, len(original_content))
        self.assertEqual(record.original_name, "ventas enero.csv")
        self.assertEqual(record.version, 1)

    def test_importing_same_name_creates_a_new_version_without_overwrite(self):
        source = self.root / "cartera.xlsx"
        source.write_bytes(b"version uno")
        first = self.files.register_source_file(self.project.id, source)

        source.write_bytes(b"version dos")
        second = self.files.register_source_file(self.project.id, source)

        self.assertEqual(first.version, 1)
        self.assertEqual(second.version, 2)
        self.assertNotEqual(first.id, second.id)
        self.assertEqual(self.files.path_for(first).read_bytes(), b"version uno")
        self.assertEqual(self.files.path_for(second).read_bytes(), b"version dos")
        self.assertEqual(self.files.list_source_files(self.project.id), [second, first])

    def test_source_file_metadata_survives_service_restart(self):
        source = self.root / "balance.csv"
        source.write_text("cuenta,saldo\nCaja,100", encoding="utf-8")
        created = self.files.register_source_file(self.project.id, source)

        restarted = SourceFileService(self.paths)

        self.assertEqual(restarted.get_source_file(created.id), created)
        self.assertTrue(restarted.path_for(created).is_file())

    def test_import_rejects_unknown_project(self):
        source = self.root / "datos.csv"
        source.write_text("a,b\n1,2", encoding="utf-8")

        with self.assertRaises(LookupError):
            self.files.register_source_file("00000000-0000-0000-0000-000000000000", source)

    def test_import_rejects_missing_source_file(self):
        with self.assertRaises(FileNotFoundError):
            self.files.register_source_file(self.project.id, self.root / "no-existe.csv")

    def test_stored_filename_cannot_escape_originals_directory(self):
        source = self.root / "datos.csv"
        source.write_text("a,b\\n1,2", encoding="utf-8")
        record = self.files.register_source_file(self.project.id, source)
        forged_record = replace(record, stored_name="../outside.csv")

        with self.assertRaises(ValueError):
            self.files.path_for(forged_record)

    def test_orphaned_project_directory_does_not_authorize_file_import(self):
        unknown_id = "00000000-0000-0000-0000-000000000000"
        self.paths.project_originals(unknown_id).mkdir(parents=True)
        source = self.root / "datos.csv"
        source.write_text("a,b\\n1,2", encoding="utf-8")

        with self.assertRaises(LookupError):
            self.files.register_source_file(unknown_id, source)

    def test_import_rejects_symlinked_originals_directory(self):
        originals = self.paths.project_originals(self.project.id)
        shutil.rmtree(originals)
        outside = self.root / "outside"
        outside.mkdir()
        try:
            originals.symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"El entorno no permite crear enlaces simbólicos: {exc}")

        source = self.root / "datos.csv"
        source.write_text("a,b", encoding="utf-8")

        with self.assertRaises(ValueError):
            self.files.register_source_file(self.project.id, source)

    def test_path_for_rejects_symlinked_managed_file(self):
        source = self.root / "datos.csv"
        source.write_text("a,b", encoding="utf-8")
        record = self.files.register_source_file(self.project.id, source)
        managed_file = self.files.path_for(record)
        managed_file.unlink()
        outside = self.root / "outside.csv"
        outside.write_text("confidencial", encoding="utf-8")
        try:
            managed_file.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"El entorno no permite crear enlaces simbólicos: {exc}")

        with self.assertRaises(ValueError):
            self.files.path_for(record)

    def test_stored_filename_removes_path_separators(self):
        source = self.root / r"..\\outside.csv"
        source.write_text("a,b\\n1,2", encoding="utf-8")

        record = self.files.register_source_file(self.project.id, source)

        self.assertNotIn("/", record.stored_name)
        self.assertNotIn(chr(92), record.stored_name)
        self.assertEqual(self.files.path_for(record).parent, self.paths.project_originals(self.project.id))


if __name__ == "__main__":
    unittest.main()
