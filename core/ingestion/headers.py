"""Detección explicable de posibles encabezados sin asumirlos como definitivos."""

from collections import Counter
from dataclasses import dataclass
import re

from .reader import RawSheet


@dataclass(frozen=True)
class HeaderCandidate:
    row_number: int
    values: tuple[object, ...]
    non_empty_columns: int
    uniqueness_ratio: float
    text_ratio: float
    has_data_below: bool
    duplicate_values: tuple[str, ...]
    score: float


@dataclass(frozen=True)
class HeaderDetection:
    sheet_name: str
    candidates: tuple[HeaderCandidate, ...]
    recommended_row_number: int | None
    confidence: str
    ambiguous: bool
    requires_confirmation: bool
    reason: str


class HeaderDetector:
    """Propone filas candidatas; nunca modifica datos ni confirma encabezados."""

    def __init__(self, max_scan_rows: int = 25):
        if type(max_scan_rows) is not int or max_scan_rows < 1:
            raise ValueError("max_scan_rows debe ser un entero positivo.")
        self.max_scan_rows = max_scan_rows

    @staticmethod
    def _is_empty(value: object) -> bool:
        return value is None or (isinstance(value, str) and not value.strip())

    @classmethod
    def _normalized_label(cls, value: object) -> str:
        return str(value).strip().casefold()

    @classmethod
    def _candidate(cls, sheet: RawSheet, index: int) -> HeaderCandidate | None:
        row = sheet.rows[index]
        values = [value for value in row if not cls._is_empty(value)]
        if len(values) < 2:
            return None

        labels = [cls._normalized_label(value) for value in values]
        counts = Counter(labels)
        duplicate_labels = set()
        duplicate_values = []
        for value, label in zip(values, labels):
            if counts[label] > 1 and label not in duplicate_labels:
                duplicate_values.append(str(value).strip())
                duplicate_labels.add(label)
        duplicate_values = tuple(duplicate_values)
        uniqueness_ratio = len(counts) / len(labels)
        text_ratio = sum(isinstance(value, str) for value in values) / len(values)
        column_count = max(sheet.column_count, len(row), 1)
        coverage = len(values) / column_count
        has_data_below = any(
            sum(not cls._is_empty(value) for value in following_row) >= 2
            for following_row in sheet.rows[index + 1 :]
        )
        data_like_ratio = sum(
            isinstance(value, str)
            and bool(
                re.fullmatch(r"[+-]?\d[\d.,]*", value.strip())
                or re.fullmatch(
                    r"\d{1,4}[-/]\d{1,2}[-/]\d{1,4}",
                    value.strip(),
                )
            )
            for value in values
        ) / len(values)
        score = (
            0.50 * uniqueness_ratio
            + 0.25 * text_ratio
            + 0.15 * coverage
            + 0.10 * float(has_data_below)
            - 0.20 * data_like_ratio
        )
        row_number = sheet.row_numbers[index] if index < len(sheet.row_numbers) else index + 1
        return HeaderCandidate(
            row_number=row_number,
            values=tuple(row),
            non_empty_columns=len(values),
            uniqueness_ratio=uniqueness_ratio,
            text_ratio=text_ratio,
            has_data_below=has_data_below,
            duplicate_values=duplicate_values,
            score=round(score, 4),
        )

    def detect(self, sheet: RawSheet) -> HeaderDetection:
        candidates = [
            candidate
            for index, _row in enumerate(sheet.rows[: self.max_scan_rows])
            if (candidate := self._candidate(sheet, index)) is not None
        ]
        candidates.sort(key=lambda item: (-item.score, item.row_number))

        if not candidates:
            return HeaderDetection(
                sheet_name=sheet.name,
                candidates=(),
                recommended_row_number=None,
                confidence="low",
                ambiguous=True,
                requires_confirmation=True,
                reason="No se encontró una fila con al menos dos celdas no vacías en el rango revisado.",
            )

        best = candidates[0]
        ambiguous = len(candidates) > 1 and (best.score - candidates[1].score) < 0.05
        if best.score >= 0.95 and not ambiguous and not best.duplicate_values:
            confidence = "high"
        elif best.score >= 0.80 and not ambiguous and not best.duplicate_values:
            confidence = "medium"
        else:
            confidence = "low"

        if ambiguous:
            reason = "Hay varias filas con puntuaciones similares; se necesita elegir el encabezado."
        elif best.duplicate_values:
            reason = "La fila sugerida contiene nombres de columna duplicados; requiere revisión."
        elif confidence == "high":
            reason = "La fila tiene etiquetas únicas y textuales y está seguida de datos; confirma antes de usarla."
        else:
            reason = "La evidencia no es suficiente para aceptar automáticamente esta fila."

        return HeaderDetection(
            sheet_name=sheet.name,
            candidates=tuple(candidates),
            recommended_row_number=best.row_number if best.score >= 0.70 else None,
            confidence=confidence,
            ambiguous=ambiguous,
            requires_confirmation=True,
            reason=reason,
        )
