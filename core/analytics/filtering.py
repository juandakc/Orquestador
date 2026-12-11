"""Evaluación tipada de filtros confirmados sobre filas fuente."""

from datetime import date, datetime
from decimal import Decimal

from core.ingestion.dataset import Dataset
from core.ingestion.semantic_mapping import ColumnMapping

from .decimal_policy import DecimalInputError, is_empty_value, parse_decimal
from .errors import AnalysisRequestError, FilterEvaluationError
from .models import FilterCondition, FilterOperator


_NUMERIC_TYPES = frozenset({"number", "currency", "percentage"})
_TEXT_TYPES = frozenset({"text", "identifier", "payment_status"})
_COMPARISON_OPERATORS = frozenset({
    FilterOperator.EQUALS,
    FilterOperator.NOT_EQUALS,
})


class FilterEvaluator:
    """Aplica condiciones AND y nunca descarta datos inválidos silenciosamente."""

    @classmethod
    def validate(
        cls,
        filters: tuple[FilterCondition, ...],
        mappings: dict[str, ColumnMapping],
    ) -> None:
        if not isinstance(filters, tuple):
            raise AnalysisRequestError("Los filtros deben proporcionarse como una tupla.")

        for condition in filters:
            if not isinstance(condition, FilterCondition):
                raise AnalysisRequestError("Cada filtro debe ser una instancia de FilterCondition.")
            if not isinstance(condition.column_id, str):
                raise AnalysisRequestError("Cada filtro debe identificar una columna.")
            mapping = mappings.get(condition.column_id)
            if mapping is None or mapping.role == "ignore":
                raise AnalysisRequestError(
                    f"El filtro usa una columna sin semántica confirmada: {condition.column_id!r}."
                )
            if not isinstance(condition.operator, FilterOperator):
                raise AnalysisRequestError("El operador de filtro no está soportado.")

            if condition.operator in {FilterOperator.IS_EMPTY, FilterOperator.IS_NOT_EMPTY}:
                if condition.value is not None:
                    raise AnalysisRequestError(
                        "Los filtros de vacío/no vacío no deben incluir un valor."
                    )
                continue
            if is_empty_value(condition.value):
                raise AnalysisRequestError(
                    "Los filtros de comparación requieren un valor explícito; usa IS_EMPTY para buscar vacíos."
                )

            semantic_type = mapping.semantic_type
            if semantic_type in _NUMERIC_TYPES:
                if condition.operator not in _COMPARISON_OPERATORS:
                    raise AnalysisRequestError(
                        "Las columnas numéricas solo admiten igualdad o desigualdad en esta versión."
                    )
                try:
                    parse_decimal(condition.value)
                except DecimalInputError as exc:
                    raise AnalysisRequestError(
                        f"El valor del filtro numérico no es inequívoco: {exc}"
                    ) from exc
            elif semantic_type in {"date", "datetime"}:
                if condition.operator not in _COMPARISON_OPERATORS:
                    raise AnalysisRequestError(
                        "Las fechas solo admiten igualdad o desigualdad en esta versión."
                    )
                try:
                    cls._normalize_date(condition.value, semantic_type)
                except ValueError as exc:
                    raise AnalysisRequestError(
                        f"El valor del filtro de fecha no tiene formato ISO válido: {exc}"
                    ) from exc
            elif semantic_type == "boolean":
                if condition.operator not in _COMPARISON_OPERATORS or type(condition.value) is not bool:
                    raise AnalysisRequestError(
                        "Las columnas booleanas requieren igualdad/desigualdad y un valor booleano."
                    )
            elif semantic_type in _TEXT_TYPES:
                if condition.operator not in {
                    FilterOperator.EQUALS,
                    FilterOperator.NOT_EQUALS,
                    FilterOperator.CONTAINS,
                }:
                    raise AnalysisRequestError(
                        "El operador no es compatible con columnas de texto o identificadores."
                    )
                if semantic_type != "identifier" and not isinstance(condition.value, str):
                    raise AnalysisRequestError("El valor del filtro de texto debe ser una cadena.")
                if semantic_type == "identifier" and (
                    isinstance(condition.value, bool)
                    or not isinstance(condition.value, (str, int))
                ):
                    raise AnalysisRequestError(
                        "El valor de un filtro de identificador debe ser texto o entero."
                    )
            else:
                raise AnalysisRequestError(
                    f"El tipo semántico {semantic_type!r} no admite filtros."
                )

    @classmethod
    def select_rows(
        cls,
        dataset: Dataset,
        mappings: dict[str, ColumnMapping],
        filters: tuple[FilterCondition, ...],
    ) -> tuple[int, ...]:
        cls.validate(filters, mappings)
        if not filters:
            return tuple(range(dataset.row_count))

        column_indexes = {
            column.id: index for index, column in enumerate(dataset.columns)
        }
        prepared = []
        for condition in filters:
            mapping = mappings[condition.column_id]
            prepared_value = cls._prepare_filter_value(condition, mapping)
            prepared.append((condition, mapping, column_indexes[condition.column_id], prepared_value))

        included = []
        invalid_by_column: dict[str, list[tuple[int, str]]] = {}
        for row_index, row in enumerate(dataset.rows):
            matches_all = True
            for condition, mapping, column_index, expected in prepared:
                value = row.values[column_index] if column_index < len(row.values) else None
                try:
                    matches = cls._matches(value, condition, mapping, expected)
                except (DecimalInputError, ValueError, TypeError) as exc:
                    invalid_by_column.setdefault(condition.column_id, []).append(
                        (row.source_row_number, str(exc))
                    )
                    matches_all = False
                    break
                if not matches:
                    matches_all = False
                    break
            if matches_all:
                included.append(row_index)

        if invalid_by_column:
            column_id, invalid_values = next(iter(invalid_by_column.items()))
            raise FilterEvaluationError(
                column_id,
                tuple(row_number for row_number, _ in invalid_values),
                tuple(f"fila {row_number}: {reason}" for row_number, reason in invalid_values),
            )
        return tuple(included)

    @classmethod
    def _prepare_filter_value(cls, condition, mapping):
        if condition.operator in {FilterOperator.IS_EMPTY, FilterOperator.IS_NOT_EMPTY}:
            return None
        if mapping.semantic_type in _NUMERIC_TYPES:
            return parse_decimal(condition.value)
        if mapping.semantic_type in {"date", "datetime"}:
            return cls._normalize_date(condition.value, mapping.semantic_type)
        if mapping.semantic_type == "boolean":
            return condition.value
        return cls._normalize_text(condition.value)

    @classmethod
    def _matches(cls, value, condition, mapping, expected):
        operator = condition.operator
        if operator is FilterOperator.IS_EMPTY:
            return is_empty_value(value)
        if operator is FilterOperator.IS_NOT_EMPTY:
            return not is_empty_value(value)
        if is_empty_value(value):
            return False

        semantic_type = mapping.semantic_type
        if semantic_type in _NUMERIC_TYPES:
            actual = parse_decimal(value)
        elif semantic_type in {"date", "datetime"}:
            actual = cls._normalize_date(value, semantic_type)
        elif semantic_type == "boolean":
            if type(value) is not bool:
                raise ValueError("el dato fuente no es booleano")
            actual = value
        else:
            actual = cls._normalize_text(value)

        if operator is FilterOperator.EQUALS:
            return actual == expected
        if operator is FilterOperator.NOT_EQUALS:
            return actual != expected
        return expected in actual

    @staticmethod
    def _normalize_text(value: object) -> str:
        return " ".join(str(value).strip().casefold().split())

    @staticmethod
    def _normalize_date(value: object, semantic_type: str) -> str:
        if semantic_type == "date":
            if isinstance(value, datetime):
                return value.date().isoformat()
            if isinstance(value, date):
                return value.isoformat()
            if isinstance(value, str):
                return date.fromisoformat(value.strip()).isoformat()
            raise ValueError("se esperaba una fecha ISO")
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, str):
            return datetime.fromisoformat(value.strip()).isoformat()
        raise ValueError("se esperaba una fecha y hora ISO")
