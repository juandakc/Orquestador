"""Flujo único de análisis con auditoría obligatoria antes de reportar."""

from dataclasses import dataclass
from enum import Enum

from core.analytics.engine import AnalysisEngine
from core.analytics.errors import AnalyticsError
from core.analytics.models import AnalysisRequest, AnalysisResult
from core.audit.engine import AuditEngine
from core.audit.models import AuditReport, AuditStatus, FindingSeverity
from core.ingestion.preparation import PreparationResult


class WorkflowStatus(str, Enum):
    PREPARATION_REQUIRED = "preparation_required"
    ANALYSIS_FAILED = "analysis_failed"
    AUDIT_FAILED = "audit_failed"
    COMPLETED = "completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"


@dataclass(frozen=True)
class AnalysisWorkflowResult:
    status: WorkflowStatus
    analysis_result: AnalysisResult | None
    audit_report: AuditReport | None
    error: str | None = None
    warnings: tuple[str, ...] = ()

    @property
    def reportable(self) -> bool:
        return (
            self.status in {
                WorkflowStatus.COMPLETED,
                WorkflowStatus.COMPLETED_WITH_WARNINGS,
            }
            and self.audit_report is not None
            and self.audit_report.verified
        )


class AnalysisWorkflow:
    """Orquesta preparación confirmada, cálculo determinista y auditoría."""

    def __init__(
        self,
        analytics_engine: AnalysisEngine | None = None,
        audit_engine: AuditEngine | None = None,
    ):
        self._analytics_engine = analytics_engine or AnalysisEngine()
        self._audit_engine = audit_engine or AuditEngine()

    def execute(
        self,
        preparation: PreparationResult,
        request: AnalysisRequest,
    ) -> AnalysisWorkflowResult:
        if not isinstance(preparation, PreparationResult):
            return AnalysisWorkflowResult(
                WorkflowStatus.PREPARATION_REQUIRED,
                None,
                None,
                "Se requiere un resultado válido de preparación de datos.",
            )
        if (
            not preparation.ready_for_semantic_analysis
            or preparation.dataset is None
            or preparation.mapping_validation is None
            or not preparation.mapping_validation.valid
            or preparation.quality_report is None
            or not preparation.column_mappings
        ):
            return AnalysisWorkflowResult(
                WorkflowStatus.PREPARATION_REQUIRED,
                None,
                None,
                "El archivo necesita selección explícita y mappings completos confirmados antes del análisis.",
                preparation.warnings,
            )

        try:
            analysis_result = self._analytics_engine.analyze(
                preparation.dataset,
                preparation.column_mappings,
                request,
            )
        except AnalyticsError as exc:
            return AnalysisWorkflowResult(
                WorkflowStatus.ANALYSIS_FAILED,
                None,
                None,
                str(exc),
                preparation.warnings,
            )

        audit_report = self._audit_engine.audit(
            preparation.dataset,
            preparation.column_mappings,
            request,
            analysis_result,
            quality_report=preparation.quality_report,
        )
        warnings = list(preparation.warnings)
        warnings.extend(analysis_result.warnings)
        warnings.extend(
            finding.message
            for finding in audit_report.findings
            if finding.severity in {FindingSeverity.WARNING, FindingSeverity.INFO}
        )
        warnings = list(dict.fromkeys(warnings))

        if audit_report.status in {AuditStatus.FAILED, AuditStatus.NOT_AUDITED}:
            blocking = next(
                (
                    finding.message
                    for finding in audit_report.findings
                    if finding.severity is FindingSeverity.BLOCKING
                ),
                "El resultado no superó la auditoría independiente.",
            )
            return AnalysisWorkflowResult(
                WorkflowStatus.AUDIT_FAILED,
                analysis_result,
                audit_report,
                blocking,
                tuple(warnings),
            )

        status = (
            WorkflowStatus.COMPLETED_WITH_WARNINGS
            if audit_report.status is AuditStatus.PASSED_WITH_WARNINGS
            else WorkflowStatus.COMPLETED
        )
        return AnalysisWorkflowResult(
            status,
            analysis_result,
            audit_report,
            warnings=tuple(warnings),
        )
