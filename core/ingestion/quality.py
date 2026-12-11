"""Análisis determinista de calidad con evidencia y linaje de origen."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from .dataset import Dataset
from .profiling import DatasetProfile


@dataclass(frozen=True)
class DataQualityFinding:
    code: str
    severity: str
    message: str
    column_id: str | None = None
    row_numbers: tuple[int, ...] = ()
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class DataQualityReport:
    source_name: str
    sheet_name: str
    row_count: int
    blank_row_count: int
    findings: tuple[DataQualityFinding, ...]
    quality_score: Decimal | None = None
    source_sha256: str | None = None


class DataQualityAnalyzer:
    """Detecta señales de calidad; nunca corrige, elimina ni reescribe datos."""

    @staticmethod
    def _row_key(values: tuple[object, ...]) -> tuple[tuple[str, str], ...]:
        return tuple((type(value).__name__, repr(value)) for value in values)

    def _duplicate_findings(self, dataset: Dataset) -> list[DataQualityFinding]:
        grouped = defaultdict(list)
        for row in dataset.rows:
            if row.is_blank:
                continue
            grouped[self._row_key(row.values)].append(row.source_row_number)

        findings = []
        for row_numbers in grouped.values():
            if len(row_numbers) > 1:
                findings.append(
                    DataQualityFinding(
                        code="duplicate_rows",
                        severity="warning",
                        message=(
                            "Se encontraron filas con contenido exactamente repetido; "
                            "requieren revisión y no se eliminaron."
                        ),
                        row_numbers=tuple(row_numbers),
                        evidence=(f"repetitions={len(row_numbers)}",),
                    )
                )
        return findings

    def analyze(
        self, dataset: Dataset, profile: DatasetProfile
    ) -> DataQualityReport:
        if (
            dataset.source_name != profile.source_name
            or dataset.sheet_name != profile.sheet_name
            or dataset.row_count != profile.row_count
        ):
            raise ValueError(
                "El perfil no corresponde al mismo archivo, hoja y cantidad de filas del dataset."
            )

        findings = []
        if not dataset.rows:
            findings.append(
                DataQualityFinding(
                    code="empty_dataset",
                    severity="warning",
                    message="El dataset no contiene filas de datos después del encabezado.",
                )
            )

        if profile.blank_row_count:
            blank_numbers = tuple(
                row.source_row_number for row in dataset.rows if row.is_blank
            )
            findings.append(
                DataQualityFinding(
                    code="blank_rows",
                    severity="info",
                    message=f"Se conservaron {profile.blank_row_count} filas vacías.",
                    row_numbers=blank_numbers,
                    evidence=(f"count={profile.blank_row_count}",),
                )
            )

        for column in profile.columns:
            if column.null_count:
                findings.append(
                    DataQualityFinding(
                        code="missing_values",
                        severity="info",
                        message=(
                            f"La columna {column.label!r} contiene "
                            f"{column.null_count} valor(es) vacío(s)."
                        ),
                        column_id=column.column_id,
                        evidence=(f"null_count={column.null_count}",),
                    )
                )
            if column.dominant_type == "empty":
                findings.append(
                    DataQualityFinding(
                        code="empty_column",
                        severity="warning",
                        message=f"La columna {column.label!r} no contiene valores.",
                        column_id=column.column_id,
                    )
                )
            if len(column.observed_types) > 1:
                findings.append(
                    DataQualityFinding(
                        code="mixed_types",
                        severity="warning",
                        message=(
                            f"La columna {column.label!r} contiene tipos mixtos; "
                            "no se realizó conversión automática."
                        ),
                        column_id=column.column_id,
                        evidence=tuple(
                            f"{name}={count}" for name, count in column.observed_types
                        ),
                    )
                )
            if column.formula_count:
                findings.append(
                    DataQualityFinding(
                        code="formulas_not_evaluated",
                        severity="warning",
                        message=(
                            f"La columna {column.label!r} contiene fórmulas que "
                            "no fueron evaluadas."
                        ),
                        column_id=column.column_id,
                        evidence=(f"formula_count={column.formula_count}",),
                    )
                )

        expected_width = len(dataset.columns)
        irregular_rows = tuple(
            row.source_row_number
            for row in dataset.rows
            if row.original_width != expected_width
        )
        if irregular_rows:
            findings.append(
                DataQualityFinding(
                    code="irregular_rows",
                    severity="warning",
                    message=(
                        "Hay filas con una cantidad de celdas distinta a la estructura "
                        "de columnas; se conservaron sin rellenar ni descartar."
                    ),
                    row_numbers=irregular_rows,
                    evidence=tuple(
                        f"row_{row.source_row_number}_width={row.original_width}"
                        for row in dataset.rows
                        if row.source_row_number in irregular_rows
                    ),
                )
            )

        findings.extend(self._duplicate_findings(dataset))
        return DataQualityReport(
            source_name=dataset.source_name,
            sheet_name=dataset.sheet_name,
            row_count=dataset.row_count,
            blank_row_count=profile.blank_row_count,
            findings=tuple(findings),
            quality_score=None,
            source_sha256=dataset.source_sha256,
        )
