"""Perfilado determinista y descriptivo de columnas de un dataset."""

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from .dataset import Dataset


@dataclass(frozen=True)
class ColumnProfile:
    column_id: str
    label: str
    non_empty_count: int
    null_count: int
    unique_count: int
    observed_types: tuple[tuple[str, int], ...]
    dominant_type: str
    type_consistency: float
    examples: tuple[str, ...]
    formula_count: int
    numeric_min: Decimal | None
    numeric_max: Decimal | None
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class DatasetProfile:
    source_name: str
    sheet_name: str
    row_count: int
    blank_row_count: int
    columns: tuple[ColumnProfile, ...]
    warnings: tuple[str, ...]


class DatasetProfiler:
    """Describe tipos observados y calidad; no convierte ni corrige valores fuente."""

    EXAMPLE_LIMIT = 5
    DOMINANT_TYPE_THRESHOLD = 0.80

    @staticmethod
    def _is_empty(value: object) -> bool:
        return value is None or (isinstance(value, str) and not value.strip())

    @classmethod
    def _type_name(cls, value: object) -> str:
        if isinstance(value, bool):
            return "boolean"
        if isinstance(value, datetime):
            return "datetime"
        if isinstance(value, date):
            return "date"
        if isinstance(value, (int, float, Decimal)):
            return "numeric"
        if isinstance(value, str) and value.startswith("="):
            return "formula"
        if isinstance(value, str):
            return "text"
        return type(value).__name__

    @staticmethod
    def _numeric_decimal(value: object) -> Decimal | None:
        if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
            return None
        try:
            number = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, ValueError):
            return None
        return number if number.is_finite() else None

    @staticmethod
    def _distinct_key(value: object) -> tuple[str, str]:
        if isinstance(value, (datetime, date)):
            return type(value).__name__, value.isoformat()
        return type(value).__name__, repr(value)

    def _profile_column(self, dataset: Dataset, column_index: int) -> ColumnProfile:
        column = dataset.columns[column_index]
        type_counts = Counter()
        distinct_values = set()
        examples = []
        numeric_values = []
        null_count = 0
        non_empty_count = 0
        formula_count = 0
        non_finite_numeric_count = 0

        for row in dataset.rows:
            value = row.values[column_index] if column_index < len(row.values) else None
            if self._is_empty(value):
                null_count += 1
                continue

            non_empty_count += 1
            value_type = self._type_name(value)
            type_counts[value_type] += 1
            distinct_values.add(self._distinct_key(value))
            if len(examples) < self.EXAMPLE_LIMIT:
                examples.append(str(value))
            if value_type == "formula":
                formula_count += 1
            if value_type == "numeric":
                numeric_value = self._numeric_decimal(value)
                if numeric_value is None:
                    non_finite_numeric_count += 1
                else:
                    numeric_values.append(numeric_value)

        ordered_types = tuple(sorted(type_counts.items(), key=lambda item: (-item[1], item[0])))
        if not type_counts:
            dominant_type = "empty"
            type_consistency = 0.0
        else:
            dominant_count = ordered_types[0][1]
            type_consistency = dominant_count / non_empty_count
            dominant_type = (
                ordered_types[0][0]
                if type_consistency >= self.DOMINANT_TYPE_THRESHOLD
                else "mixed"
            )

        warnings = []
        if len(type_counts) > 1:
            warnings.append("La columna contiene tipos mixtos; no se deben convertir automáticamente.")
        if formula_count:
            warnings.append(
                f"Se detectaron {formula_count} fórmula(s); no se evaluaron durante el perfilado."
            )
        if non_finite_numeric_count:
            warnings.append(
                f"Se detectaron {non_finite_numeric_count} valor(es) numérico(s) no finito(s)."
            )

        return ColumnProfile(
            column_id=column.id,
            label=column.display_label,
            non_empty_count=non_empty_count,
            null_count=null_count,
            unique_count=len(distinct_values),
            observed_types=ordered_types,
            dominant_type=dominant_type,
            type_consistency=round(type_consistency, 4),
            examples=tuple(examples),
            formula_count=formula_count,
            numeric_min=min(numeric_values) if numeric_values else None,
            numeric_max=max(numeric_values) if numeric_values else None,
            warnings=tuple(warnings),
        )

    def profile(self, dataset: Dataset) -> DatasetProfile:
        columns = tuple(
            self._profile_column(dataset, index) for index in range(len(dataset.columns))
        )
        warnings = list(dataset.warnings)
        for column in columns:
            warnings.extend(f"{column.label}: {warning}" for warning in column.warnings)
        return DatasetProfile(
            source_name=dataset.source_name,
            sheet_name=dataset.sheet_name,
            row_count=dataset.row_count,
            blank_row_count=dataset.blank_row_count,
            columns=columns,
            warnings=tuple(warnings),
        )
