"""Motor analítico determinista y trazable."""

from .engine import AnalysisEngine
from .errors import (
    AnalyticsError,
    AnalysisRequestError,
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

__all__ = [
    "AggregateRecord",
    "AnalysisEngine",
    "AnalysisRequest",
    "AnalysisRequestError",
    "AnalysisResult",
    "AnalyticsError",
    "DatasetIntegrityError",
    "MappingValidationError",
    "MetricDefinition",
    "MetricOperation",
    "MetricResult",
    "NumericValueError",
]
