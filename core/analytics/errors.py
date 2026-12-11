"""Errores de dominio del motor analítico."""


class AnalyticsError(ValueError):
    """La solicitud o los datos no permiten producir un resultado fiable."""


class AnalysisRequestError(AnalyticsError):
    """La solicitud de métricas o agrupación es inconsistente."""


class DatasetIntegrityError(AnalyticsError):
    """El dataset no conserva referencias de origen válidas."""


class MappingValidationError(AnalyticsError):
    """No se puede analizar sin mappings completos y confirmados."""

    def __init__(self, errors: tuple[str, ...]):
        self.errors = errors
        super().__init__("El mapping semántico no es válido: " + "; ".join(errors))


class NumericValueError(AnalyticsError):
    """Un valor no vacío no se puede interpretar como número sin ambigüedad."""

    def __init__(
        self,
        column_id: str,
        row_numbers: tuple[int, ...],
        reasons: tuple[str, ...] = (),
    ):
        self.column_id = column_id
        self.row_numbers = row_numbers
        self.reasons = reasons
        detail = "; ".join(reasons) if reasons else "valor numérico inválido"
        super().__init__(
            f"La columna {column_id!r} contiene valores numéricos inválidos o ambiguos "
            f"en las filas de origen {', '.join(map(str, row_numbers))}: {detail}."
        )



class FilterEvaluationError(AnalyticsError):
    """Un filtro no se puede evaluar sin ambigüedad sobre las filas fuente."""

    def __init__(
        self,
        column_id: str,
        row_numbers: tuple[int, ...],
        reasons: tuple[str, ...] = (),
    ):
        self.column_id = column_id
        self.row_numbers = row_numbers
        self.reasons = reasons
        detail = "; ".join(reasons) if reasons else "valor incompatible con el filtro"
        super().__init__(
            f"No se pudo evaluar el filtro de la columna {column_id!r} en las filas "
            f"{', '.join(map(str, row_numbers))}: {detail}."
        )
