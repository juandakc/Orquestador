"""Lectura genérica y construcción controlada de datasets tabulares."""

from .dataset import Dataset, DatasetBuildError, DatasetBuilder, DatasetColumn, DatasetRow
from .headers import HeaderCandidate, HeaderDetection, HeaderDetector
from .profiling import ColumnProfile, DatasetProfile, DatasetProfiler
from .quality import DataQualityAnalyzer, DataQualityFinding, DataQualityReport
from .preparation import (
    DatasetPreparationService,
    PreparationError,
    PreparationResult,
    PreparationStatus,
    SheetPreparation,
)
from .reader import (
    IngestionError,
    IngestionIntegrityError,
    RawSheet,
    RawWorkbook,
    WorkbookReader,
)
from .semantic_mapping import (
    ColumnMapping,
    MappingValidation,
    MappingValidator,
    PaymentStatus,
    PaymentStatusCatalog,
)

__all__ = [
    "Dataset",
    "DatasetPreparationService",
    "PreparationError",
    "PreparationResult",
    "PreparationStatus",
    "SheetPreparation",
    "DatasetBuildError",
    "DatasetBuilder",
    "DatasetColumn",
    "DatasetRow",
    "ColumnProfile",
    "DatasetProfile",
    "DatasetProfiler",
    "DataQualityAnalyzer",
    "DataQualityFinding",
    "DataQualityReport",
    "HeaderCandidate",
    "HeaderDetection",
    "HeaderDetector",
    "IngestionError",
    "IngestionIntegrityError",
    "RawSheet",
    "RawWorkbook",
    "WorkbookReader",
    "ColumnMapping",
    "MappingValidation",
    "MappingValidator",
    "PaymentStatus",
    "PaymentStatusCatalog",
]
