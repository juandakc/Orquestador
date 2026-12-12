"""Validación de entradas y procedencia para auditorías."""

import re
from datetime import date, datetime

from core.analytics.decimal_policy import DecimalInputError, is_empty_value, parse_decimal
from core.analytics.models import (
    AnalysisRequest,
    FilterCondition,
    FilterOperator,
    MetricDefinition,
    MetricOperation,
)
from core.ingestion.dataset import Dataset, DatasetColumn, DatasetRow
from core.ingestion.quality import DataQualityFinding, DataQualityReport
from core.ingestion.semantic_mapping import ColumnMapping, MappingValidator
from .models import AuditFinding, FindingSeverity


_NUMERIC_TYPES = frozenset({"number", "currency", "percentage"})
_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AuditInputValidator:
    def __init__(self, mapping_validator: MappingValidator | None = None):
        self._mapping_validator = mapping_validator or MappingValidator()

    @staticmethod
    def valid_dataset_lineage(dataset: Dataset) -> bool:
        previous = 0
        if type(dataset.header_row_number) is not int or dataset.header_row_number < 1:
            return False
        if any(
            not isinstance(column, DatasetColumn)
            or not isinstance(column.id, str)
            or type(column.position) is not int
            for column in dataset.columns
        ):
            return False
        if any(not isinstance(row, DatasetRow) for row in dataset.rows):
            return False
        column_ids = [column.id for column in dataset.columns]
        if len(set(column_ids)) != len(column_ids):
            return False
        for position, column in enumerate(dataset.columns, start=1):
            if column.position != position:
                return False
        for row in dataset.rows:
            number = row.source_row_number
            if (
                type(number) is not int
                or number <= dataset.header_row_number
                or number <= previous
                or type(row.original_width) is not int
                or row.original_width != len(row.values)
                or type(row.is_blank) is not bool
                or row.is_blank != all(is_empty_value(value) for value in row.values)
            ):
                return False
            previous = number
        return True

    def validate_mappings(
        self,
        dataset: Dataset,
        mappings: tuple[ColumnMapping, ...],
        findings: list[AuditFinding],
    ) -> dict[str, ColumnMapping] | None:
        if not isinstance(mappings, tuple) or any(
            not isinstance(mapping, ColumnMapping)
            or not isinstance(mapping.column_id, str)
            or not isinstance(mapping.semantic_type, str)
            or not isinstance(mapping.role, str)
            or type(mapping.confirmed_by_user) is not bool
            or type(mapping.approved_automatically) is not bool
            for mapping in mappings
        ):
            findings.append(AuditFinding(
                "MAPPING_INVALID",
                FindingSeverity.BLOCKING,
                "Los mappings deben ser una tupla de ColumnMapping.",
            ))
            return None
        validation = self._mapping_validator.validate(dataset, mappings)
        if not validation.valid:
            findings.append(AuditFinding(
                "MAPPING_INVALID",
                FindingSeverity.BLOCKING,
                "; ".join(validation.errors),
            ))
            return None
        return {mapping.column_id: mapping for mapping in mappings}

    @staticmethod
    def valid_request(
        request: AnalysisRequest,
        mappings: dict[str, ColumnMapping],
    ) -> bool:
        if not isinstance(request, AnalysisRequest):
            return False
        if not isinstance(request.group_by, tuple) or not isinstance(request.metrics, tuple):
            return False
        if (
            not request.metrics
            or not isinstance(request.include_grand_total, bool)
            or not isinstance(request.filters, tuple)
        ):
            return False
        if request.include_grand_total and not request.group_by:
            return False
        if any(not isinstance(column_id, str) for column_id in request.group_by):
            return False
        if len(set(request.group_by)) != len(request.group_by):
            return False
        for column_id in request.group_by:
            mapping = mappings.get(column_id)
            if mapping is None or mapping.role not in {"dimension", "identifier"}:
                return False

        names = []
        for metric in request.metrics:
            if not isinstance(metric, MetricDefinition):
                return False
            if (
                not isinstance(metric.name, str)
                or not _NAME_PATTERN.fullmatch(metric.name)
                or not isinstance(metric.label, str)
                or not metric.label.strip()
                or not isinstance(metric.operation, MetricOperation)
            ):
                return False
            names.append(metric.name)
            if metric.operation is MetricOperation.COUNT and metric.column_id is None:
                continue
            mapping = mappings.get(metric.column_id) if isinstance(metric.column_id, str) else None
            if mapping is None or mapping.role == "ignore":
                return False
            if metric.operation is not MetricOperation.COUNT and (
                mapping.role != "measure" or mapping.semantic_type not in _NUMERIC_TYPES
            ):
                return False
        if len(set(names)) != len(names):
            return False
        for condition in request.filters:
            if (
                not isinstance(condition, FilterCondition)
                or not isinstance(condition.column_id, str)
                or not isinstance(condition.operator, FilterOperator)
            ):
                return False
            mapping = mappings.get(condition.column_id)
            if mapping is None or mapping.role == "ignore":
                return False
            if condition.operator in {FilterOperator.IS_EMPTY, FilterOperator.IS_NOT_EMPTY}:
                if condition.value is not None:
                    return False
                continue
            if is_empty_value(condition.value):
                return False
            if mapping.semantic_type in _NUMERIC_TYPES:
                if condition.operator not in {FilterOperator.EQUALS, FilterOperator.NOT_EQUALS}:
                    return False
                try:
                    parse_decimal(condition.value)
                except DecimalInputError:
                    return False
            elif mapping.semantic_type in {"date", "datetime"}:
                if condition.operator not in {FilterOperator.EQUALS, FilterOperator.NOT_EQUALS}:
                    return False
                if not isinstance(condition.value, (str, date, datetime)):
                    return False
            elif mapping.semantic_type == "boolean":
                if (
                    condition.operator not in {FilterOperator.EQUALS, FilterOperator.NOT_EQUALS}
                    or type(condition.value) is not bool
                ):
                    return False
            elif mapping.semantic_type in {"text", "identifier", "payment_status"}:
                if condition.operator not in {
                    FilterOperator.EQUALS,
                    FilterOperator.NOT_EQUALS,
                    FilterOperator.CONTAINS,
                }:
                    return False
                if mapping.semantic_type == "identifier":
                    if isinstance(condition.value, bool) or not isinstance(condition.value, (str, int)):
                        return False
                elif not isinstance(condition.value, str):
                    return False
            else:
                return False
        return True

    @staticmethod
    def check_source_identity(dataset, result, findings):
        actual = (
            result.source_name,
            result.source_sha256,
            result.sheet_name,
            result.header_row_number,
        )
        expected = (
            dataset.source_name,
            dataset.source_sha256,
            dataset.sheet_name,
            dataset.header_row_number,
        )
        if actual != expected:
            findings.append(AuditFinding(
                "SOURCE_IDENTITY_MISMATCH",
                FindingSeverity.BLOCKING,
                "El resultado no corresponde exactamente al archivo, hash, hoja y encabezado del dataset auditado.",
            ))

    @staticmethod
    def check_row_counts(dataset, result, findings, expected_included_count):
        expected_excluded_count = dataset.row_count - expected_included_count
        if (
            result.total_row_count != dataset.row_count
            or result.included_row_count != expected_included_count
            or result.excluded_row_count != expected_excluded_count
            or result.included_row_count + result.excluded_row_count != result.total_row_count
        ):
            findings.append(AuditFinding(
                "ROW_COUNT_RECONCILIATION_FAILED",
                FindingSeverity.BLOCKING,
                "Los conteos incluidos/excluidos no concilian con la aplicación independiente de filtros.",
            ))

    @staticmethod
    def check_applied_filters(request, result, findings):
        if result.applied_filters != request.filters:
            findings.append(AuditFinding(
                "APPLIED_FILTERS_MISMATCH",
                FindingSeverity.BLOCKING,
                "Los filtros registrados en el resultado no coinciden con la solicitud auditada.",
            ))

    @staticmethod
    def incorporate_quality_report(
        dataset: Dataset,
        quality_report: DataQualityReport,
        findings: list[AuditFinding],
    ) -> None:
        if not isinstance(quality_report, DataQualityReport):
            findings.append(AuditFinding(
                "QUALITY_REPORT_INVALID",
                FindingSeverity.BLOCKING,
                "El informe de calidad tiene una estructura inválida.",
            ))
            return
        if (
            quality_report.source_name != dataset.source_name
            or quality_report.source_sha256 != dataset.source_sha256
            or quality_report.sheet_name != dataset.sheet_name
            or quality_report.row_count != dataset.row_count
        ):
            findings.append(AuditFinding(
                "QUALITY_REPORT_SOURCE_MISMATCH",
                FindingSeverity.BLOCKING,
                "El informe de calidad no corresponde al mismo archivo, hoja y cantidad de filas auditados.",
            ))
            return
        if (
            type(quality_report.blank_row_count) is not int
            or quality_report.blank_row_count != dataset.blank_row_count
        ):
            findings.append(AuditFinding(
                "QUALITY_REPORT_RECONCILIATION_FAILED",
                FindingSeverity.BLOCKING,
                "El conteo de filas vacías del informe de calidad no concilia con el dataset.",
            ))
            return
        source_row_numbers = {row.source_row_number for row in dataset.rows}
        column_ids = {column.id for column in dataset.columns}
        if not isinstance(quality_report.findings, tuple):
            findings.append(AuditFinding(
                "QUALITY_FINDINGS_INVALID",
                FindingSeverity.BLOCKING,
                "La colección de hallazgos del informe de calidad debe ser una tupla.",
            ))
            return
        for quality_finding in quality_report.findings:
            if not isinstance(quality_finding, DataQualityFinding):
                findings.append(AuditFinding(
                    "QUALITY_FINDING_INVALID",
                    FindingSeverity.BLOCKING,
                    "El informe de calidad contiene un hallazgo con estructura inválida.",
                ))
                continue
            valid_rows = (
                isinstance(quality_finding.row_numbers, tuple)
                and all(
                    type(number) is int
                    and number in source_row_numbers
                    for number in quality_finding.row_numbers
                )
            )
            valid_evidence = (
                isinstance(quality_finding.evidence, tuple)
                and all(isinstance(item, str) for item in quality_finding.evidence)
            )
            valid_column = (
                quality_finding.column_id is None
                or (
                    isinstance(quality_finding.column_id, str)
                    and quality_finding.column_id in column_ids
                )
            )
            if (
                not isinstance(quality_finding.code, str)
                or not isinstance(quality_finding.message, str)
                or not isinstance(quality_finding.severity, str)
                or not valid_rows
                or not valid_evidence
                or not valid_column
            ):
                findings.append(AuditFinding(
                    "QUALITY_FINDING_INVALID",
                    FindingSeverity.BLOCKING,
                    "El informe de calidad contiene código, mensaje, severidad o evidencia inválidos.",
                ))
                continue
            severity_key = quality_finding.severity.casefold()
            if not severity_key:
                findings.append(AuditFinding(
                    "QUALITY_FINDING_INVALID",
                    FindingSeverity.BLOCKING,
                    "El hallazgo de calidad no tiene severidad.",
                ))
                continue
            severity = {
                "blocking": FindingSeverity.BLOCKING,
                "error": FindingSeverity.BLOCKING,
                "critical": FindingSeverity.BLOCKING,
                "warning": FindingSeverity.WARNING,
                "info": FindingSeverity.INFO,
                "informational": FindingSeverity.INFO,
            }.get(severity_key, FindingSeverity.BLOCKING)
            normalized_code = re.sub(
                r"[^A-Z0-9]+",
                "_",
                str(quality_finding.code).upper(),
            ).strip("_") or "UNKNOWN"
            findings.append(AuditFinding(
                code=f"DATA_QUALITY_{normalized_code}",
                severity=severity,
                message=quality_finding.message,
                affected_row_numbers=quality_finding.row_numbers,
                column_id=quality_finding.column_id,
                evidence=quality_finding.evidence,
            ))
