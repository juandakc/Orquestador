"""Catálogo central de capacidades analíticas, contratos y estado de auditoría."""

from dataclasses import dataclass
from enum import Enum


class AnalysisCapabilityStatus(str, Enum):
    AVAILABLE = "available"
    PLANNED = "planned"
    EXPERIMENTAL = "experimental"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class AnalysisCapability:
    """Describes execution status and whether this capability's output is audited."""

    identifier: str
    status: AnalysisCapabilityStatus
    input_contract: str
    output_contract: str
    operations: tuple[str, ...]
    validations: tuple[str, ...]
    independently_audited: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "identifier": self.identifier,
            "status": self.status.value,
            "input_contract": self.input_contract,
            "output_contract": self.output_contract,
            "operations": list(self.operations),
            "validations": list(self.validations),
            "independently_audited": self.independently_audited,
        }


_CAPABILITIES = (
    AnalysisCapability(
        "sources.current_dataset",
        AnalysisCapabilityStatus.AVAILABLE,
        "Una PreparationResult activa con hoja, encabezado y mappings confirmados.",
        "Un único dataset preparado e identificado por source_sha256.",
        ("analyze_current_source",),
        ("validar hoja y encabezado", "verificar SHA-256", "exigir mappings confirmados"),
        True,
    ),
    AnalysisCapability(
        "dimensions.grouping",
        AnalysisCapabilityStatus.AVAILABLE,
        "Tupla de IDs de columnas con rol dimension o identifier.",
        "AggregateRecord con dimensiones y filas fuente.",
        ("group_by",),
        ("IDs existentes", "mapping confirmado", "sin dimensiones duplicadas"),
        True,
    ),
    AnalysisCapability(
        "indicators.aggregation",
        AnalysisCapabilityStatus.AVAILABLE,
        "MetricDefinition con nombre, operación y columna semántica.",
        "MetricResult con Decimal/int, conteos nulos y trazabilidad.",
        ("sum", "count", "average", "min", "max"),
        ("medidas numéricas para sum/average/min/max", "Decimal para importes", "columnas mapeadas"),
        True,
    ),
    AnalysisCapability(
        "filters.typed",
        AnalysisCapabilityStatus.AVAILABLE,
        "Tupla de FilterCondition con ID, operador tipado y valor.",
        "Filas incluidas/excluidas y filtros aplicados.",
        ("equals", "not_equals", "contains", "is_empty", "is_not_empty"),
        ("validación por tipo semántico", "comparaciones numéricas inequívocas", "filtros AND trazables"),
        True,
    ),
    AnalysisCapability(
        "totals.grand_total",
        AnalysisCapabilityStatus.AVAILABLE,
        "Booleano include_grand_total y al menos una dimensión.",
        "Registro agregado de total general.",
        ("include_grand_total",),
        ("requiere dimensiones", "se vuelve a calcular sobre las filas incluidas"),
        True,
    ),
    AnalysisCapability(
        "periods.grouping",
        AnalysisCapabilityStatus.PLANNED,
        "PeriodProposal con columna date/datetime, granularidad y límites ISO opcionales.",
        "Agregaciones por período con filas fuente conservadas.",
        ("day", "week", "month", "quarter", "year"),
        ("validar tipo fecha", "validar límites ISO", "auditar agrupación y cobertura temporal"),
        False,
    ),
    AnalysisCapability(
        "comparisons.temporal",
        AnalysisCapabilityStatus.PLANNED,
        "ComparisonProposal con períodos o dimensiones de referencia.",
        "Diferencias y variaciones calculadas sin redondeo implícito.",
        ("by_dimension", "period_over_period", "year_over_year"),
        ("validar períodos comparables", "definir tratamiento de períodos ausentes", "auditar cada diferencia"),
        False,
    ),
    AnalysisCapability(
        "visualizations.table",
        AnalysisCapabilityStatus.AVAILABLE,
        "Métricas y dimensiones incluidas en un resultado BI verificado.",
        "Tabla corporativa de hechos verificados.",
        ("table",),
        ("solo datos BI reportables", "preservar evidencia de origen"),
        True,
    ),
    AnalysisCapability(
        "visualizations.charts",
        AnalysisCapabilityStatus.PLANNED,
        "VisualizationProposal con tipo, métricas y dimensiones.",
        "Gráfico derivado de hechos analíticos auditados.",
        ("bar_chart", "line_chart", "pie_chart", "kpi"),
        ("validar escala y dimensiones", "vincular puntos a hechos", "auditoría independiente del agregado"),
        False,
    ),
    AnalysisCapability(
        "reports.fixed_structure",
        AnalysisCapabilityStatus.AVAILABLE,
        "BusinessIntelligenceResult reportable.",
        "Informe corporativo con estructura fija, limitaciones y evidencia basado en BI auditado; el renderizado no tiene auditoría independiente propia.",
        ("preview", "approve", "finalize"),
        ("exigir auditoría verificada", "vista previa", "aprobación explícita", "huella de datos"),
        False,
    ),
    AnalysisCapability(
        "reports.custom_structure",
        AnalysisCapabilityStatus.PLANNED,
        "Lista ordenada de secciones tipadas.",
        "Informe con secciones seleccionadas y orden explícito.",
        ("select_sections", "reorder_sections"),
        ("validar secciones disponibles", "preservar limitaciones y auditoría", "verificar salida renderizada"),
        False,
    ),
    AnalysisCapability(
        "sources.multiple_dataset_join",
        AnalysisCapabilityStatus.UNSUPPORTED,
        "Múltiples datasets con claves y relaciones declaradas.",
        "Dataset combinado con linaje de todas las fuentes.",
        (),
        ("definir cardinalidad", "detectar pérdida/duplicación", "auditar linaje combinado"),
        False,
    ),
)

_BY_ID = {capability.identifier: capability for capability in _CAPABILITIES}


def get_analysis_capability_catalog() -> tuple[AnalysisCapability, ...]:
    return _CAPABILITIES


def get_analysis_capability(identifier: str) -> AnalysisCapability:
    try:
        return _BY_ID[identifier]
    except (KeyError, TypeError) as exc:
        raise KeyError(f"Capacidad analítica desconocida: {identifier!r}.") from exc
