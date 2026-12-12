"""Contratos explícitos para asignar semántica a columnas importadas."""

from dataclasses import dataclass
from enum import Enum
import re
import unicodedata

from .dataset import Dataset
from .profiling import DatasetProfile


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
    approved_automatically: bool = False
    decision_source: str = "user"
    interpretation: str = ""
    evidence: tuple[str, ...] = ()
    confidence: str = "unknown"
    warnings: tuple[str, ...] = ()
    ambiguities: tuple[str, ...] = ()
    related_column_ids: tuple[str, ...] = ()

    @property
    def approved(self) -> bool:
        return self.confirmed_by_user or self.approved_automatically


@dataclass(frozen=True)
class ColumnRelationship:
    source_column_id: str
    target_column_id: str
    meaning: str
    evidence: tuple[str, ...]
    confidence: str


@dataclass(frozen=True)
class MappingValidation:
    valid: bool
    errors: tuple[str, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class ColumnMappingSuggestion:
    mapping: ColumnMapping
    requires_confirmation: bool
    reason: str
    interpretation: str = ""
    confidence: str = "baja"


class SemanticMappingSuggester:
    """Propone semántica conservadora; no trata números como moneda por defecto."""

    _IDENTIFIER_WORDS = frozenset(
        {
            "id", "codigo", "rut", "ruc", "folio", "documento", "invoice",
            "celular", "telefono", "fono", "phone", "mobile", "movil",
        }
    )
    _MONEY_WORDS = frozenset(
        {"importe", "monto", "total", "neto", "iva", "saldo", "pagado", "pagar", "precio"}
    )
    _CONTACT_WORDS = frozenset(
        {"celular", "telefono", "fono", "phone", "mobile", "movil"}
    )
    _NUMERIC_TEXT = re.compile(r"[+-]?\d[\d.,]*")
    _PHONE_TEXT = re.compile(r"\+?\d(?:[\s()./-]*\d){5,}")

    @classmethod
    def _looks_numeric(cls, value: object) -> bool:
        if isinstance(value, bool):
            return False
        if isinstance(value, (int, float)):
            return True
        return isinstance(value, str) and bool(
            cls._NUMERIC_TEXT.fullmatch(value.strip())
        )

    @classmethod
    def _looks_like_phone(cls, value: object) -> bool:
        if isinstance(value, bool):
            return False
        if isinstance(value, (int, float)):
            value = str(value)
        return isinstance(value, str) and bool(
            cls._PHONE_TEXT.fullmatch(value.strip())
        )

    @staticmethod
    def _interpretation(label: str, *, has_tax_context: bool) -> str:
        if label in {"celular", "telefono", "fono", "phone", "mobile", "movil"}:
            return "Dato de contacto (identificador, no sumable)"
        if label == "neto":
            return "Importe neto (distinto del total)"
        if label == "iva":
            if has_tax_context:
                return "Posible impuesto IVA (confirmar el significado)"
            return "Posible importe asociado a IVA (confirmar si es impuesto)"
        if label in {"importe", "monto"}:
            return "Importe (confirma su uso)"
        if label == "total":
            return "Importe total"
        if label in {"pagado", "abonado", "monto pagado", "total pagado"}:
            return "Importe pagado o abonado"
        if label in {"por pagar", "saldo por pagar", "pendiente"}:
            return "Importe pendiente por pagar"
        return ""

    @staticmethod
    def _normalize(value: object) -> str:
        text = unicodedata.normalize("NFKD", str(value))
        text = "".join(char for char in text if not unicodedata.combining(char))
        return " ".join(re.sub(r"[^a-zA-Z0-9]+", " ", text).casefold().split())

    @classmethod
    def suggest(
        cls,
        dataset: Dataset,
        profile: DatasetProfile,
    ) -> tuple[ColumnMappingSuggestion, ...]:
        profiles = {item.column_id: item for item in profile.columns}
        header_labels = {
            cls._normalize(column.source_label or "")
            for column in dataset.columns
        }
        has_tax_context = {"neto", "iva", "total"}.issubset(header_labels)
        suggestions = []
        semantic_names = set()
        for column in dataset.columns:
            column_profile = profiles[column.id]
            label = cls._normalize(column.source_label or "")
            words = set(label.split())
            values = tuple(
                row.values[column.position - 1]
                for row in dataset.rows
                if column.position - 1 < len(row.values)
            )
            non_empty_values = tuple(
                value for value in values if value is not None and str(value).strip()
            )
            has_values = bool(non_empty_values)

            if not has_values:
                suggestions.append(
                    ColumnMappingSuggestion(
                        ColumnMapping(
                            column_id=column.id,
                            semantic_name=None,
                            semantic_type="unknown",
                            role="ignore",
                            confirmed_by_user=False,
                            approved_automatically=True,
                            decision_source="rules",
                            interpretation="Columna vacía; no hay valores que interpretar.",
                            evidence=("No se observaron valores en la columna.",),
                            confidence="high",
                        ),
                        False,
                        "La columna no contiene valores.",
                        "Sin datos para interpretar",
                        "alta",
                    )
                )
                continue

            observed = column_profile.dominant_type
            semantic_type = {
                "numeric": "number",
                "date": "date",
                "datetime": "datetime",
                "boolean": "boolean",
                "text": "text",
            }.get(observed, "unknown")
            role = "measure" if observed == "numeric" else "dimension"
            simple_number_text = bool(non_empty_values) and all(
                isinstance(value, str)
                and re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value.strip())
                and not re.fullmatch(r"[+-]?\d{1,3}\.\d{3}", value.strip())
                for value in non_empty_values
            )
            date_label = bool(words & {"fecha", "date"})
            date_text = date_label and bool(non_empty_values) and all(
                isinstance(value, str)
                and re.fullmatch(
                    r"\d{1,4}[-/]\d{1,2}[-/]\d{1,4}",
                    value.strip(),
                )
                for value in non_empty_values
            )
            contact_header = bool(words & cls._CONTACT_WORDS)
            phone_evidence = bool(non_empty_values) and all(
                cls._looks_like_phone(value) for value in non_empty_values
            )
            money_header = bool(words & cls._MONEY_WORDS)
            numeric_evidence = bool(non_empty_values) and (
                sum(cls._looks_numeric(value) for value in non_empty_values)
                / len(non_empty_values)
                >= 0.8
            )
            ambiguous_numeric_text = bool(non_empty_values) and any(
                isinstance(value, str)
                and (
                    re.fullmatch(r"[+-]?\d{1,3}\.\d{3}", value.strip())
                    or (
                        re.fullmatch(r"[+-]?\d[\d.,]*", value.strip())
                        and not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value.strip())
                    )
                )
                for value in non_empty_values
            )
            if simple_number_text:
                semantic_type = "number"
                role = "measure"
            elif date_text:
                semantic_type = "date"
                role = "dimension"
            if contact_header:
                semantic_type = "identifier"
                role = "identifier"
            elif words & cls._IDENTIFIER_WORDS:
                semantic_type = "identifier"
                role = "identifier"
            elif money_header and (observed == "numeric" or numeric_evidence):
                semantic_type = "number"
                role = "measure"

            normalized_name = re.sub(r"[^a-z0-9]+", "_", label).strip("_")
            if not normalized_name or not normalized_name[0].isalpha():
                normalized_name = f"columna_{column.position}"
            if normalized_name in semantic_names:
                normalized_name = f"{normalized_name}_columna_{column.position}"
            semantic_names.add(normalized_name)

            needs_confirmation = (
                not column.has_header
                or column.duplicate_label
                or semantic_type == "unknown"
                or (
                    column_profile.type_consistency < 0.8
                    and not money_header
                    and not contact_header
                )
                or (
                    ambiguous_numeric_text
                    and not money_header
                    and not contact_header
                )
                or (
                    ambiguous_numeric_text
                    and money_header
                    and not contact_header
                    and label not in {"neto", "iva", "total", "pagado", "por pagar", "saldo"}
                )
                or (
                    label == "iva"
                    and not has_tax_context
                )
            )
            reason = (
                "El encabezado está vacío o duplicado."
                if not column.has_header or column.duplicate_label
                else (
                    "La etiqueta abreviada IVA requiere confirmación."
                    if label == "iva" and not has_tax_context
                    else (
                        "El encabezado sugiere un dato de contacto, pero los valores no lo confirman."
                        if contact_header and not phone_evidence
                        else (
                            "El formato numérico puede variar según la región."
                            if ambiguous_numeric_text
                            else (
                                "Los valores observados son de tipos mixtos."
                                if column_profile.type_consistency < 0.8
                                else (
                                    "El encabezado y los valores no bastan para clasificar la columna."
                                    if semantic_type == "unknown"
                                    else "Propuesta basada en el encabezado y los valores observados."
                                )
                            )
                        )
                    )
                )
            )
            if needs_confirmation and reason.startswith("Propuesta"):
                reason = "Confirma la propuesta antes de incluir esta columna en el análisis."
            confidence = (
                "baja"
                if (
                    not column.has_header
                    or column.duplicate_label
                    or semantic_type == "unknown"
                    or column_profile.type_consistency < 0.8
                    or ambiguous_numeric_text
                    or (label == "iva" and not has_tax_context)
                    or (contact_header and not phone_evidence)
                )
                else (
                    "alta"
                    if contact_header or (money_header and numeric_evidence)
                    else "media"
                )
            )
            interpretation = cls._interpretation(
                label,
                has_tax_context=has_tax_context,
            ) or (
                f"Columna {semantic_type} · rol {role}"
                if semantic_type != "unknown"
                else "Significado sin determinar"
            )
            evidence = []
            if column.has_header:
                evidence.append(f"Encabezado: {column.display_label}")
            if observed != "empty":
                evidence.append(
                    f"Los valores observados son principalmente de tipo {observed}."
                )
            if words & cls._MONEY_WORDS and numeric_evidence:
                evidence.append(
                    "El encabezado contiene una referencia financiera y los valores son numéricos."
                )
            if contact_header and phone_evidence:
                evidence.append("Los valores tienen formato de teléfono.")
            if needs_confirmation:
                warnings = (reason,)
                ambiguities = (reason,)
            else:
                warnings = ()
                ambiguities = ()
            suggestions.append(
                ColumnMappingSuggestion(
                    ColumnMapping(
                        column_id=column.id,
                        semantic_name=normalized_name,
                        semantic_type=semantic_type,
                        role=role,
                        confirmed_by_user=False,
                        approved_automatically=not needs_confirmation,
                        decision_source="rules",
                        interpretation=interpretation,
                        evidence=tuple(evidence),
                        confidence=confidence,
                        warnings=warnings,
                        ambiguities=ambiguities,
                    ),
                    needs_confirmation,
                    reason,
                    interpretation,
                    confidence,
                )
            )
        return tuple(suggestions)


class MappingValidator:
    """Exige una decisión aprobada y válida para cada columna del dataset."""

    SEMANTIC_TYPES = frozenset(
        {"text", "number", "date", "datetime", "currency", "percentage",
         "boolean", "identifier", "payment_status", "unknown"}
    )
    ROLES = frozenset({"dimension", "measure", "identifier", "ignore"})
    DECISION_SOURCES = frozenset({"user", "rules", "ai"})
    CONFIDENCE_LEVELS = frozenset(
        {"unknown", "low", "medium", "high", "baja", "media", "alta"}
    )
    _NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")

    def validate(
        self, dataset: Dataset, mappings: tuple[ColumnMapping, ...]
    ) -> MappingValidation:
        errors = []
        warnings = []
        known_columns = {column.id for column in dataset.columns}
        seen = set()
        names: dict[str, str] = {}

        for mapping in mappings:
            if not isinstance(mapping.column_id, str):
                errors.append("Un mapping contiene un identificador de columna no válido.")
                continue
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

            if type(mapping.confirmed_by_user) is not bool:
                errors.append(
                    f"La confirmación de {mapping.column_id!r} debe ser booleana."
                )
            if type(mapping.approved_automatically) is not bool:
                errors.append(
                    f"La aprobación automática de {mapping.column_id!r} debe ser booleana."
                )
            if mapping.confirmed_by_user and mapping.approved_automatically:
                errors.append(
                    f"La columna {mapping.column_id!r} no puede tener dos fuentes de aprobación."
                )
            if not mapping.approved:
                errors.append(
                    f"El mapping de {mapping.column_id!r} requiere confirmación o validación automática."
                )
            if mapping.approved_automatically and (
                not mapping.evidence
                or mapping.ambiguities
                or not isinstance(mapping.interpretation, str)
                or not mapping.interpretation.strip()
            ):
                errors.append(
                    f"La aprobación automática de {mapping.column_id!r} carece de evidencia "
                    "o conserva dudas sin resolver."
                )
            if (
                not isinstance(mapping.decision_source, str)
                or mapping.decision_source not in self.DECISION_SOURCES
            ):
                errors.append(
                    f"La procedencia de {mapping.column_id!r} no está permitida."
                )
            elif mapping.approved_automatically and mapping.decision_source == "user":
                errors.append(
                    f"La aprobación automática de {mapping.column_id!r} necesita una procedencia automática."
                )
            elif mapping.confirmed_by_user and mapping.decision_source != "user":
                errors.append(
                    f"La columna {mapping.column_id!r} confirmada por una persona debe declarar esa procedencia."
                )
            if (
                not isinstance(mapping.confidence, str)
                or mapping.confidence not in self.CONFIDENCE_LEVELS
            ):
                errors.append(
                    f"La confianza de {mapping.column_id!r} no está permitida."
                )
            for field_name in ("evidence", "warnings", "ambiguities", "related_column_ids"):
                field_value = getattr(mapping, field_name)
                if (
                    not isinstance(field_value, tuple)
                    or any(not isinstance(value, str) or not value.strip() for value in field_value)
                ):
                    errors.append(
                        f"Los datos de {field_name} de {mapping.column_id!r} no son válidos."
                    )
            if not isinstance(mapping.interpretation, str):
                errors.append(
                    f"La interpretación de {mapping.column_id!r} no es válida."
                )
            related_ids = mapping.related_column_ids
            if isinstance(related_ids, tuple) and (
                any(
                    not isinstance(related_id, str)
                    or related_id not in known_columns
                    or related_id == mapping.column_id
                    for related_id in related_ids
                )
                or (
                    all(isinstance(related_id, str) for related_id in related_ids)
                    and len(set(related_ids)) != len(related_ids)
                )
            ):
                errors.append(
                    f"Las relaciones de {mapping.column_id!r} hacen referencia a columnas inválidas."
                )
            if (
                not isinstance(mapping.semantic_type, str)
                or mapping.semantic_type not in self.SEMANTIC_TYPES
            ):
                errors.append(
                    f"Tipo semántico inválido para {mapping.column_id!r}."
                )
            if not isinstance(mapping.role, str) or mapping.role not in self.ROLES:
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
            elif mapping.semantic_name in names:
                errors.append(
                    f"Las columnas {names[mapping.semantic_name]!r} y {mapping.column_id!r} "
                    "no pueden compartir el mismo nombre semántico."
                )
            else:
                names[mapping.semantic_name] = mapping.column_id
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
