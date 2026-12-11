"""Contratos tipados para resultados analíticos deterministas."""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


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
class AnalysisRequest:
    """Solicitud declarativa de agrupaciones y métricas."""

    group_by: tuple[str, ...]
    metrics: tuple[MetricDefinition, ...]
    include_grand_total: bool = False


@dataclass(frozen=True)
class MetricResult:
    name: str
    label: str
    operation: MetricOperation
    value: Decimal | int | None
    non_null_count: int
    null_count: int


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
