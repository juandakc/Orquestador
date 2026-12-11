"""Orquestador de auditoría independiente de resultados analíticos."""

from core.analytics.decimal_policy import DECIMAL_POLICY_VERSION
from core.analytics.models import AggregateRecord, AnalysisRequest, AnalysisResult
from core.ingestion.dataset import Dataset
from core.ingestion.quality import DataQualityReport
from core.ingestion.semantic_mapping import ColumnMapping, MappingValidator

from .filtering import AuditFilterEvaluator
from .models import AuditFinding, AuditReport, AuditStatus, FindingSeverity
from .reconciliation import AuditReconciler
from .recomputation import AuditRecalculator
from .validation import AuditInputValidator


class AuditEngine:
    """Coordina validación, conciliación y recomputación sin invocar AnalyticsEngine."""

    def __init__(self, mapping_validator: MappingValidator | None = None):
        self._input_validator = AuditInputValidator(mapping_validator)
        self._reconciler = AuditReconciler()
        self._recalculator = AuditRecalculator()
        self._filter_evaluator = AuditFilterEvaluator()

    def audit(
        self,
        dataset: Dataset | None,
        mappings: tuple[ColumnMapping, ...] | None,
        request: AnalysisRequest | None,
        analysis_result: AnalysisResult | None,
        *,
        quality_report: DataQualityReport | None = None,
    ) -> AuditReport:
        if dataset is None or analysis_result is None:
            return self._not_audited(
                dataset,
                analysis_result,
                "No se proporcionaron tanto el dataset fuente como el resultado analítico.",
            )
        if mappings is None or request is None:
            return self._not_audited(
                dataset,
                analysis_result,
                "Faltan mappings confirmados o la solicitud original para reproducir el análisis.",
            )
        if not isinstance(dataset, Dataset):
            return self._failed(
                None,
                None,
                "DATASET_INVALID",
                "La auditoría requiere un Dataset válido.",
            )
        if not isinstance(analysis_result, AnalysisResult):
            return self._failed(
                dataset,
                None,
                "ANALYSIS_RESULT_INVALID",
                "El resultado proporcionado no es una instancia de AnalysisResult.",
            )

        findings: list[AuditFinding] = []
        if not self._input_validator.valid_dataset_lineage(dataset):
            findings.append(self._finding(
                "SOURCE_ROW_METADATA_INVALID",
                FindingSeverity.BLOCKING,
                "Los números de fila fuente no son positivos, únicos y crecientes.",
            ))
            return self._report(dataset, analysis_result, findings, 0, 0, 0)

        mapping_by_id = self._input_validator.validate_mappings(
            dataset,
            mappings,
            findings,
        )
        if mapping_by_id is None:
            return self._report(dataset, analysis_result, findings, dataset.row_count, 0, 0)

        column_indexes = {
            column.id: index for index, column in enumerate(dataset.columns)
        }
        if not self._input_validator.valid_request(request, mapping_by_id):
            findings.append(self._finding(
                "REQUEST_INVALID",
                FindingSeverity.BLOCKING,
                "La solicitud no contiene agrupaciones y métricas válidas para los mappings confirmados.",
            ))
            return self._report(dataset, analysis_result, findings, dataset.row_count, 0, 0)

        try:
            included_row_indexes = self._filter_evaluator.select_rows(
                dataset,
                mapping_by_id,
                request.filters,
            )
        except (ValueError, TypeError) as exc:
            findings.append(AuditFinding(
                "FILTER_RECOMPUTATION_FAILED",
                FindingSeverity.BLOCKING,
                f"No fue posible reproducir los filtros desde la fuente: {exc}",
                affected_row_numbers=getattr(exc, "row_numbers", ()),
                column_id=getattr(exc, "column_id", None),
            ))
            return self._report(dataset, analysis_result, findings, dataset.row_count, 0, 0)

        self._input_validator.check_source_identity(dataset, analysis_result, findings)
        self._input_validator.check_row_counts(
            dataset,
            analysis_result,
            findings,
            len(included_row_indexes),
        )
        self._input_validator.check_applied_filters(request, analysis_result, findings)
        if dataset.row_count == 0:
            findings.append(AuditFinding(
                "EMPTY_DATASET",
                FindingSeverity.WARNING,
                "El dataset no contiene filas; el resultado no debe interpretarse como evidencia de actividad.",
            ))
        if analysis_result.calculation_policy_version != DECIMAL_POLICY_VERSION:
            findings.append(self._finding(
                "CALCULATION_POLICY_UNKNOWN",
                FindingSeverity.BLOCKING,
                "La versión de política Decimal del resultado no coincide con la política disponible para reproducirlo.",
            ))

        if not isinstance(analysis_result.records, tuple) or any(
            not isinstance(record, AggregateRecord) for record in analysis_result.records
        ):
            findings.append(self._finding(
                "ANALYSIS_RECORDS_INVALID",
                FindingSeverity.BLOCKING,
                "El resultado contiene registros de agregación con estructura inválida.",
            ))
            return self._report(
                dataset,
                analysis_result,
                findings,
                dataset.row_count,
                0,
                0,
            )

        expected_groups = self._reconciler.expected_groups(
            dataset,
            request,
            column_indexes,
            included_row_indexes,
        )
        actual_groups, grand_totals = self._reconciler.index_result_records(
            analysis_result.records,
            request,
            findings,
        )
        self._reconciler.check_group_coverage(
            dataset,
            request,
            expected_groups,
            actual_groups,
            grand_totals,
            findings,
            included_row_indexes,
        )

        checked_records = 0
        checked_metrics = 0
        for key, (dimensions, row_indexes) in expected_groups.items():
            record = actual_groups.get(key)
            if record is None:
                continue
            checked_records += 1
            checked_metrics += self._recalculator.check_record_metrics(
                dataset,
                request,
                record,
                row_indexes,
                column_indexes,
                mapping_by_id,
                findings,
                scope=f"grupo {dimensions!r}",
            )

        if request.include_grand_total and len(grand_totals) == 1:
            total = grand_totals[0]
            checked_records += 1
            checked_metrics += self._recalculator.check_record_metrics(
                dataset,
                request,
                total,
                list(included_row_indexes),
                column_indexes,
                mapping_by_id,
                findings,
                scope="total general",
            )

        for warning in dataset.warnings:
            findings.append(self._finding(
                "DATA_QUALITY_WARNING",
                FindingSeverity.WARNING,
                warning,
            ))
        if quality_report is not None:
            self._input_validator.incorporate_quality_report(
                dataset,
                quality_report,
                findings,
            )

        return self._report(
            dataset,
            analysis_result,
            findings,
            dataset.row_count,
            checked_records,
            checked_metrics,
        )

    @staticmethod
    def _finding(
        code: str,
        severity: FindingSeverity,
        message: str,
        affected_rows: tuple[int, ...] = (),
    ) -> AuditFinding:
        return AuditFinding(code, severity, message, affected_rows)

    def _not_audited(
        self,
        dataset: Dataset | None,
        result: AnalysisResult | None,
        message: str,
    ) -> AuditReport:
        finding = self._finding("AUDIT_INPUT_MISSING", FindingSeverity.INFO, message)
        return AuditReport(
            status=AuditStatus.NOT_AUDITED,
            source_sha256=dataset.source_sha256 if isinstance(dataset, Dataset) else None,
            calculation_policy_version=(
                result.calculation_policy_version if isinstance(result, AnalysisResult) else None
            ),
            checked_row_count=0,
            checked_record_count=0,
            checked_metric_count=0,
            findings=(finding,),
        )

    def _failed(
        self,
        dataset: Dataset | None,
        result: AnalysisResult | None,
        code: str,
        message: str,
    ) -> AuditReport:
        finding = self._finding(code, FindingSeverity.BLOCKING, message)
        return AuditReport(
            status=AuditStatus.FAILED,
            source_sha256=dataset.source_sha256 if isinstance(dataset, Dataset) else None,
            calculation_policy_version=(
                result.calculation_policy_version if isinstance(result, AnalysisResult) else None
            ),
            checked_row_count=0,
            checked_record_count=0,
            checked_metric_count=0,
            findings=(finding,),
        )

    def _report(
        self,
        dataset: Dataset,
        result: AnalysisResult,
        findings: list[AuditFinding],
        checked_rows: int,
        checked_records: int,
        checked_metrics: int,
    ) -> AuditReport:
        if any(item.severity is FindingSeverity.BLOCKING for item in findings):
            status = AuditStatus.FAILED
        elif any(item.severity is FindingSeverity.WARNING for item in findings):
            status = AuditStatus.PASSED_WITH_WARNINGS
        else:
            status = AuditStatus.PASSED
        return AuditReport(
            status=status,
            source_sha256=dataset.source_sha256,
            calculation_policy_version=result.calculation_policy_version,
            checked_row_count=checked_rows,
            checked_record_count=checked_records,
            checked_metric_count=checked_metrics,
            findings=tuple(findings),
        )
