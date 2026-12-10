"""Contratos explícitos para asignar semántica a columnas importadas."""

from dataclasses import dataclass
from enum import Enum
import re

from .dataset import Dataset


class PaymentStatus(str, Enum):
    PAID = "Pagadas"
    UNPAID = "Por Pagar"
    PARTIAL = "Pagos parciales"


class PaymentStatusCatalog:
    """Catálogo cerrado: no convierte etiquetas desconocidas por similitud."""

    FILTERS = frozenset({"todo"})
    _STATES = {
        "pagadas": PaymentStatus.PAID,
        "por pagar": PaymentStatus.UNPAID,
        "pagos parciales": PaymentStatus.PARTIAL,
    }

    @staticmethod
    def _normalize(value: object) -> str | None:
        if not isinstance(value, str):
            return None
        return " ".join(value.strip().casefold().split())

    def classify(self, value: object) -> PaymentStatus | None:
        normalized = self._normalize(value)
        if normalized is None:
            return None
        return self._STATES.get(normalized)

    def is_filter(self, value: object) -> bool:
        normalized = self._normalize(value)
        return normalized in self.FILTERS if normalized is not None else False


@dataclass(frozen=True)
class ColumnMapping:
    """Decisión semántica sobre una columna; no altera los datos de origen."""

    column_id: str
    semantic_name: str | None
    semantic_type: str
    role: str
    confirmed_by_user: bool
    currency: str | None = None


@dataclass(frozen=True)
class MappingValidation:
    valid: bool
    errors: tuple[str, ...]
    warnings: tuple[str, ...]


class MappingValidator:
    """Exige una decisión confirmada para cada columna del dataset."""

    SEMANTIC_TYPES = frozenset(
        {"text", "number", "date", "datetime", "currency", "percentage",
         "boolean", "identifier", "payment_status", "unknown"}
    )
    ROLES = frozenset({"dimension", "measure", "identifier", "ignore"})
    _NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")

    def validate(
        self, dataset: Dataset, mappings: tuple[ColumnMapping, ...]
    ) -> MappingValidation:
        errors = []
        warnings = []
        known_columns = {column.id for column in dataset.columns}
        seen = set()

        for mapping in mappings:
            if mapping.column_id not in known_columns:
                errors.append(
                    f"La columna {mapping.column_id!r} no pertenece al dataset."
                )
                continue
            if mapping.column_id in seen:
                errors.append(
                    f"El mapping para {mapping.column_id!r} está duplicado."
                )
                continue
            seen.add(mapping.column_id)

            if not mapping.confirmed_by_user:
                errors.append(
                    f"El mapping de {mapping.column_id!r} requiere confirmación del usuario."
                )
            if mapping.semantic_type not in self.SEMANTIC_TYPES:
                errors.append(
                    f"Tipo semántico inválido para {mapping.column_id!r}."
                )
            if mapping.role not in self.ROLES:
                errors.append(f"Rol inválido para {mapping.column_id!r}.")
                continue

            if mapping.role == "ignore":
                if mapping.semantic_name is not None or mapping.semantic_type != "unknown":
                    errors.append(
                        f"La columna ignorada {mapping.column_id!r} no puede declarar semántica."
                    )
                if mapping.currency is not None:
                    errors.append(
                        f"La columna ignorada {mapping.column_id!r} no puede declarar moneda."
                    )
                continue

            if (
                not isinstance(mapping.semantic_name, str)
                or not self._NAME_PATTERN.fullmatch(mapping.semantic_name)
            ):
                errors.append(
                    f"El nombre semántico de {mapping.column_id!r} debe ser un identificador snake_case."
                )
            if mapping.semantic_type == "unknown":
                errors.append(
                    f"La columna {mapping.column_id!r} necesita un tipo semántico explícito."
                )
            if mapping.semantic_type == "currency":
                if (
                    not isinstance(mapping.currency, str)
                    or not re.fullmatch(r"[A-Z]{3}", mapping.currency)
                ):
                    errors.append(
                        f"La columna monetaria {mapping.column_id!r} requiere una moneda ISO explícita."
                    )
            elif mapping.currency is not None and (
                not isinstance(mapping.currency, str)
                or not re.fullmatch(r"[A-Z]{3}", mapping.currency)
            ):
                errors.append(
                    f"La moneda de {mapping.column_id!r} debe ser un código ISO de tres letras en mayúsculas."
                )

        missing = sorted(known_columns - seen)
        for column_id in missing:
            errors.append(
                f"La columna {column_id!r} no tiene mapping ni decisión explícita de ignorar."
            )

        return MappingValidation(
            valid=not errors,
            errors=tuple(errors),
            warnings=tuple(warnings),
        )
