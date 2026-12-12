import hashlib
import json
import os
import os
import tempfile
import unittest
import zipfile
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from core.platform.application import ApplicationContext
from core.platform.backups import (
    BackupApprovalRequiredError,
    BackupIntegrityError,
    BackupRestoreError,
    BackupService,
    BackupValidationError,
)
from core.platform.paths import AppPaths


class BackupServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.paths = AppPaths(Path(self.temp_dir.name) / "orquestador")
        self.context = ApplicationContext.initialize(self.paths)
        self.project = self.context.projects.create_project("Respaldo")
        self.source = Path(self.temp_dir.name) / "ventas.csv"
        self.source.write_text("Estado,Valor\nPagadas,100\n", encoding="utf-8")
        self.source_file = self.context.source_files.register_source_file(
            self.project.id,
            self.source,
        )
        self.report = self.paths.reports_dir / "informe.pdf"
        self.report.write_bytes(b"Informe de prueba")
        self.service = BackupService(
            self.paths,
            self.context.database,
            self.context.config_store,
        )

    def test_manual_backup_contains_database_managed_files_and_verifies(self):
        backup = self.service.create_backup(reason="manual")
        verification = self.service.verify_backup(backup.path)

        self.assertTrue(verification.valid)
        self.assertEqual(verification.backup.backup_id, backup.backup_id)
        self.assertEqual(
            verification.backup.schema_version,
            self.context.database.schema_version,
        )
        self.assertEqual(
            self.service.list_backups()[0].sha256,
            backup.sha256,
        )
        self.assertGreater(backup.size_bytes, 0)

    def test_backup_rejects_source_file_changed_after_registration(self):
        self.context.source_files.path_for(self.source_file).write_bytes(b"archivo alterado")

        with self.assertRaises(BackupIntegrityError):
            self.service.create_backup(reason="manual")

    def test_backup_rejects_symlinked_managed_files(self):
        outside = Path(self.temp_dir.name) / "outside.txt"
        outside.write_text("no debe entrar", encoding="utf-8")
        link = self.paths.project_originals(self.project.id) / "outside-link.txt"
        try:
            link.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"El entorno no permite crear enlaces simbólicos: {exc}")

        with self.assertRaises(BackupValidationError):
            self.service.create_backup(reason="manual")

    def test_backup_detects_archive_tampering_and_extra_members(self):
        backup = self.service.create_backup(reason="manual")
        with zipfile.ZipFile(backup.path, "a") as archive:
            archive.writestr("data/reports/injected.pdf", b"contenido agregado")

        with self.assertRaises(BackupIntegrityError):
            self.service.verify_backup(backup.path)

    def test_backup_rejects_duplicate_zip_members(self):
        backup = self.service.create_backup(reason="manual")
        with zipfile.ZipFile(backup.path, "a") as archive:
            archive.writestr("data/reports/informe.pdf", b"entrada duplicada")

        with self.assertRaisesRegex(BackupIntegrityError, "duplicadas"):
            self.service.verify_backup(backup.path)

    def test_backup_listing_keeps_corrupt_archives_visible_with_integrity_status(self):
        backup = self.service.create_backup(reason="manual")
        with zipfile.ZipFile(backup.path, "a") as archive:
            archive.writestr("data/reports/injected.pdf", b"contenido agregado")

        [listing] = self.service.list_backup_entries()

        self.assertEqual(listing.path, backup.path)
        self.assertFalse(listing.valid)
        self.assertEqual(listing.size_bytes, backup.path.stat().st_size)
        self.assertIsNotNone(listing.created_at)
        self.assertIn("no coincide", listing.integrity_error)

    def test_backup_rejects_zip_slip_paths_before_extraction(self):
        malicious = self.paths.backups_dir / (
            "orquestador-backup-20261210T120000Z-00000000-0000-0000-0000-000000000000.zip"
        )
        manifest = {
            "format_version": 1,
            "backup_id": "00000000-0000-0000-0000-000000000000",
            "created_at": "2026-12-10T12:00:00+00:00",
            "reason": "manual",
            "database_schema_version": 4,
            "files": [
                {
                    "path": "../escape.txt",
                    "size_bytes": 4,
                    "sha256": hashlib.sha256(b"evil").hexdigest(),
                }
            ],
        }
        with zipfile.ZipFile(malicious, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr("../escape.txt", b"evil")

        with self.assertRaises(BackupIntegrityError):
            self.service.verify_backup(malicious)
        self.assertFalse((self.paths.root.parent / "escape.txt").exists())

    def test_restore_requires_approval_and_preserves_current_state_on_refusal(self):
        backup = self.service.create_backup(reason="manual")
        second = self.context.projects.create_project("No borrar")
        with self.assertRaises(BackupApprovalRequiredError):
            self.service.restore_backup(backup.path, approved=False)

        self.assertEqual(
            {project.id for project in self.context.projects.list_projects()},
            {self.project.id, second.id},
        )

    def test_restore_recovers_database_and_managed_files_after_safety_backup(self):
        original_bytes = self.context.source_files.path_for(self.source_file).read_bytes()
        backup = self.service.create_backup(reason="manual")
        self.context.projects.create_project("Posterior al respaldo")
        extra_report = self.paths.reports_dir / "posterior.pdf"
        extra_report.write_bytes(b"posterior")

        result = self.service.restore_backup(backup.path, approved=True)

        self.assertEqual(result.restored_backup.backup_id, backup.backup_id)
        self.assertEqual(result.safety_backup.reason, "pre_restore")
        self.assertEqual(
            {project.name for project in self.context.projects.list_projects()},
            {"Respaldo"},
        )
        restored_source = self.context.source_files.get_source_file(self.source_file.id)
        self.assertEqual(
            self.context.source_files.path_for(restored_source).read_bytes(),
            original_bytes,
        )
        self.assertFalse(extra_report.exists())
        self.assertTrue(result.safety_backup.path.is_file())
        self.assertEqual(self.context.database.schema_version, 5)

    def test_restore_rolls_back_when_installing_managed_files_fails(self):
        backup = self.service.create_backup(reason="manual")
        self.context.projects.create_project("Estado actual")
        current_report = self.paths.reports_dir / "actual.pdf"
        current_report.write_bytes(b"estado actual")
        current_project_names = {
            project.name for project in self.context.projects.list_projects()
        }
        replace = os.replace
        failed_once = False

        def fail_projects_install(source, target):
            nonlocal failed_once
            if (
                not failed_once
                and Path(source).name == "projects"
                and Path(source).parent.name == "data"
                and Path(target) == self.paths.projects_dir
            ):
                failed_once = True
                raise OSError("fallo simulado al instalar proyectos")
            return replace(source, target)

        with patch(
            "core.platform.backups.os.replace",
            side_effect=fail_projects_install,
        ):
            with self.assertRaises(BackupRestoreError):
                self.service.restore_backup(backup.path, approved=True)

        self.assertTrue(failed_once)
        self.assertEqual(
            {project.name for project in self.context.projects.list_projects()},
            current_project_names,
        )
        self.assertEqual(current_report.read_bytes(), b"estado actual")
        self.assertTrue(
            any(record.reason == "pre_restore" for record in self.service.list_backups())
        )

    def test_restore_rejects_corrupt_backup_before_creating_safety_copy(self):
        backup = self.service.create_backup(reason="manual")
        with zipfile.ZipFile(backup.path, "a") as archive:
            archive.writestr("data/reports/extra.pdf", b"tampered")
        before = len(list(self.paths.backups_dir.glob("orquestador-backup-*.zip")))

        with self.assertRaises(BackupIntegrityError):
            self.service.restore_backup(backup.path, approved=True)

        after = len(list(self.paths.backups_dir.glob("orquestador-backup-*.zip")))
        self.assertEqual(after, before)

    def test_automatic_backups_respect_configured_interval(self):
        now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        first = self.service.create_automatic_backup_if_due(now=now)
        second = self.service.create_automatic_backup_if_due(now=now + timedelta(hours=12))
        third = self.service.create_automatic_backup_if_due(now=now + timedelta(hours=25))

        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertIsNotNone(third)
        self.assertEqual(first.reason, "automatic")
        self.assertEqual(third.reason, "automatic")

    def test_retention_removes_only_expired_verified_backups(self):
        now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        old = self.service.create_backup(
            reason="manual",
            now=now - timedelta(days=10),
            apply_retention=False,
        )
        invalid_old = self.service.create_backup(
            reason="manual",
            now=now - timedelta(days=11),
            apply_retention=False,
        )
        with zipfile.ZipFile(invalid_old.path, "a") as archive:
            archive.writestr("data/reports/injected.pdf", b"archivo invalido")
        recent = self.service.create_backup(
            reason="manual",
            now=now,
            apply_retention=False,
        )

        removed = self.service.prune_expired_backups(retention_days=7, now=now)

        self.assertEqual(removed, (old.path,))
        self.assertFalse(old.path.exists())
        self.assertTrue(invalid_old.path.exists())
        self.assertTrue(recent.path.exists())

    def test_backup_rejects_a_path_outside_managed_backup_directory(self):
        outside = Path(self.temp_dir.name) / "outside.zip"
        outside.write_bytes(b"not a backup")

        with self.assertRaises(BackupValidationError):
            self.service.verify_backup(outside)


if __name__ == "__main__":
    unittest.main()
