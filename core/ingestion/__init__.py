"""Lectura genérica y detección conservadora de estructura tabular."""

from .headers import HeaderCandidate, HeaderDetection, HeaderDetector
from .reader import (
    IngestionError,
    IngestionIntegrityError,
    RawSheet,
    RawWorkbook,
    WorkbookReader,
)

__all__ = [
    "HeaderCandidate",
    "HeaderDetection",
    "HeaderDetector",
    "IngestionError",
    "IngestionIntegrityError",
    "RawSheet",
    "RawWorkbook",
    "WorkbookReader",
]
