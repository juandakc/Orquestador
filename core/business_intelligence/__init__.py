"""Capa de inteligencia de negocio basada en resultados auditados."""

from .engine import BusinessIntelligenceEngine
from .errors import BusinessIntelligenceError
from .models import (
    BusinessInsight,
    BusinessIntelligenceResult,
    InsightKind,
)

__all__ = [
    "BusinessInsight",
    "BusinessIntelligenceEngine",
    "BusinessIntelligenceError",
    "BusinessIntelligenceResult",
    "InsightKind",
]
