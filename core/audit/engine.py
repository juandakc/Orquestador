"""Auditor independiente de conciliaciones, linaje y resultados analíticos."""

import re
from decimal import Decimal, localcontext

from core.analytics.decimal_policy import (
    DECIMAL_CONTEXT_PRECISION,
    DECIMAL_POLICY_VERSION,
    DecimalInputError,
    is_empty_value,
    parse_decimal,
)
from core.analytics.errors import NumericValueError
from core.analytics.models import (
    AggregateRecord,
    AnalysisRequest,
    AnalysisResult,
    MetricDefinition,
    MetricOperation,
    MetricResult,
)
from core.ingestion.dataset import Dataset, DatasetColumn, DatasetRow
from core.ingestion.quality import DataQualityFinding, DataQualityReport
from core.ingestion.semantic_mapping import ColumnMapping, MappingValidator

from .models import (
    AuditFinding,
    AuditReport,
    AuditStatus,
    FindingSeverity,
)


_NUMERIC_TYPES = frozenset({"number", "currency", "percentage"})
_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AuditEngine:
    """Recalcula métricas desde el dataset sin invocar el motor analítico."""

    def __init__(self, mapping_validator: MappingValidator | None = None):
        self._mapping_validator = mapping_validator or MappingValidator()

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
        if not self._valid_dataset_lineage(dataset):
            findings.append(self._finding(
                "SOURCE_ROW_METADATA_INVALID",
                FindingSeverity.BLOCKING,
                "Los números de fila fuente no son positivos, únicos y crecientes.",
            ))
            return self._report(dataset, analysis_result, findings, 0, 0, 0)

        mapping_by_id = self._validate_mappings(dataset, mappings, findings)
        if mapping_by_id is None:
            return self._report(dataset, analysis_result, findings, dataset.row_count, 0, 0)

        column_indexes = {
            column.id: index for index, column in enumerate(dataset.columns)
        }
        if not self._valid_request(request, mapping_by_id):
            findings.append(self._finding(
                "REQUEST_INVALID",
                FindingSeverity.BLOCKING,
                "La solicitud no contiene agrupaciones y métricas válidas para los mappings confirmados.",
            ))
            return self._report(dataset, analysis_result, findings, dataset.row_count, 0, 0)

        self._check_source_identity(dataset, analysis_result, findings)
        self._check_row_counts(dataset, analysis_result, findings)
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

        expected_groups = self._expected_groups(dataset, request, column_indexes)
        actual_groups, grand_totals = self._index_result_records(
            analysis_result.records,
            request,
            findings,
        )
        self._check_group_coverage(
            dataset,
            request,
            expected_groups,
            actual_groups,
            grand_totals,
            findings,
        )

        checked_records = 0
        checked_metrics = 0
        for key, (dimensions, row_indexes) in expected_groups.items():
            record = actual_groups.get(key)
            if record is None:
                continue
            checked_records += 1
            checked_metrics += self._check_record_metrics(
                dataset,
                request,
                record,
                row_indexes,
                column_indexes,
                findings,
                scope=f"grupo {dimensions!r}",
            )

        if request.include_grand_total and len(grand_totals) == 1:
            total = grand_totals[0]
            checked_records += 1
            checked_metrics += self._check_record_metrics(
                dataset,
                request,
                total,
                list(range(dataset.row_count)),
                column_indexes,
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
            self._incorporate_quality_report(dataset, quality_report, findings)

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


    @staticmethod
    def _incorporate_quality_report(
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
                    and number in {row.source_row_number for row in dataset.rows}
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
                    and quality_finding.column_id in {column.id for column in dataset.columns}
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
            severity = (
                quality_finding.severity.casefold()
                if isinstance(quality_finding.severity, str)
                else None
            )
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
            row_numbers = (
                quality_finding.row_numbers
                if isinstance(quality_finding.row_numbers, tuple)
                and all(type(number) is int and number > 0 for number in quality_finding.row_numbers)
                else ()
            )
            evidence = (
                quality_finding.evidence
                if isinstance(quality_finding.evidence, tuple)
                and all(isinstance(item, str) for item in quality_finding.evidence)
                else ()
            )
            findings.append(AuditFinding(
                code=f"DATA_QUALITY_{normalized_code}",
                severity=severity,
                message=(
                    quality_finding.message
                    if isinstance(quality_finding.message, str)
                    else str(quality_finding.message)
                ),
                affected_row_numbers=row_numbers,
                column_id=(
                    quality_finding.column_id
                    if isinstance(quality_finding.column_id, str)
                    else None
                ),
                evidence=evidence,
            ))

    @staticmethod
    def _valid_dataset_lineage(dataset: Dataset) -> bool:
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

    def _validate_mappings(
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
            for mapping in mappings
        ):
            findings.append(self._finding(
                "MAPPING_INVALID",
                FindingSeverity.BLOCKING,
                "Los mappings deben ser una tupla de ColumnMapping.",
            ))
            return None
        validation = self._mapping_validator.validate(dataset, mappings)
        if not validation.valid:
            findings.append(self._finding(
                "MAPPING_INVALID",
                FindingSeverity.BLOCKING,
                "; ".join(validation.errors),
            ))
            return None
        return {mapping.column_id: mapping for mapping in mappings}

    @staticmethod
    def _valid_request(
        request: AnalysisRequest,
        mappings: dict[str, ColumnMapping],
    ) -> bool:
        if not isinstance(request, AnalysisRequest):
            return False
        if not isinstance(request.group_by, tuple) or not isinstance(request.metrics, tuple):
            return False
        if not request.metrics or not isinstance(request.include_grand_total, bool):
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
        return len(set(names)) == len(names)

    @staticmethod
    def _check_source_identity(dataset, result, findings):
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
    def _check_row_counts(dataset, result, findings):
        if (
            result.total_row_count != dataset.row_count
            or result.included_row_count != dataset.row_count
            or result.excluded_row_count != 0
            or result.included_row_count + result.excluded_row_count != result.total_row_count
        ):
            findings.append(AuditFinding(
                "ROW_COUNT_RECONCILIATION_FAILED",
                FindingSeverity.BLOCKING,
                "Los conteos del resultado no concilian con todas las filas conservadas del dataset. Esta versión no admite exclusiones.",
            ))

    @classmethod
    def _expected_groups(cls, dataset, request, column_indexes):
        if not request.group_by:
            return {(): ((), list(range(dataset.row_count)))}
        groups = {}
        for row_index, row in enumerate(dataset.rows):
            dimensions = tuple(
                row.values[column_indexes[column_id]]
                if column_indexes[column_id] < len(row.values)
                else None
                for column_id in request.group_by
            )
            key = tuple(cls._dimension_identity(value) for value in dimensions)
            if key not in groups:
                named_dimensions = tuple(zip(request.group_by, dimensions))
                groups[key] = [named_dimensions, []]
            groups[key][1].append(row_index)
        return {
            key: (tuple(dimensions), row_indexes)
            for key, (dimensions, row_indexes) in groups.items()
        }

    @staticmethod
    def _dimension_identity(value):
        return type(value).__name__, repr(value)

    @classmethod
    def _index_result_records(cls, records, request, findings):
        groups = {}
        totals = []
        for record in records:
            if type(record.is_grand_total) is not bool:
                findings.append(AuditFinding(
                    "ANALYSIS_RECORDS_INVALID",
                    FindingSeverity.BLOCKING,
                    "Un registro contiene un indicador de total general inválido.",
                ))
                continue
            if not isinstance(record.source_row_numbers, tuple) or any(
                type(number) is not int or number < 1
                for number in record.source_row_numbers
            ):
                findings.append(AuditFinding(
                    "ROW_LINEAGE_STRUCTURE_INVALID",
                    FindingSeverity.BLOCKING,
                    "Un registro contiene números de fila con estructura o tipo inválido.",
                ))
                continue
            if not isinstance(record.dimensions, tuple) or any(
                not isinstance(item, tuple)
                or len(item) != 2
                or not isinstance(item[0], str)
                for item in record.dimensions
            ):
                findings.append(AuditFinding(
                    "GROUP_DIMENSION_MISMATCH",
                    FindingSeverity.BLOCKING,
                    "Un registro contiene dimensiones con estructura inválida.",
                ))
                continue
            if record.is_grand_total:
                totals.append(record)
                continue
            actual_ids = tuple(column_id for column_id, _ in record.dimensions)
            if actual_ids != request.group_by:
                findings.append(AuditFinding(
                    "GROUP_DIMENSION_MISMATCH",
                    FindingSeverity.BLOCKING,
                    "Las dimensiones de un grupo no coinciden con las columnas solicitadas.",
                ))
                continue
            key = tuple(
                cls._dimension_identity(value) for _, value in record.dimensions
            )
            if key in groups:
                findings.append(AuditFinding(
                    "GROUP_DUPLICATED",
                    FindingSeverity.BLOCKING,
                    "El resultado contiene más de un registro para el mismo grupo.",
                ))
                continue
            groups[key] = record
        return groups, totals

    @classmethod
    def _check_group_coverage(
        cls,
        dataset,
        request,
        expected_groups,
        actual_groups,
        grand_totals,
        findings,
    ):
        expected_keys = set(expected_groups)
        actual_keys = set(actual_groups)
        if expected_keys - actual_keys:
            findings.append(AuditFinding(
                "GROUP_MISSING",
                FindingSeverity.BLOCKING,
                "Faltan grupos que sí existen en las filas fuente.",
            ))
        if actual_keys - expected_keys:
            findings.append(AuditFinding(
                "GROUP_UNEXPECTED",
                FindingSeverity.BLOCKING,
                "El resultado contiene grupos que no existen en las filas fuente.",
            ))

        expected_rows = tuple(row.source_row_number for row in dataset.rows)
        actual_rows = [
            row_number
            for record in actual_groups.values()
            for row_number in record.source_row_numbers
        ]
        seen = set()
        duplicated = []
        for row_number in actual_rows:
            if row_number in seen:
                duplicated.append(row_number)
            seen.add(row_number)
        unknown = set(actual_rows) - set(expected_rows)
        missing = set(expected_rows) - set(actual_rows)
        if duplicated:
            findings.append(AuditFinding(
                "ROW_LINEAGE_DUPLICATED",
                FindingSeverity.BLOCKING,
                "Una o más filas fuente aparecen en más de un grupo.",
                tuple(sorted(set(duplicated))),
            ))
        if missing or unknown:
            findings.append(AuditFinding(
                "ROW_LINEAGE_MISMATCH",
                FindingSeverity.BLOCKING,
                "El linaje de grupos no cubre exactamente las filas fuente incluidas.",
                tuple(sorted(missing | unknown)),
            ))

        source_rows_by_number = {
            row.source_row_number: row for row in dataset.rows
        }
        column_indexes = {
            column.id: index for index, column in enumerate(dataset.columns)
        }
        for record in actual_groups.values():
            mismatched_rows = []
            for column_id, expected_value in record.dimensions:
                column_index = column_indexes[column_id]
                for row_number in record.source_row_numbers:
                    source_row = source_rows_by_number.get(row_number)
                    if source_row is None:
                        continue
                    actual_value = (
                        source_row.values[column_index]
                        if column_index < len(source_row.values)
                        else None
                    )
                    if cls._dimension_identity(actual_value) != cls._dimension_identity(expected_value):
                        mismatched_rows.append(row_number)
            if mismatched_rows:
                findings.append(AuditFinding(
                    "GROUP_DIMENSION_MISMATCH",
                    FindingSeverity.BLOCKING,
                    "Las dimensiones declaradas para un grupo no coinciden con sus filas fuente.",
                    tuple(sorted(set(mismatched_rows))),
                ))

        for key in expected_keys & actual_keys:
            dimensions, row_indexes = expected_groups[key]
            record = actual_groups[key]
            expected_numbers = tuple(
                dataset.rows[index].source_row_number for index in row_indexes
            )
            if record.dimensions != dimensions:
                findings.append(AuditFinding(
                    "GROUP_DIMENSION_MISMATCH",
                    FindingSeverity.BLOCKING,
                    f"Las dimensiones del grupo {dimensions!r} no coinciden con los datos fuente.",
                    expected_numbers,
                ))
            if record.source_row_numbers != expected_numbers:
                findings.append(AuditFinding(
                    "ROW_LINEAGE_MISMATCH",
                    FindingSeverity.BLOCKING,
                    f"Las filas fuente del grupo {dimensions!r} no coinciden con el conjunto original.",
                    expected_numbers,
                ))

        if request.include_grand_total:
            if len(grand_totals) != 1:
                findings.append(AuditFinding(
                    "GRAND_TOTAL_MISSING",
                    FindingSeverity.BLOCKING,
                    "La solicitud exige exactamente un total general.",
                ))
            else:
                total = grand_totals[0]
                expected_dimensions = tuple((column_id, None) for column_id in request.group_by)
                if total.dimensions != expected_dimensions:
                    findings.append(AuditFinding(
                        "GRAND_TOTAL_DIMENSION_MISMATCH",
                        FindingSeverity.BLOCKING,
                        "Las dimensiones del total general no tienen la estructura esperada.",
                    ))
                if total.source_row_numbers != expected_rows:
                    findings.append(AuditFinding(
                        "GRAND_TOTAL_LINEAGE_MISMATCH",
                        FindingSeverity.BLOCKING,
                        "El total general no conserva todas las filas fuente.",
                        expected_rows,
                    ))
        elif grand_totals:
            findings.append(AuditFinding(
                "GRAND_TOTAL_UNEXPECTED",
                FindingSeverity.BLOCKING,
                "El resultado incluye un total general que no fue solicitado.",
            ))

    def _check_record_metrics(
        self,
        dataset,
        request,
        record,
        row_indexes,
        column_indexes,
        findings,
        *,
        scope,
    ):
        if not isinstance(record.metrics, tuple) or any(
            not isinstance(metric, MetricResult) for metric in record.metrics
        ):
            findings.append(AuditFinding(
                "METRIC_STRUCTURE_INVALID",
                FindingSeverity.BLOCKING,
                f"Las métricas de {scope} tienen una estructura inválida.",
            ))
            return 0

        actual_by_name = {}
        for metric in record.metrics:
            if not isinstance(metric.name, str) or not metric.name:
                findings.append(AuditFinding(
                    "METRIC_STRUCTURE_INVALID",
                    FindingSeverity.BLOCKING,
                    f"Una métrica de {scope} tiene un nombre inválido.",
                ))
                continue
            if metric.name in actual_by_name:
                findings.append(AuditFinding(
                    "METRIC_DUPLICATED",
                    FindingSeverity.BLOCKING,
                    f"La métrica {metric.name!r} está duplicada en {scope}.",
                ))
            actual_by_name[metric.name] = metric

        expected_names = {metric.name for metric in request.metrics}
        if expected_names - set(actual_by_name):
            findings.append(AuditFinding(
                "METRIC_MISSING",
                FindingSeverity.BLOCKING,
                f"Faltan métricas solicitadas en {scope}.",
            ))
        if set(actual_by_name) - expected_names:
            findings.append(AuditFinding(
                "METRIC_UNEXPECTED",
                FindingSeverity.BLOCKING,
                f"Hay métricas no solicitadas en {scope}.",
            ))

        checked = 0
        for definition in request.metrics:
            actual = actual_by_name.get(definition.name)
            if actual is None:
                continue
            try:
                value, non_null_count, null_count = self._recompute_metric(
                    dataset,
                    definition,
                    row_indexes,
                    column_indexes,
                )
            except NumericValueError as exc:
                findings.append(AuditFinding(
                    "NUMERIC_RECOMPUTATION_FAILED",
                    FindingSeverity.BLOCKING,
                    str(exc),
                    exc.row_numbers,
                ))
                continue

            checked += 1
            if (
                actual.label != definition.label
                or actual.operation is not definition.operation
            ):
                findings.append(AuditFinding(
                    "METRIC_DEFINITION_MISMATCH",
                    FindingSeverity.BLOCKING,
                    f"La definición de la métrica {definition.name!r} no coincide con la solicitud.",
                ))
            if not self._same_typed_value(actual.value, value):
                findings.append(AuditFinding(
                    "METRIC_VALUE_MISMATCH",
                    FindingSeverity.BLOCKING,
                    f"El valor de {definition.name!r} no coincide con la recomputación independiente en {scope}.",
                ))
            if actual.non_null_count != non_null_count or actual.null_count != null_count:
                findings.append(AuditFinding(
                    "METRIC_COUNT_MISMATCH",
                    FindingSeverity.BLOCKING,
                    f"Los conteos de valores presentes y vacíos para {definition.name!r} no concilian en {scope}.",
                ))
            if null_count:
                findings.append(AuditFinding(
                    "METRIC_NULL_VALUES",
                    FindingSeverity.WARNING,
                    f"La métrica {definition.name!r} contiene {null_count} valor(es) vacío(s) en {scope}; no se trataron como cero.",
                ))
            if (
                definition.operation is not MetricOperation.COUNT
                and non_null_count == 0
            ):
                findings.append(AuditFinding(
                    "METRIC_NO_VALUES",
                    FindingSeverity.WARNING,
                    f"La métrica {definition.name!r} no tiene valores fuente para calcularse en {scope}; se conserva como nula.",
                ))
        return checked

    @staticmethod
    def _same_typed_value(actual, expected) -> bool:
        if expected is None:
            return actual is None
        if isinstance(expected, Decimal):
            return isinstance(actual, Decimal) and actual == expected
        if type(expected) is int:
            return type(actual) is int and actual == expected
        return type(actual) is type(expected) and actual == expected

    @staticmethod
    def _recompute_metric(dataset, metric, row_indexes, column_indexes):
        if metric.operation is MetricOperation.COUNT:
            if metric.column_id is None:
                count = len(row_indexes)
                return count, count, 0
            column_index = column_indexes[metric.column_id]
            count = sum(
                not is_empty_value(
                    dataset.rows[index].values[column_index]
                    if column_index < len(dataset.rows[index].values)
                    else None
                )
                for index in row_indexes
            )
            return count, count, len(row_indexes) - count

        column_index = column_indexes[metric.column_id]
        values = []
        invalid_rows = []
        reasons = []
        for index in row_indexes:
            row = dataset.rows[index]
            raw_value = row.values[column_index] if column_index < len(row.values) else None
            try:
                parsed = parse_decimal(raw_value)
            except DecimalInputError as exc:
                invalid_rows.append(row.source_row_number)
                reasons.append(f"fila {row.source_row_number}: {exc}")
                continue
            if parsed is not None:
                values.append(parsed)
        if invalid_rows:
            raise NumericValueError(
                metric.column_id,
                tuple(invalid_rows),
                tuple(reasons),
            )

        non_null_count = len(values)
        null_count = len(row_indexes) - non_null_count
        if not values:
            value = None
        elif metric.operation is MetricOperation.SUM:
            with localcontext() as context:
                context.prec = DECIMAL_CONTEXT_PRECISION
                value = sum(values, Decimal(0))
        elif metric.operation is MetricOperation.AVERAGE:
            with localcontext() as context:
                context.prec = DECIMAL_CONTEXT_PRECISION
                value = sum(values, Decimal(0)) / Decimal(len(values))
        elif metric.operation is MetricOperation.MIN:
            value = min(values)
        else:
            value = max(values)
        return value, non_null_count, null_count
