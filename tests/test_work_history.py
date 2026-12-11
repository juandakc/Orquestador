import hashlib
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
import sqlite3

from core.analytics.models import AnalysisRequest, MetricDefinition, MetricOperation
from core.analytics.workflow import AnalysisWorkflow
from core.ingestion.semantic_mapping import ColumnMapping
from core.reporting.models import ReportArtifact, ReportFormat
from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from core.platform.work_history import (
    HistoryConflictError,
    HistoryIntegrityError,
    HistoryValidationError,
)


class WorkHistoryServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.paths = AppPaths(Path(self.temp_dir.name) / "orquestador")
        self.context = ApplicationContext.initialize(self.paths)
        self.project = self.context.projects.create_project("Finanzas")
        self.source = Path(self.temp_dir.name) / "pagos.csv"
        self.source.write_text(
            "Estado de pago,Importe\nPagadas,100.50\nPor Pagar,200.00\nPagadas,50.25\n",
            encoding="utf-8",
        )
        self.source_file = self.context.source_files.register_source_file(
            self.project.id,
            self.source,
        )
        preparation = self.context.prepare_source_file(
            self.source_file.id,
            selected_sheet_name="pagos",
            header_row_number=1,
            column_mappings=(
                ColumnMapping("column_0001", "payment_status", "payment_status", "dimension", True),
                ColumnMapping("column_0002", "amount", "currency", "measure", True, currency="COP"),
            ),
        )
        self.request = AnalysisRequest(
            group_by=("column_0001",),
            metrics=(
                MetricDefinition("total_amount", "Total importe", MetricOperation.SUM, "column_0002"),
            ),
            include_grand_total=True,
        )
        self.workflow_result = AnalysisWorkflow().execute(preparation, self.request)
        self.history = self.context.work_history

    def _artifact(self, *, artifact_id="artifact-001", path=None, sha256=None):
        output = path or (self.paths.reports_dir / "final.pdf")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"PDF de prueba")
        digest = sha256 or hashlib.sha256(output.read_bytes()).hexdigest()
        return ReportArtifact(
            artifact_id=artifact_id,
            title="Informe financiero",
            report_type="business_analysis",
            format=ReportFormat.PDF,
            path=output,
            sha256=digest,
            source_sha256=self.workflow_result.analysis_result.source_sha256,
            data_fingerprint="f" * 64,
            brand_profile_id="marina_vital",
            brand_version="1.0",
            draft=False,
        )

    def test_analysis_run_persists_exact_decimal_snapshot_and_survives_restart(self):
        run = self.history.record_analysis_run(
            self.project.id,
            self.source_file.id,
            self.workflow_result,
            self.request,
        )

        request_snapshot = json.loads(run.request_json)
        result_snapshot = json.loads(run.result_json)
        self.assertTrue(run.reportable)
        self.assertEqual(run.audit_status, "passed")
        self.assertEqual(result_snapshot["analysis"]["records"][-1]["metrics"][0]["value"], {
            "type": "decimal",
            "value": "350.75",
        })
        self.assertEqual(request_snapshot["metrics"][0]["operation"], "sum")

        restarted = ApplicationContext.initialize(self.paths)
        recovered = restarted.work_history.get_analysis_run(run.id)
        self.assertEqual(recovered, run)
        self.assertEqual(restarted.work_history.list_analysis_runs(self.project.id), [run])

    def test_analysis_run_rejects_a_source_from_another_project(self):
        other_project = self.context.projects.create_project("Otro proyecto")
        other_source = Path(self.temp_dir.name) / "otro.csv"
        other_source.write_text("A\n1\n", encoding="utf-8")
        other_file = self.context.source_files.register_source_file(
            other_project.id,
            other_source,
        )

        with self.assertRaises(HistoryValidationError):
            self.history.record_analysis_run(
                self.project.id,
                other_file.id,
                self.workflow_result,
                self.request,
            )

    def test_analysis_run_rejects_a_request_that_does_not_match_verified_result(self):
        mismatched_request = replace(self.request, group_by=())

        with self.assertRaises(HistoryValidationError):
            self.history.record_analysis_run(
                self.project.id,
                self.source_file.id,
                self.workflow_result,
                mismatched_request,
            )

    def test_analysis_run_rejects_source_hash_mismatch(self):
        changed = Path(self.temp_dir.name) / "cambiado.csv"
        changed.write_text("Estado,Importe\nPagadas,999\n", encoding="utf-8")
        changed_file = self.context.source_files.register_source_file(
            self.project.id,
            changed,
        )

        with self.assertRaises(HistoryValidationError):
            self.history.record_analysis_run(
                self.project.id,
                changed_file.id,
                self.workflow_result,
                self.request,
            )

    def test_report_artifact_is_persisted_idempotently_and_can_be_verified(self):
        run = self.history.record_analysis_run(
            self.project.id,
            self.source_file.id,
            self.workflow_result,
            self.request,
        )
        artifact = self._artifact()

        first = self.history.record_report_artifact(run.id, artifact)
        second = self.history.record_report_artifact(run.id, artifact)

        self.assertEqual(first, second)
        self.assertTrue(first.available)
        self.assertEqual(self.history.verify_report_path(first.id), artifact.path)
        self.assertEqual(
            self.history.list_report_artifacts(self.project.id),
            [first],
        )

    def test_reusing_artifact_id_with_different_metadata_is_rejected(self):
        run = self.history.record_analysis_run(
            self.project.id,
            self.source_file.id,
            self.workflow_result,
            self.request,
        )
        artifact = self._artifact()
        self.history.record_report_artifact(run.id, artifact)

        with self.assertRaises(HistoryConflictError):
            self.history.record_report_artifact(
                run.id,
                replace(artifact, title="Otro título"),
            )

    def test_report_artifact_rejects_draft_wrong_hash_and_external_path(self):
        run = self.history.record_analysis_run(
            self.project.id,
            self.source_file.id,
            self.workflow_result,
            self.request,
        )
        artifact = self._artifact()
        with self.assertRaises(HistoryValidationError):
            self.history.record_report_artifact(run.id, replace(artifact, draft=True))
        with self.assertRaises(HistoryValidationError):
            self.history.record_report_artifact(run.id, replace(artifact, sha256="0" * 64))

        outside = Path(self.temp_dir.name) / "outside.pdf"
        outside.write_bytes(b"PDF de prueba")
        with self.assertRaises(HistoryValidationError):
            self.history.record_report_artifact(
                run.id,
                replace(artifact, path=outside, artifact_id="artifact-outside"),
            )

    def test_report_artifact_rejects_preview_subdirectory_even_if_marked_final(self):
        run = self.history.record_analysis_run(
            self.project.id,
            self.source_file.id,
            self.workflow_result,
            self.request,
        )
        preview_path = self.paths.reports_dir / "previews" / "draft.pdf"
        artifact = self._artifact(path=preview_path, artifact_id="artifact-preview")

        with self.assertRaises(HistoryValidationError):
            self.history.record_report_artifact(run.id, artifact)

    def test_report_artifact_rejects_a_different_source_and_preserves_delete_dependencies(self):
        run = self.history.record_analysis_run(
            self.project.id,
            self.source_file.id,
            self.workflow_result,
            self.request,
        )
        artifact = self._artifact()
        self.history.record_report_artifact(run.id, artifact)

        with self.assertRaises(HistoryValidationError):
            self.history.record_report_artifact(
                run.id,
                replace(artifact, source_sha256="e" * 64, artifact_id="artifact-other-source"),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            with self.context.database.connection(immediate=True) as connection:
                connection.execute("DELETE FROM analysis_runs WHERE id = ?", (run.id,))

    def test_tampered_report_is_detected_when_opening_from_history(self):
        run = self.history.record_analysis_run(
            self.project.id,
            self.source_file.id,
            self.workflow_result,
            self.request,
        )
        artifact = self._artifact()
        record = self.history.record_report_artifact(run.id, artifact)
        artifact.path.write_bytes(b"contenido alterado")

        with self.assertRaises(HistoryIntegrityError):
            self.history.verify_report_path(record.id)

    def test_history_list_rejects_invalid_limits(self):
        with self.assertRaises(ValueError):
            self.history.list_analysis_runs(self.project.id, limit=0)
        with self.assertRaises(ValueError):
            self.history.list_report_artifacts(self.project.id, limit=1000)


if __name__ == "__main__":
    unittest.main()
