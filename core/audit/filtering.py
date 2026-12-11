"""Evaluación independiente de filtros para la auditoría."""

from datetime import date, datetime

from core.analytics.decimal_policy import DecimalInputError, is_empty_value, parse_decimal
from core.analytics.errors import FilterEvaluationError
from core.analytics.models import FilterCondition, FilterOperator
from core.ingestion.dataset import Dataset
from core.ingestion.semantic_mapping import ColumnMapping


_NUMERIC_TYPES = frozenset({"number", "currency", "percentage"})
_TEXT_TYPES = frozenset({"text", "identifier", "payment_status"})


class AuditFilterEvaluator:
    """Vuelve a aplicar filtros desde la fuente sin usar FilterEvaluator."""

    @classmethod
    def select_rows(
        cls,
        dataset: Dataset,
        mappings: dict[str, ColumnMapping],
        filters: tuple[FilterCondition, ...],
    ) -> tuple[int, ...]:
        if not filters:
            return tuple(range(dataset.row_count))
        indexes = {column.id: index for index, column in enumerate(dataset.columns)}
        prepared = []
        for condition in filters:
            mapping = mappings[condition.column_id]
            prepared.append((
                condition,
                mapping,
                indexes[condition.column_id],
                cls._prepare_value(condition, mapping),
            ))

        included = []
        invalid_by_column: dict[str, list[tuple[int, str]]] = {}
        for row_index, row in enumerate(dataset.rows):
            accepted = True
            for condition, mapping, column_index, expected in prepared:
                value = row.values[column_index] if column_index < len(row.values) else None
                try:
                    matches = cls._matches(value, condition, mapping, expected)
                except (DecimalInputError, ValueError, TypeError) as exc:
                    invalid_by_column.setdefault(condition.column_id, []).append(
                        (row.source_row_number, str(exc))
                    )
                    accepted = False
                    break
                if not matches:
                    accepted = False
                    break
            if accepted:
                included.append(row_index)

        if invalid_by_column:
            column_id, invalid = next(iter(invalid_by_column.items()))
            raise FilterEvaluationError(
                column_id,
                tuple(number for number, _ in invalid),
                tuple(f"fila {number}: {reason}" for number, reason in invalid),
            )
        return tuple(included)

    @classmethod
    def _prepare_value(cls, condition, mapping):
        if condition.operator in {FilterOperator.IS_EMPTY, FilterOperator.IS_NOT_EMPTY}:
            return None
        if mapping.semantic_type in _NUMERIC_TYPES:
            return parse_decimal(condition.value)
        if mapping.semantic_type in {"date", "datetime"}:
            return cls._date_key(condition.value, mapping.semantic_type)
        if mapping.semantic_type == "boolean":
            return condition.value
        return cls._text_key(condition.value)

    @classmethod
    def _matches(cls, value, condition, mapping, expected):
        if condition.operator is FilterOperator.IS_EMPTY:
            return is_empty_value(value)
        if condition.operator is FilterOperator.IS_NOT_EMPTY:
            return not is_empty_value(value)
        if is_empty_value(value):
            return False

        if mapping.semantic_type in _NUMERIC_TYPES:
            actual = parse_decimal(value)
        elif mapping.semantic_type in {"date", "datetime"}:
            actual = cls._date_key(value, mapping.semantic_type)
        elif mapping.semantic_type == "boolean":
            if type(value) is not bool:
                raise ValueError("la fuente contiene un valor no booleano")
            actual = value
        else:
            actual = cls._text_key(value)

        if condition.operator is FilterOperator.EQUALS:
            return actual == expected
        if condition.operator is FilterOperator.NOT_EQUALS:
            return actual != expected
        return expected in actual

    @staticmethod
    def _text_key(value: object) -> str:
        return " ".join(str(value).strip().casefold().split())

    @staticmethod
    def _date_key(value: object, semantic_type: str) -> str:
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
