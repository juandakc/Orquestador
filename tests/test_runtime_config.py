import json
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from core.platform.database import SQLiteDatabase
from core.platform.paths import AppPaths
from core.platform.runtime_config import ConfigCorruptionError, RuntimeConfig, RuntimeConfigStore


class RuntimeConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.paths = AppPaths(Path(self.temp_dir.name) / "orquestador")
        self.store = RuntimeConfigStore(self.paths)

    def test_defaults_match_approved_privacy_and_operation_policies(self):
        config = self.store.load()

        self.assertTrue(config.local_ai_enabled)
        self.assertFalse(config.external_ai_enabled)
        self.assertTrue(config.require_external_approval_per_operation)
        self.assertTrue(config.logs_local_only)
        self.assertTrue(config.updates_manual)
        self.assertEqual(config.storage_mode, "managed")
        self.assertEqual(config.database_mode, "single")
        self.assertEqual(config.branding_profile, "marina_vital")

    def test_configuration_is_persisted_and_restored(self):
        expected = replace(
            RuntimeConfig(),
            external_ai_enabled=True,
            backup_retention_days=180,
            branding_profile="marina_vital",
        )

        self.store.save(expected)
        restored = RuntimeConfigStore(self.paths).load()

        self.assertEqual(restored, expected)

    def test_external_provider_cannot_be_enabled_without_per_operation_approval(self):
        with self.assertRaises(ValueError):
            RuntimeConfig(
                external_ai_enabled=True,
                require_external_approval_per_operation=False,
            )

    def test_configuration_cannot_enable_external_logging_or_automatic_updates(self):
        with self.assertRaises(ValueError):
            RuntimeConfig(logs_local_only=False)
        with self.assertRaises(ValueError):
            RuntimeConfig(updates_manual=False)

    def test_storage_and_database_modes_are_fixed_to_approved_v1_modes(self):
        with self.assertRaises(ValueError):
            RuntimeConfig(storage_mode="unmanaged")
        with self.assertRaises(ValueError):
            RuntimeConfig(database_mode="multi")

    def test_approved_backup_modes_cannot_be_disabled(self):
        with self.assertRaises(ValueError):
            RuntimeConfig(backup_auto_enabled=False)
        with self.assertRaises(ValueError):
            RuntimeConfig(backup_manual_enabled=False)
        with self.assertRaises(ValueError):
            RuntimeConfig(require_external_approval_per_operation=False)

    def test_backup_retention_must_be_within_supported_bounds(self):
        with self.assertRaises(ValueError):
            RuntimeConfig(backup_retention_days=0)
        with self.assertRaises(ValueError):
            RuntimeConfig(backup_retention_days=4000)

    def test_database_schema_migrates_to_runtime_configuration(self):
        database = SQLiteDatabase(self.paths.database_path)

        self.assertEqual(database.schema_version, 3)

    def test_corrupt_persisted_configuration_fails_closed(self):
        database = SQLiteDatabase(self.paths.database_path)
        with database.connection() as connection:
            connection.execute(
                """INSERT INTO app_config(config_key, schema_version, config_json, updated_at)
                   VALUES ('runtime', 1, '{invalid-json', '2026-12-10T00:00:00+00:00')"""
            )

        with self.assertRaises(ConfigCorruptionError):
            self.store.load()

    def test_unknown_persisted_configuration_fields_are_rejected(self):
        database = SQLiteDatabase(self.paths.database_path)
        invalid = {
            "schema_version": 1,
            "settings": {
                **asdict(RuntimeConfig()),
                "unreviewed_setting": True,
            },
        }
        with database.connection() as connection:
            connection.execute(
                """INSERT INTO app_config(config_key, schema_version, config_json, updated_at)
                   VALUES ('runtime', 1, ?, '2026-12-10T00:00:00+00:00')""",
                (json.dumps(invalid),),
            )

        with self.assertRaises(ConfigCorruptionError):
            self.store.load()


if __name__ == "__main__":
    unittest.main()
