"""Persistencia local de ejecuciones auditadas y artefactos finales."""

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from pathlib import Path
from uuid import uuid4

from core.analytics.models import AnalysisRequest
from core.analytics.workflow import AnalysisWorkflowResult
from core.reporting.models import ReportArtifact, ReportFormat

from .database import SQLiteDatabase
from .paths import AppPaths
from .source_files import SourceFileService


class HistoryValidationError(ValueError):
    """La ejecución o el artefacto no coincide con el proyecto o la fuente registrados."""


class HistoryConflictError(RuntimeError):
    """Un identificador existente se intenta reutilizar con contenido diferente."""


class HistoryIntegrityError(RuntimeError):
    """Un artefacto histórico falta, fue alterado o salió de su carpeta administrada."""


class HistoryNotFoundError(LookupError):
    """No existe el registro histórico solicitado."""


@dataclass(frozen=True)
class AnalysisRun:
    id: str
    project_id: str
    source_file_id: str
    source_name: str
    source_sha256: str
    workflow_status: str
    audit_status: str | None
    reportable: bool
    total_row_count: int | None
    included_row_count: int | None
    excluded_row_count: int | None
    request_json: str
    result_json: str
    warnings_json: str
    created_at: str


@dataclass(frozen=True)
class ReportRecord:
    id: str
    analysis_run_id: str
    project_id: str
    source_file_id: str
    title: str
    report_type: str
    format: ReportFormat
    relative_path: str
    path: Path
    sha256: str
    source_sha256: str
    data_fingerprint: str
    brand_profile_id: str
    brand_version: str
    created_at: str
    available: bool


class WorkHistoryService:
    """Registra snapshots verificables; no altera fuentes ni elimina historial."""

    def __init__(
        self,
        paths: AppPaths,
        source_files: SourceFileService,
        database: SQLiteDatabase | None = None,
    ):
        self.paths = paths
        self.source_files = source_files
        self.database = database or SQLiteDatabase(paths.database_path)

    def record_analysis_run(
        self,
        project_id: str,
        source_file_id: str,
        workflow_result: AnalysisWorkflowResult,
        request: AnalysisRequest,
    ) -> AnalysisRun:
        if not isinstance(workflow_result, AnalysisWorkflowResult):
            raise HistoryValidationError("Se requiere un resultado válido de AnalysisWorkflow.")
        if not isinstance(request, AnalysisRequest):
            raise HistoryValidationError("Se requiere la solicitud tipada del análisis.")

        source_file = self._source_for_project(source_file_id=source_file_id, project_id=project_id)
        try:
            source_path = self.source_files.path_for(source_file)
            actual_sha256 = self._hash_file(source_path)
        except (OSError, ValueError) as exc:
            raise HistoryValidationError(
                "La copia administrada del archivo fuente no está disponible o no es segura."
            ) from exc
        if actual_sha256 != source_file.sha256:
            raise HistoryValidationError(
                "La copia administrada del archivo fuente cambió desde su registro."
            )

        analysis = workflow_result.analysis_result
        audit = workflow_result.audit_report
        if analysis is not None and analysis.source_sha256 != actual_sha256:
            raise HistoryValidationError(
                "El resultado analítico no corresponde al SHA-256 del archivo registrado."
            )
        if audit is not None and audit.source_sha256 not in {None, actual_sha256}:
            raise HistoryValidationError(
                "La auditoría no corresponde al SHA-256 del archivo registrado."
            )
        if workflow_result.reportable:
            if analysis is None or audit is None or audit.source_sha256 != actual_sha256:
                raise HistoryValidationError(
                    "Un análisis reportable debe conservar resultado y auditoría de la misma fuente."
                )
            if analysis.applied_filters != request.filters:
                raise HistoryValidationError(
                    "La solicitud no coincide con los filtros conservados en el resultado."
                )
            if analysis.included_row_count + analysis.excluded_row_count != analysis.total_row_count:
                raise HistoryValidationError("Los conteos de filas del resultado no concilian.")
            expected_metrics = tuple(
                (metric.name, metric.label, metric.operation)
                for metric in request.metrics
            )
            for record in analysis.records:
                actual_metrics = tuple(
                    (metric.name, metric.label, metric.operation)
                    for metric in record.metrics
                )
                if actual_metrics != expected_metrics:
                    raise HistoryValidationError(
                        "La solicitud no coincide con las métricas conservadas en el resultado."
                    )
                if tuple(column_id for column_id, _ in record.dimensions) != request.group_by:
                    raise HistoryValidationError(
                        "La solicitud no coincide con las dimensiones conservadas en el resultado."
                    )
            if (
                audit.checked_record_count != len(analysis.records)
                or audit.checked_metric_count
                != sum(len(record.metrics) for record in analysis.records)
                or audit.checked_row_count != analysis.total_row_count
            ):
                raise HistoryValidationError(
                    "La auditoría no verificó todos los registros, métricas y filas del resultado."
                )

        run_id = str(uuid4())
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        request_snapshot = self._request_snapshot(request)
        result_snapshot = self._workflow_snapshot(workflow_result)
        total_rows = analysis.total_row_count if analysis is not None else None
        included_rows = analysis.included_row_count if analysis is not None else None
        excluded_rows = analysis.excluded_row_count if analysis is not None else None

        with self.database.connection(immediate=True) as connection:
            connection.execute(
                """INSERT INTO analysis_runs (
                    id, project_id, source_file_id, source_name, source_sha256,
                    workflow_status, audit_status, reportable, total_row_count,
                    included_row_count, excluded_row_count, request_json,
                    result_json, warnings_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    run_id,
                    str(project_id),
                    source_file.id,
                    analysis.source_name if analysis is not None else source_file.original_name,
                    actual_sha256,
                    workflow_result.status.value,
                    audit.status.value if audit is not None else None,
                    int(workflow_result.reportable),
                    total_rows,
                    included_rows,
                    excluded_rows,
                    self._json(request_snapshot),
                    self._json(result_snapshot),
                    self._json(list(workflow_result.warnings)),
                    created_at,
                ),
            )
        return self.get_analysis_run(run_id)

    def get_analysis_run(self, run_id: str) -> AnalysisRun:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT * FROM analysis_runs WHERE id = ?",
                (str(run_id),),
            ).fetchone()
        if row is None:
            raise HistoryNotFoundError(f"No existe la ejecución {run_id!r}.")
        return self._analysis_from_row(row)

    def list_analysis_runs(self, project_id: str, *, limit: int = 100) -> list[AnalysisRun]:
        self._validate_limit(limit)
        self._require_project(project_id)
        with self.database.connection() as connection:
            rows = connection.execute(
                """SELECT * FROM analysis_runs
                   WHERE project_id = ?
                   ORDER BY created_at DESC, id DESC
                   LIMIT ?""",
                (str(project_id), limit),
            ).fetchall()
        return [self._analysis_from_row(row) for row in rows]

    def record_report_artifact(
        self,
        analysis_run_id: str,
        artifact: ReportArtifact,
    ) -> ReportRecord:
        if not isinstance(artifact, ReportArtifact) or artifact.draft:
            raise HistoryValidationError("Solo se pueden registrar informes finales, nunca borradores.")
        if not isinstance(artifact.format, ReportFormat):
            raise HistoryValidationError("El formato del artefacto no es válido.")
        if not self._is_sha256(artifact.sha256) or not self._is_sha256(artifact.source_sha256):
            raise HistoryValidationError("El artefacto debe incluir hashes SHA-256 válidos.")
        if not self._is_sha256(artifact.data_fingerprint):
            raise HistoryValidationError("El fingerprint del informe no es válido.")
        for label, value in (
            ("ID", artifact.artifact_id),
            ("título", artifact.title),
            ("tipo", artifact.report_type),
            ("perfil corporativo", artifact.brand_profile_id),
            ("versión de marca", artifact.brand_version),
        ):
            if not isinstance(value, str) or not value.strip():
                raise HistoryValidationError(f"El {label} del informe es obligatorio.")

        run = self.get_analysis_run(analysis_run_id)
        if not run.reportable:
            raise HistoryValidationError("No se puede vincular un informe a un análisis no reportable.")
        if artifact.source_sha256 != run.source_sha256:
            raise HistoryValidationError("El informe pertenece a una fuente diferente de la ejecución.")
        path, relative_path = self._resolve_new_artifact_path(artifact.path)
        try:
            actual_artifact_hash = self._hash_file(path)
        except OSError as exc:
            raise HistoryValidationError("No se pudo leer el archivo final.") from exc
        if actual_artifact_hash != artifact.sha256:
            raise HistoryValidationError("El SHA-256 del informe no coincide con el archivo final.")

        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        values = (
            artifact.artifact_id,
            run.id,
            run.project_id,
            run.source_file_id,
            artifact.title,
            artifact.report_type,
            artifact.format.value,
            relative_path,
            artifact.sha256,
            artifact.source_sha256,
            artifact.data_fingerprint,
            artifact.brand_profile_id,
            artifact.brand_version,
            created_at,
        )

        with self.database.connection(immediate=True) as connection:
            existing = connection.execute(
                "SELECT * FROM report_artifacts WHERE id = ?",
                (artifact.artifact_id,),
            ).fetchone()
            if existing is not None:
                existing_record = self._report_from_row(existing)
                if (
                    existing_record.analysis_run_id == run.id
                    and existing_record.project_id == run.project_id
                    and existing_record.source_file_id == run.source_file_id
                    and existing_record.title == artifact.title
                    and existing_record.report_type == artifact.report_type
                    and existing_record.format is artifact.format
                    and existing_record.relative_path == relative_path
                    and existing_record.sha256 == artifact.sha256
                    and existing_record.source_sha256 == artifact.source_sha256
                    and existing_record.data_fingerprint == artifact.data_fingerprint
                    and existing_record.brand_profile_id == artifact.brand_profile_id
                    and existing_record.brand_version == artifact.brand_version
                ):
                    return existing_record
                raise HistoryConflictError(
                    "El ID del informe ya existe con metadatos o contenido diferente."
                )
            try:
                connection.execute(
                    """INSERT INTO report_artifacts (
                        id, analysis_run_id, project_id, source_file_id, title,
                        report_type, format, relative_path, sha256, source_sha256,
                        data_fingerprint, brand_profile_id, brand_version, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    values,
                )
            except sqlite3.IntegrityError as exc:
                raise HistoryConflictError(
                    "El artefacto ya está registrado o existe un conflicto de integridad."
                ) from exc
        return self.get_report_artifact(artifact.artifact_id)

    def get_report_artifact(self, artifact_id: str) -> ReportRecord:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT * FROM report_artifacts WHERE id = ?",
                (str(artifact_id),),
            ).fetchone()
        if row is None:
            raise HistoryNotFoundError(f"No existe el informe {artifact_id!r}.")
        return self._report_from_row(row)

    def list_report_artifacts(
        self,
        project_id: str,
        *,
        limit: int = 100,
    ) -> list[ReportRecord]:
        self._validate_limit(limit)
        self._require_project(project_id)
        with self.database.connection() as connection:
            rows = connection.execute(
                """SELECT * FROM report_artifacts
                   WHERE project_id = ?
                   ORDER BY created_at DESC, id DESC
                   LIMIT ?""",
                (str(project_id), limit),
            ).fetchall()
        return [self._report_from_row(row) for row in rows]

    def verify_report_path(self, artifact_id: str) -> Path:
        record = self.get_report_artifact(artifact_id)
        try:
            path, _ = self._resolve_stored_artifact_path(record.relative_path)
        except (OSError, ValueError) as exc:
            raise HistoryIntegrityError(
                "La ruta del informe no existe o salió del espacio administrado."
            ) from exc
        if self._hash_file(path) != record.sha256:
            raise HistoryIntegrityError(
                "El archivo final cambió después de registrarse en el historial."
            )
        return path

    def _source_for_project(self, *, source_file_id: str, project_id: str):
        try:
            source_file = self.source_files.get_source_file(source_file_id)
        except LookupError as exc:
            raise HistoryValidationError("El archivo fuente no está registrado.") from exc
        if source_file.project_id != str(project_id):
            raise HistoryValidationError(
                "El archivo fuente no pertenece al proyecto seleccionado."
            )
        return source_file

    def _require_project(self, project_id: str) -> None:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT 1 FROM projects WHERE id = ?",
                (str(project_id),),
            ).fetchone()
        if row is None:
            raise HistoryValidationError(f"No existe el proyecto {project_id!r}.")

    def _resolve_new_artifact_path(self, path: Path) -> tuple[Path, str]:
        candidate = Path(path).expanduser()
        if not candidate.is_absolute():
            candidate = self.paths.root / candidate
        try:
            relative = candidate.absolute().relative_to(self.paths.root.absolute()).as_posix()
            resolved, stored_relative = self._resolve_stored_artifact_path(relative)
        except (OSError, ValueError) as exc:
            raise HistoryValidationError(
                "El archivo final debe estar dentro de la carpeta administrada de informes."
            ) from exc
        return resolved, stored_relative

    def _resolve_stored_artifact_path(self, relative_path: str) -> tuple[Path, str]:
        if not isinstance(relative_path, str) or not relative_path:
            raise ValueError("La ruta relativa del informe está vacía.")
        if self.paths.root.is_symlink():
            raise ValueError("La raíz administrada no puede ser un enlace simbólico.")
        root = self.paths.root.resolve()
        reports_root = self.paths.reports_dir.resolve()
        candidate = root / relative_path
        current = candidate
        while current != root and root in current.parents:
            if current.is_symlink():
                raise ValueError("La ruta del informe contiene un enlace simbólico.")
            current = current.parent
        resolved = candidate.resolve(strict=True)
        relative_to_root = resolved.relative_to(root)
        resolved.relative_to(reports_root)
        if resolved.parent != reports_root:
            raise ValueError("Los borradores y subcarpetas no se pueden registrar como informes finales.")
        if not resolved.is_file():
            raise ValueError("El artefacto registrado no es un archivo.")
        return resolved, relative_to_root.as_posix()

    @staticmethod
    def _hash_file(path: Path) -> str:
        digest = hashlib.sha256()
        with Path(path).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _is_sha256(value: object) -> bool:
        return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None

    @staticmethod
    def _validate_limit(limit: int) -> None:
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("El límite del historial debe estar entre 1 y 500.")

    @classmethod
    def _json_value(cls, value):
        if isinstance(value, Decimal):
            return {"type": "decimal", "value": format(value, "f")}
        if isinstance(value, datetime):
            return {"type": "datetime", "value": value.isoformat()}
        if isinstance(value, date):
            return {"type": "date", "value": value.isoformat()}
        if isinstance(value, Enum):
            return value.value
        if value is None or type(value) in {str, int, float, bool}:
            return value
        if isinstance(value, (tuple, list)):
            return [cls._json_value(item) for item in value]
        if isinstance(value, dict):
            return {str(key): cls._json_value(item) for key, item in value.items()}
        raise HistoryValidationError(
            f"El valor {type(value).__name__} no se puede serializar en el historial."
        )

    @classmethod
    def _request_snapshot(cls, request: AnalysisRequest) -> dict:
        return {
            "group_by": list(request.group_by),
            "include_grand_total": request.include_grand_total,
            "metrics": [
                {
                    "name": metric.name,
                    "label": metric.label,
                    "operation": metric.operation.value,
                    "column_id": metric.column_id,
                }
                for metric in request.metrics
            ],
            "filters": [
                {
                    "column_id": condition.column_id,
                    "operator": condition.operator.value,
                    "value": cls._json_value(condition.value),
                }
                for condition in request.filters
            ],
        }

    @classmethod
    def _workflow_snapshot(cls, workflow: AnalysisWorkflowResult) -> dict:
        analysis = workflow.analysis_result
        audit = workflow.audit_report
        analysis_snapshot = None
        if analysis is not None:
            analysis_snapshot = {
                "source_name": analysis.source_name,
                "source_sha256": analysis.source_sha256,
                "sheet_name": analysis.sheet_name,
                "header_row_number": analysis.header_row_number,
                "calculation_policy_version": analysis.calculation_policy_version,
                "total_row_count": analysis.total_row_count,
                "included_row_count": analysis.included_row_count,
                "excluded_row_count": analysis.excluded_row_count,
                "applied_filters": [
                    {
                        "column_id": condition.column_id,
                        "operator": condition.operator.value,
                        "value": cls._json_value(condition.value),
                    }
                    for condition in analysis.applied_filters
                ],
                "records": [
                    {
                        "dimensions": [
                            {"column_id": column_id, "value": cls._json_value(value)}
                            for column_id, value in record.dimensions
                        ],
                        "metrics": [
                            {
                                "name": metric.name,
                                "label": metric.label,
                                "operation": metric.operation.value,
                                "value": cls._json_value(metric.value),
                                "non_null_count": metric.non_null_count,
                                "null_count": metric.null_count,
                                "currency": metric.currency,
                            }
                            for metric in record.metrics
                        ],
                        "source_row_numbers": list(record.source_row_numbers),
                        "is_grand_total": record.is_grand_total,
                    }
                    for record in analysis.records
                ],
                "warnings": list(analysis.warnings),
            }
        audit_snapshot = None
        if audit is not None:
            audit_snapshot = {
                "status": audit.status.value,
                "source_sha256": audit.source_sha256,
                "calculation_policy_version": audit.calculation_policy_version,
                "checked_row_count": audit.checked_row_count,
                "checked_record_count": audit.checked_record_count,
                "checked_metric_count": audit.checked_metric_count,
                "findings": [
                    {
                        "code": finding.code,
                        "severity": finding.severity.value,
                        "message": finding.message,
                        "affected_row_numbers": list(finding.affected_row_numbers),
                        "column_id": finding.column_id,
                        "evidence": list(finding.evidence),
                    }
                    for finding in audit.findings
                ],
            }
        return {
            "status": workflow.status.value,
            "reportable": workflow.reportable,
            "error": workflow.error,
            "warnings": list(workflow.warnings),
            "analysis": analysis_snapshot,
            "audit": audit_snapshot,
        }

    @staticmethod
    def _json(payload: object) -> str:
        try:
            return json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError) as exc:
            raise HistoryValidationError(
                "El snapshot contiene valores que no se pueden representar en JSON estricto."
            ) from exc

    @staticmethod
    def _analysis_from_row(row) -> AnalysisRun:
        return AnalysisRun(
            id=row["id"],
            project_id=row["project_id"],
            source_file_id=row["source_file_id"],
            source_name=row["source_name"],
            source_sha256=row["source_sha256"],
            workflow_status=row["workflow_status"],
            audit_status=row["audit_status"],
            reportable=bool(row["reportable"]),
            total_row_count=row["total_row_count"],
            included_row_count=row["included_row_count"],
            excluded_row_count=row["excluded_row_count"],
            request_json=row["request_json"],
            result_json=row["result_json"],
            warnings_json=row["warnings_json"],
            created_at=row["created_at"],
        )

    def _report_from_row(self, row) -> ReportRecord:
        try:
            path, _ = self._resolve_stored_artifact_path(row["relative_path"])
            available = True
        except (OSError, ValueError):
            path = self.paths.root / row["relative_path"]
            available = False
        return ReportRecord(
            id=row["id"],
            analysis_run_id=row["analysis_run_id"],
            project_id=row["project_id"],
            source_file_id=row["source_file_id"],
            title=row["title"],
            report_type=row["report_type"],
            format=ReportFormat(row["format"]),
            relative_path=row["relative_path"],
            path=path,
            sha256=row["sha256"],
            source_sha256=row["source_sha256"],
            data_fingerprint=row["data_fingerprint"],
            brand_profile_id=row["brand_profile_id"],
            brand_version=row["brand_version"],
            created_at=row["created_at"],
            available=available,
        )
