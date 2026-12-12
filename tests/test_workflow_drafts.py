import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core.platform.database import SQLiteDatabase
from core.platform.workflow_drafts import WorkflowDraftStore


class WorkflowDraftStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        database = SQLiteDatabase(Path(self.temp_dir.name) / "orquestador.sqlite3")
        self.store = WorkflowDraftStore(database)

    def test_saves_and_restores_the_current_workflow_draft(self):
        draft = {
            "schema_version": 1,
            "step": "review",
            "project_id": "project-id",
            "source_file_id": "source-id",
            "state": {
                "preparation": {"sheet": "Hoja1", "header_row": 1},
                "analysis": {"request": "Revisar pagos pendientes"},
            },
        }

        self.store.save(draft)

        self.assertEqual(self.store.load(), draft)

    def test_clears_the_draft_after_a_new_workflow_is_requested(self):
        draft = {
            "schema_version": 1,
            "step": "start",
            "project_id": None,
            "source_file_id": None,
            "state": {},
        }
        self.store.save(draft)

        self.store.clear()

        self.assertIsNone(self.store.load())

    def test_rejects_non_json_draft_state(self):
        draft = {
            "schema_version": 1,
            "step": "start",
            "project_id": None,
            "source_file_id": None,
            "state": {"unsupported": object()},
        }

        with self.assertRaises(ValueError):
            self.store.save(draft)


if __name__ == "__main__":
    unittest.main()
