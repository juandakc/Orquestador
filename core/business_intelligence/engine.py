"""Construcción determinista de hechos BI a partir de resultados auditados."""

from core.analytics.workflow import AnalysisWorkflowResult
from core.audit.models import AuditStatus, FindingSeverity

from .errors import BusinessIntelligenceError
from .models import (
    BusinessInsight,
    BusinessIntelligenceResult,
    InsightKind,
)


class BusinessIntelligenceEngine:
    """Expone hechos y limitaciones; no inventa interpretación ni recomendación."""

    def build(
        self,
        workflow_result: AnalysisWorkflowResult,
    ) -> BusinessIntelligenceResult:
        if not isinstance(workflow_result, AnalysisWorkflowResult):
            raise BusinessIntelligenceError(
                "La capa BI requiere un resultado del flujo de análisis."
            )
        if not workflow_result.reportable:
            raise BusinessIntelligenceError(
                "No se puede generar BI desde un resultado no reportable o sin auditoría verificada."
            )

        analysis = workflow_result.analysis_result
        audit = workflow_result.audit_report
        if analysis is None or audit is None or not audit.verified:
            raise BusinessIntelligenceError(
                "Faltan el resultado analítico o la auditoría independiente verificada."
            )
        if (
            analysis.source_sha256 != audit.source_sha256
            or audit.checked_row_count != analysis.total_row_count
        ):
            raise BusinessIntelligenceError(
                "La auditoría no corresponde a la misma fuente o cantidad de filas del análisis."
            )
        expected_metric_count = sum(len(record.metrics) for record in analysis.records)
        if (
            audit.checked_record_count != len(analysis.records)
            or audit.checked_metric_count != expected_metric_count
        ):
            raise BusinessIntelligenceError(
                "La auditoría no verificó todos los registros y métricas que se pretenden presentar."
            )
        if (
            analysis.included_row_count + analysis.excluded_row_count
            != analysis.total_row_count
        ):
            raise BusinessIntelligenceError(
                "Los conteos de filas incluidos y excluidos no concilian."
            )

        evidence_prefix = f"source_sha256={analysis.source_sha256}"
        insights = []
        for record in analysis.records:
            for metric in record.metrics:
                insights.append(BusinessInsight(
                    kind=InsightKind.FACT,
                    code="VERIFIED_METRIC",
                    title=metric.label,
                    metric_name=metric.name,
                    metric_operation=metric.operation,
                    currency=metric.currency,
                    value=metric.value,
                    dimensions=record.dimensions,
                    source_row_numbers=record.source_row_numbers,
                    is_grand_total=record.is_grand_total,
                    non_null_count=metric.non_null_count,
                    null_count=metric.null_count,
                    evidence=(
                        evidence_prefix,
                        f"metric={metric.name}",
                        f"operation={metric.operation.value}",
                        f"source_rows={','.join(map(str, record.source_row_numbers))}",
                        f"audit_status={audit.status.value}",
                    ),
                ))

        warning_messages = list(workflow_result.warnings)
        warning_messages.extend(analysis.warnings)
        warning_messages.extend(
            finding.message
            for finding in audit.findings
            if finding.severity in {FindingSeverity.WARNING, FindingSeverity.INFO}
        )
        if analysis.excluded_row_count:
            warning_messages.append(
                f"Se excluyeron {analysis.excluded_row_count} de {analysis.total_row_count} filas mediante filtros confirmados."
            )
        warning_messages = list(dict.fromkeys(warning_messages))

        for index, message in enumerate(warning_messages, start=1):
            insights.append(BusinessInsight(
                kind=InsightKind.LIMITATION,
                code=f"ANALYSIS_LIMITATION_{index:03d}",
                title="Advertencia o limitación del análisis",
                message=message,
                evidence=(evidence_prefix, f"audit_status={audit.status.value}"),
            ))

        result = BusinessIntelligenceResult(
            source_sha256=analysis.source_sha256,
            audit_status=audit.status,
            audit_report=audit,
            total_row_count=analysis.total_row_count,
            included_row_count=analysis.included_row_count,
            excluded_row_count=analysis.excluded_row_count,
            applied_filters=analysis.applied_filters,
            insights=tuple(insights),
            warnings=tuple(warning_messages),
        )
        if not result.reportable:
            raise BusinessIntelligenceError(
                "La salida BI no conserva un estado de auditoría reportable."
            )
        return result
