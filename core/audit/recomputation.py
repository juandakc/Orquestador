"""Recomputación alternativa de métricas para auditoría."""

from decimal import Decimal, localcontext

from core.analytics.decimal_policy import (
    DECIMAL_CONTEXT_PRECISION,
    DecimalInputError,
    is_empty_value,
    parse_decimal,
)
from core.analytics.errors import NumericValueError
from core.analytics.models import MetricOperation, MetricResult

from .models import AuditFinding, FindingSeverity


class AuditRecalculator:
    @classmethod
    def check_record_metrics(
        cls,
        dataset,
        request,
        record,
        row_indexes,
        column_indexes,
        mappings,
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
                value, non_null_count, null_count = cls.recompute_metric(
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
            expected_currency = (
                mappings[definition.column_id].currency
                if definition.operation is not MetricOperation.COUNT
                and mappings[definition.column_id].semantic_type == "currency"
                else None
            )
            if actual.currency != expected_currency:
                findings.append(AuditFinding(
                    "METRIC_CURRENCY_MISMATCH",
                    FindingSeverity.BLOCKING,
                    f"La moneda de la métrica {definition.name!r} no coincide con el mapping confirmado.",
                ))
            if (
                actual.label != definition.label
                or actual.operation is not definition.operation
            ):
                findings.append(AuditFinding(
                    "METRIC_DEFINITION_MISMATCH",
                    FindingSeverity.BLOCKING,
                    f"La definición de la métrica {definition.name!r} no coincide con la solicitud.",
                ))
            if not cls.same_typed_value(actual.value, value):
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
    def same_typed_value(actual, expected) -> bool:
        if expected is None:
            return actual is None
        if isinstance(expected, Decimal):
            return isinstance(actual, Decimal) and actual == expected
        if type(expected) is int:
            return type(actual) is int and actual == expected
        return type(actual) is type(expected) and actual == expected

    @staticmethod
    def recompute_metric(dataset, metric, row_indexes, column_indexes):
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
