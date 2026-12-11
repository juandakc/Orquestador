"""Motor analítico determinista y trazable."""

from .engine import AnalysisEngine
from .capabilities import (
    AnalysisCapability,
    AnalysisCapabilityStatus,
    get_analysis_capability,
    get_analysis_capability_catalog,
)
from .errors import (
    AnalyticsError,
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
    FilterCondition,
    FilterOperator,
)

__all__ = [
    "AggregateRecord",
    "AnalysisCapability",
    "AnalysisCapabilityStatus",
    "AnalysisEngine",
    "AnalysisRequest",
    "AnalysisRequestError",
    "AnalysisResult",
    "AnalyticsError",
    "FilterCondition",
    "FilterEvaluationError",
    "FilterOperator",
    "DatasetIntegrityError",
    "MappingValidationError",
    "MetricDefinition",
    "MetricOperation",
    "MetricResult",
    "NumericValueError",
    "get_analysis_capability",
    "get_analysis_capability_catalog",
]
