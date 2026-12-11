"""Motor analítico determinista con Decimal estricto y linaje de filas."""

import re
from datetime import date, datetime
from decimal import Decimal

from core.ingestion.dataset import Dataset
from core.ingestion.semantic_mapping import ColumnMapping, MappingValidator

from .decimal_policy import (
    DECIMAL_POLICY_VERSION,
    DecimalInputError,
    decimal_average,
    decimal_sum,
    is_empty_value,
    parse_decimal,
)
from .errors import (
    AnalysisRequestError,
    FilterEvaluationError,
    DatasetIntegrityError,
    MappingValidationError,
    NumericValueError,
)
from .models import (
    AggregateRecord,
    AnalysisRequest,
    AnalysisResult,
    MetricDefinition,
    MetricOperation,
    MetricResult,
)
from .filtering import FilterEvaluator


_NUMERIC_TYPES = frozenset({"number", "currency", "percentage"})
_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")


class AnalysisEngine:
    """Calcula métricas sin depender de IA y sin descartar valores inválidos."""

    def __init__(self, mapping_validator: MappingValidator | None = None):
        self._mapping_validator = mapping_validator or MappingValidator()

    def analyze(
        self,
        dataset: Dataset,
        mappings: tuple[ColumnMapping, ...],
        request: AnalysisRequest,
    ) -> AnalysisResult:
        self._validate_dataset(dataset)
        mapping_by_id = self._validate_mappings(dataset, mappings)
        column_indexes = {
            column.id: index for index, column in enumerate(dataset.columns)
        }
        self._validate_request(request, mapping_by_id)
        included_row_indexes = FilterEvaluator.select_rows(
            dataset,
            mapping_by_id,
            request.filters,
        )

        numeric_columns = tuple(dict.fromkeys(
            metric.column_id
            for metric in request.metrics
            if metric.operation is not MetricOperation.COUNT
        ))
        numeric_values = {
            column_id: self._parse_numeric_column(
                dataset,
                column_indexes[column_id],
                included_row_indexes,
            )
            for column_id in numeric_columns
        }

        groups = self._group_rows(
            dataset,
            request,
            column_indexes,
            included_row_indexes,
        )
        records = []
        warnings = list(dataset.warnings)
        if dataset.blank_row_count:
            warnings.append(
                f"El dataset conserva {dataset.blank_row_count} fila(s) vacía(s); "
                "no se eliminaron durante la preparación."
            )
        if len(included_row_indexes) < dataset.row_count:
            warnings.append(
                f"Los filtros confirmados excluyeron {dataset.row_count - len(included_row_indexes)} "
                f"de {dataset.row_count} filas."
            )
        if not included_row_indexes:
            warnings.append("Los filtros no seleccionaron ninguna fila.")
        for dimensions, row_indexes in groups:
            record = self._aggregate_group(
                dataset,
                request,
                dimensions,
                row_indexes,
                column_indexes,
                numeric_values,
                mapping_by_id,
                warnings,
            )
            records.append(record)

        if request.include_grand_total:
            total = self._aggregate_group(
                dataset,
                request,
                tuple((column_id, None) for column_id in request.group_by),
                list(included_row_indexes),
                column_indexes,
                numeric_values,
                mapping_by_id,
                warnings,
                is_grand_total=True,
            )
            records.append(total)

        return AnalysisResult(
            source_name=dataset.source_name,
            source_sha256=dataset.source_sha256,
            sheet_name=dataset.sheet_name,
            header_row_number=dataset.header_row_number,
            calculation_policy_version=DECIMAL_POLICY_VERSION,
            total_row_count=dataset.row_count,
            included_row_count=len(included_row_indexes),
            excluded_row_count=dataset.row_count - len(included_row_indexes),
            records=tuple(records),
            warnings=tuple(dict.fromkeys(warnings)),
            applied_filters=request.filters,
        )

    @staticmethod
    def _validate_dataset(dataset: Dataset) -> None:
        if not isinstance(dataset, Dataset):
            raise DatasetIntegrityError("El motor requiere un Dataset validado.")
        column_ids = [column.id for column in dataset.columns]
        if len(set(column_ids)) != len(column_ids):
            raise DatasetIntegrityError("El dataset contiene identificadores de columna duplicados.")
        previous = 0
        for row in dataset.rows:
            number = row.source_row_number
            if type(number) is not int or number < 1 or number <= previous:
                raise DatasetIntegrityError(
                    "Los números de fila de origen deben ser enteros positivos, únicos y crecientes."
                )
            previous = number

    def _validate_mappings(
        self,
        dataset: Dataset,
        mappings: tuple[ColumnMapping, ...],
    ) -> dict[str, ColumnMapping]:
        if not isinstance(mappings, tuple) or any(
            not isinstance(mapping, ColumnMapping) for mapping in mappings
        ):
            raise MappingValidationError(("Los mappings deben ser una tupla de ColumnMapping.",))
        validation = self._mapping_validator.validate(dataset, mappings)
        if not validation.valid:
            raise MappingValidationError(validation.errors)
        return {mapping.column_id: mapping for mapping in mappings}

    @staticmethod
    def _validate_request(
        request: AnalysisRequest,
        mappings: dict[str, ColumnMapping],
    ) -> None:
        if not isinstance(request, AnalysisRequest):
            raise AnalysisRequestError("La solicitud debe ser una instancia de AnalysisRequest.")
        if not isinstance(request.group_by, tuple) or not isinstance(request.metrics, tuple):
            raise AnalysisRequestError("Las agrupaciones y métricas deben ser tuplas.")
        if not request.metrics:
            raise AnalysisRequestError("La solicitud debe incluir al menos una métrica.")
        FilterEvaluator.validate(request.filters, mappings)
        if not isinstance(request.include_grand_total, bool):
            raise AnalysisRequestError("La opción de total general debe ser booleana.")
        if request.include_grand_total and not request.group_by:
            raise AnalysisRequestError(
                "El total general solo se puede agregar cuando existen agrupaciones."
            )
        if any(not isinstance(column_id, str) for column_id in request.group_by):
            raise AnalysisRequestError("Los identificadores de agrupación deben ser texto.")
        if len(set(request.group_by)) != len(request.group_by):
            raise AnalysisRequestError("La solicitud repite columnas de agrupación.")

        for column_id in request.group_by:
            mapping = mappings.get(column_id)
            if mapping is None:
                raise AnalysisRequestError(
                    f"La agrupación usa una columna sin mapping: {column_id!r}."
                )
            if mapping.role not in {"dimension", "identifier"}:
                raise AnalysisRequestError(
                    f"La columna {column_id!r} debe mapearse como dimensión o identificador para agrupar."
                )

        names = []
        for metric in request.metrics:
            if not isinstance(metric, MetricDefinition):
                raise AnalysisRequestError("Cada métrica debe ser una instancia de MetricDefinition.")
            if (
                not isinstance(metric.name, str)
                or not _NAME_PATTERN.fullmatch(metric.name)
                or not isinstance(metric.label, str)
                or not metric.label.strip()
            ):
                raise AnalysisRequestError(
                    "Cada métrica requiere un nombre snake_case y una etiqueta no vacía."
                )
            if not isinstance(metric.operation, MetricOperation):
                raise AnalysisRequestError(f"La operación de {metric.name!r} no es válida.")
            names.append(metric.name)
            if metric.operation is MetricOperation.COUNT and metric.column_id is None:
                continue
            if not isinstance(metric.column_id, str):
                raise AnalysisRequestError(
                    f"La métrica {metric.name!r} requiere una columna válida."
                )
            mapping = mappings.get(metric.column_id)
            if mapping is None or mapping.role == "ignore":
                raise AnalysisRequestError(
                    f"La métrica {metric.name!r} usa una columna sin semántica analítica."
                )
            if metric.operation is not MetricOperation.COUNT:
                if mapping.role != "measure" or mapping.semantic_type not in _NUMERIC_TYPES:
                    raise AnalysisRequestError(
                        f"La métrica {metric.name!r} requiere una columna numérica mapeada como medida."
                    )
        if len(set(names)) != len(names):
            raise AnalysisRequestError("La solicitud repite nombres de métricas.")

    @staticmethod
    def _parse_numeric_column(
        dataset: Dataset,
        column_index: int,
        included_row_indexes: tuple[int, ...],
    ) -> tuple[Decimal | None, ...]:
        parsed = [None] * dataset.row_count
        invalid_rows = []
        reasons = []
        column_id = dataset.columns[column_index].id
        for row_index in included_row_indexes:
            row = dataset.rows[row_index]
            value = row.values[column_index] if column_index < len(row.values) else None
            try:
                parsed[row_index] = parse_decimal(value)
            except DecimalInputError as exc:
                invalid_rows.append(row.source_row_number)
                reasons.append(f"fila {row.source_row_number}: {exc}")
        if invalid_rows:
            raise NumericValueError(
                column_id,
                tuple(invalid_rows),
                tuple(reasons),
            )
        return tuple(parsed)

    @classmethod
    def _group_rows(
        cls,
        dataset: Dataset,
        request: AnalysisRequest,
        column_indexes: dict[str, int],
        included_row_indexes: tuple[int, ...],
    ) -> list[tuple[tuple[tuple[str, object], ...], list[int]]]:
        if not request.group_by:
            return [((), list(included_row_indexes))]

        groups = {}
        for row_index in included_row_indexes:
            row = dataset.rows[row_index]
            values = tuple(
                row.values[column_indexes[column_id]]
                if column_indexes[column_id] < len(row.values)
                else None
                for column_id in request.group_by
            )
            key = tuple(cls._group_identity(value) for value in values)
            if key not in groups:
                dimensions = tuple(zip(request.group_by, values))
                groups[key] = [dimensions, []]
            groups[key][1].append(row_index)

        ordered = sorted(
            groups.values(),
            key=lambda group: tuple(cls._sort_value(value) for _, value in group[0]),
        )
        return [(tuple(dimensions), row_indexes) for dimensions, row_indexes in ordered]

    @staticmethod
    def _group_identity(value: object) -> tuple[str, str]:
        return type(value).__name__, repr(value)

    @staticmethod
    def _sort_value(value: object):
        if value is None:
            return 0, ""
        if isinstance(value, bool):
            return 1, int(value)
        if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
            return 2, Decimal(str(value))
        if isinstance(value, (date, datetime)):
            return 3, value.isoformat()
        return 4, " ".join(str(value).casefold().split())

    @classmethod
    def _aggregate_group(
        cls,
        dataset: Dataset,
        request: AnalysisRequest,
        dimensions: tuple[tuple[str, object], ...],
        row_indexes: list[int],
        column_indexes: dict[str, int],
        numeric_values: dict[str, tuple[Decimal | None, ...]],
        mappings: dict[str, ColumnMapping],
        warnings: list[str],
        *,
        is_grand_total: bool = False,
    ) -> AggregateRecord:
        results = []
        for metric in request.metrics:
            if metric.operation is MetricOperation.COUNT:
                if metric.column_id is None:
                    count = len(row_indexes)
                    null_count = 0
                else:
                    column_index = column_indexes[metric.column_id]
                    count = sum(
                        not is_empty_value(
                            dataset.rows[index].values[column_index]
                            if column_index < len(dataset.rows[index].values)
                            else None
                        )
                        for index in row_indexes
                    )
                    null_count = len(row_indexes) - count
                value = count
                non_null_count = count
            else:
                values = numeric_values[metric.column_id]
                numbers = [values[index] for index in row_indexes if values[index] is not None]
                non_null_count = len(numbers)
                null_count = len(row_indexes) - non_null_count
                if not numbers:
                    value = None
                    warning_scope = "total general" if is_grand_total else repr(dimensions)
                    warnings.append(
                        f"No hay valores numéricos para {metric.label!r} en {warning_scope}; "
                        "el resultado se conserva como nulo."
                    )
                elif metric.operation is MetricOperation.SUM:
                    value = decimal_sum(numbers)
                elif metric.operation is MetricOperation.AVERAGE:
                    value = decimal_average(numbers)
                elif metric.operation is MetricOperation.MIN:
                    value = min(numbers)
                else:
                    value = max(numbers)
            if null_count:
                warnings.append(
                    f"La métrica {metric.label!r} tiene {null_count} valor(es) vacío(s) "
                    "en el grupo; no se interpretaron como cero."
                )
            results.append(
                MetricResult(
                    name=metric.name,
                    label=metric.label,
                    operation=metric.operation,
                    value=value,
                    non_null_count=non_null_count,
                    null_count=null_count,
                    currency=(
                        mappings[metric.column_id].currency
                        if metric.operation is not MetricOperation.COUNT
                        and mappings[metric.column_id].semantic_type == "currency"
                        else None
                    ),
                )
            )

        source_rows = tuple(
            dataset.rows[index].source_row_number for index in row_indexes
        )
        return AggregateRecord(
            dimensions=dimensions,
            metrics=tuple(results),
            source_row_numbers=source_rows,
            is_grand_total=is_grand_total,
        )
