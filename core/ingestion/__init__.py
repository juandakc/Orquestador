"""Lectura genérica y construcción controlada de datasets tabulares."""

from .dataset import Dataset, DatasetBuildError, DatasetBuilder, DatasetColumn, DatasetRow
from .headers import HeaderCandidate, HeaderDetection, HeaderDetector
from .profiling import ColumnProfile, DatasetProfile, DatasetProfiler
from .reader import (
    IngestionError,
    IngestionIntegrityError,
    RawSheet,
    RawWorkbook,
    WorkbookReader,
)

__all__ = [
    "Dataset",
    "DatasetBuildError",
    "DatasetBuilder",
    "DatasetColumn",
    "DatasetRow",
    "ColumnProfile",
    "DatasetProfile",
    "DatasetProfiler",
    "HeaderCandidate",
    "HeaderDetection",
    "HeaderDetector",
    "IngestionError",
    "IngestionIntegrityError",
    "RawSheet",
    "RawWorkbook",
    "WorkbookReader",
]
