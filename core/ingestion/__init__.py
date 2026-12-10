"""Lectura genérica de datos tabulares para Orquestador."""

from .reader import (
    IngestionError,
    IngestionIntegrityError,
    RawSheet,
    RawWorkbook,
    WorkbookReader,
)

__all__ = [
    "IngestionError",
    "IngestionIntegrityError",
    "RawSheet",
    "RawWorkbook",
    "WorkbookReader",
]
