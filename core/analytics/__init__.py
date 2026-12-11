"""Motor analítico determinista y trazable."""

from .engine import AnalysisEngine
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
]
