"""Contratos tipados para resultados analíticos deterministas."""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class FilterOperator(str, Enum):
    EQUALS = "equals"
    NOT_EQUALS = "not_equals"
    CONTAINS = "contains"
    IS_EMPTY = "is_empty"
    IS_NOT_EMPTY = "is_not_empty"


class MetricOperation(str, Enum):
    SUM = "sum"
    COUNT = "count"
    AVERAGE = "average"
    MIN = "min"
    MAX = "max"


@dataclass(frozen=True)
class MetricDefinition:
    """Métrica solicitada. COUNT puede contar filas completas con column_id=None."""

    name: str
    label: str
    operation: MetricOperation
    column_id: str | None = None


@dataclass(frozen=True)
class FilterCondition:
    """Condición de filtro confirmada para una columna semántica."""

    column_id: str
    operator: FilterOperator
    value: object | None = None


@dataclass(frozen=True)
class AnalysisRequest:
    """Solicitud declarativa de filtros, agrupaciones y métricas."""

    group_by: tuple[str, ...]
    metrics: tuple[MetricDefinition, ...]
    include_grand_total: bool = False
    filters: tuple[FilterCondition, ...] = ()


@dataclass(frozen=True)
class MetricResult:
    name: str
    label: str
    operation: MetricOperation
    value: Decimal | int | None
    non_null_count: int
    null_count: int
    currency: str | None = None


@dataclass(frozen=True)
class AggregateRecord:
    """Un grupo agregado y las filas fuente exactas que lo componen."""

    dimensions: tuple[tuple[str, object], ...]
    metrics: tuple[MetricResult, ...]
    source_row_numbers: tuple[int, ...]
    is_grand_total: bool = False

    def metric(self, name: str) -> MetricResult:
        for metric in self.metrics:
            if metric.name == name:
                return metric
        raise KeyError(f"No existe la métrica {name!r} en este registro.")


@dataclass(frozen=True)
class AnalysisResult:
    source_name: str
    source_sha256: str
    sheet_name: str
    header_row_number: int
    calculation_policy_version: str
    total_row_count: int
    included_row_count: int
    excluded_row_count: int
    records: tuple[AggregateRecord, ...]
    warnings: tuple[str, ...] = ()
    applied_filters: tuple[FilterCondition, ...] = ()
