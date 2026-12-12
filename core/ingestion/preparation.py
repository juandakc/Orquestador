"""Orquestación explícita de la preparación de datasets tabulares."""

from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

from .dataset import Dataset, DatasetBuildError, DatasetBuilder
from .headers import HeaderDetection, HeaderDetector
from .profiling import DatasetProfile, DatasetProfiler
from .quality import DataQualityAnalyzer, DataQualityReport
from .reader import RawWorkbook, WorkbookReader
from .semantic_mapping import (
    ColumnMapping,
    ColumnRelationship,
    MappingValidation,
    MappingValidator,
)


class PreparationError(ValueError):
    """La solicitud de preparación es inconsistente o no puede completarse."""


class PreparationStatus(str, Enum):
    SELECTION_REQUIRED = "selection_required"
    MAPPING_REQUIRED = "mapping_required"
    MAPPING_INVALID = "mapping_invalid"
    READY_FOR_SEMANTIC_ANALYSIS = "ready_for_semantic_analysis"


@dataclass(frozen=True)
class SheetPreparation:
    """Metadatos y candidatos de encabezado para una hoja del libro."""

    name: str
    visibility: str
    row_count: int
    column_count: int
    header_detection: HeaderDetection


@dataclass(frozen=True)
class PreparationResult:
    """Resultado inmutable de una ejecución de preparación."""

    status: PreparationStatus
    source_name: str
    source_format: str
    source_sha256: str
    sheets: tuple[SheetPreparation, ...]
    selected_sheet_name: str | None = None
    header_row_number: int | None = None
    dataset: Dataset | None = None
    profile: DatasetProfile | None = None
    quality_report: DataQualityReport | None = None
    mapping_validation: MappingValidation | None = None
    warnings: tuple[str, ...] = ()
    column_mappings: tuple[ColumnMapping, ...] = ()
    interpretation_summary: str | None = None
    interpretation_source: str | None = None
    interpretation_warnings: tuple[str, ...] = ()
    column_relationships: tuple[ColumnRelationship, ...] = ()

    @property
    def ready_for_semantic_analysis(self) -> bool:
        """Indica si los mappings aprobados y validados están listos para analizar."""
        return self.status is PreparationStatus.READY_FOR_SEMANTIC_ANALYSIS


class DatasetPreparationService:
    """Conecta lectura, selección, construcción, perfilado, calidad y mapping.

    La primera llamada puede inspeccionar el libro y devolver candidatos, pero nunca
    acepta automáticamente una hoja o una fila de encabezado. El consumidor debe
    volver a llamar con la selección confirmada. Los mappings deben estar aprobados
    por una persona o por una interpretación automática validada.
    """

    def __init__(
        self,
        reader: WorkbookReader | None = None,
        header_detector: HeaderDetector | None = None,
        dataset_builder: DatasetBuilder | None = None,
        profiler: DatasetProfiler | None = None,
        quality_analyzer: DataQualityAnalyzer | None = None,
        mapping_validator: MappingValidator | None = None,
    ) -> None:
        self._reader = reader or WorkbookReader()
        self._header_detector = header_detector or HeaderDetector()
        self._dataset_builder = dataset_builder or DatasetBuilder()
        self._profiler = profiler or DatasetProfiler()
        self._quality_analyzer = quality_analyzer or DataQualityAnalyzer()
        self._mapping_validator = mapping_validator or MappingValidator()

    def validate_mappings(
        self,
        dataset: Dataset,
        mappings: tuple[ColumnMapping, ...],
    ) -> MappingValidation:
        """Valida decisiones de mapping sin volver a leer o modificar la fuente."""
        return self._mapping_validator.validate(dataset, mappings)

    def prepare(
        self,
        source_path: Path,
        *,
        selected_sheet_name: str | None = None,
        header_row_number: int | None = None,
        column_mappings: tuple[ColumnMapping, ...] | None = None,
        interpretation_summary: str | None = None,
        interpretation_source: str | None = None,
        interpretation_warnings: tuple[str, ...] = (),
        column_relationships: tuple[ColumnRelationship, ...] = (),
        expected_sha256: str | None = None,
        source_display_name: str | None = None,
    ) -> PreparationResult:
        """Inspecciona o prepara un dataset sin alterar el archivo fuente.

        Si no se especifica hoja, devuelve las opciones de todas las hojas.
        Si se especifica hoja pero no encabezado, devuelve sus candidatos.
        La construcción solo ocurre cuando ambos datos fueron seleccionados
        explícitamente por el usuario o por un flujo de aprobación equivalente.
        """
        if header_row_number is not None and selected_sheet_name is None:
            raise PreparationError(
                "No se puede seleccionar una fila de encabezado sin especificar la hoja."
            )
        if selected_sheet_name is not None and (
            not isinstance(selected_sheet_name, str) or not selected_sheet_name.strip()
        ):
            raise PreparationError("El nombre de la hoja seleccionada no puede estar vacío.")
        if header_row_number is not None and (
            type(header_row_number) is not int or header_row_number < 1
        ):
            raise PreparationError("La fila de encabezado debe ser un entero positivo.")
        if source_display_name is not None and (
            not isinstance(source_display_name, str) or not source_display_name.strip()
        ):
            raise PreparationError("El nombre visible del archivo no puede estar vacío.")
        if column_mappings is not None and not isinstance(column_mappings, tuple):
            raise PreparationError("Los mappings deben proporcionarse como una tupla.")
        if column_mappings is not None and any(
            not isinstance(mapping, ColumnMapping) for mapping in column_mappings
        ):
            raise PreparationError("Cada mapping debe ser una instancia de ColumnMapping.")
        if interpretation_summary is not None and (
            not isinstance(interpretation_summary, str)
            or not interpretation_summary.strip()
            or len(interpretation_summary) > 500
        ):
            raise PreparationError("El resumen de interpretación no es válido.")
        if interpretation_source is not None and (
            not isinstance(interpretation_source, str)
            or interpretation_source not in {"ai", "rules", "manual"}
        ):
            raise PreparationError("La procedencia de interpretación no es válida.")
        if (interpretation_summary is None) != (interpretation_source is None):
            raise PreparationError(
                "El resumen y la procedencia de interpretación deben proporcionarse juntos."
            )
        if (
            not isinstance(interpretation_warnings, tuple)
            or any(
                not isinstance(warning, str) or not warning.strip()
                for warning in interpretation_warnings
            )
        ):
            raise PreparationError("Las advertencias de interpretación no son válidas.")
        if (
            not isinstance(column_relationships, tuple)
            or any(
                not isinstance(relationship, ColumnRelationship)
                for relationship in column_relationships
            )
        ):
            raise PreparationError("Las relaciones entre columnas no son válidas.")
        if column_mappings is not None and (
            selected_sheet_name is None or header_row_number is None
        ):
            raise PreparationError(
                "Los mappings solo pueden validarse después de seleccionar explícitamente "
                "la hoja y la fila de encabezado."
            )

        workbook: RawWorkbook = self._reader.read(
            Path(source_path),
            expected_sha256=expected_sha256,
        )
        if source_display_name is not None:
            source_sheets = workbook.sheets
            if (
                workbook.source_format.casefold() in {"csv", "txt", "xls"}
                and len(source_sheets) == 1
            ):
                source_sheets = (
                    replace(source_sheets[0], name=Path(source_display_name).stem),
                )
            workbook = replace(
                workbook,
                source_name=source_display_name,
                sheets=source_sheets,
            )
        sheet_results = tuple(
            SheetPreparation(
                name=sheet.name,
                visibility=sheet.visibility,
                row_count=sheet.row_count,
                column_count=sheet.column_count,
                header_detection=self._header_detector.detect(sheet),
            )
            for sheet in workbook.sheets
        )

        if selected_sheet_name is None:
            return self._result(
                PreparationStatus.SELECTION_REQUIRED,
                workbook,
                sheet_results,
                warnings=workbook.warnings,
            )

        selected_sheet = next(
            (sheet for sheet in workbook.sheets if sheet.name == selected_sheet_name),
            None,
        )
        if selected_sheet is None:
            available = ", ".join(repr(sheet.name) for sheet in workbook.sheets) or "(ninguna)"
            raise PreparationError(
                f"La hoja {selected_sheet_name!r} no existe en el archivo. "
                f"Hojas disponibles: {available}."
            )

        if header_row_number is None:
            return self._result(
                PreparationStatus.SELECTION_REQUIRED,
                workbook,
                sheet_results,
                selected_sheet_name=selected_sheet_name,
                warnings=workbook.warnings,
            )

        try:
            dataset = self._dataset_builder.build(
                workbook,
                selected_sheet_name,
                header_row_number,
            )
        except DatasetBuildError as exc:
            raise PreparationError(str(exc)) from exc

        profile = self._profiler.profile(dataset)
        quality_report = self._quality_analyzer.analyze(dataset, profile)
        known_column_ids = {column.id for column in dataset.columns}
        seen_relationships = set()
        for relationship in column_relationships:
            if (
                not isinstance(relationship.source_column_id, str)
                or not isinstance(relationship.target_column_id, str)
                or relationship.source_column_id not in known_column_ids
                or relationship.target_column_id not in known_column_ids
                or relationship.source_column_id == relationship.target_column_id
                or not isinstance(relationship.meaning, str)
                or not relationship.meaning.strip()
                or not isinstance(relationship.evidence, tuple)
                or not relationship.evidence
                or any(
                    not isinstance(evidence, str) or not evidence.strip()
                    for evidence in relationship.evidence
                )
                or not isinstance(relationship.confidence, str)
                or relationship.confidence
                not in MappingValidator.CONFIDENCE_LEVELS - {"unknown", "baja", "media", "alta"}
            ):
                raise PreparationError(
                    "Las relaciones propuestas no coinciden con la estructura del dataset."
                )
            pair = frozenset(
                (relationship.source_column_id, relationship.target_column_id)
            )
            if pair in seen_relationships:
                raise PreparationError(
                    "Una relación entre columnas fue propuesta más de una vez."
                )
            seen_relationships.add(pair)

        if column_mappings is None:
            status = PreparationStatus.MAPPING_REQUIRED
            mapping_validation = None
        else:
            mapping_validation = self._mapping_validator.validate(
                dataset,
                column_mappings,
            )
            status = (
                PreparationStatus.READY_FOR_SEMANTIC_ANALYSIS
                if mapping_validation.valid
                else PreparationStatus.MAPPING_INVALID
            )

        return self._result(
            status,
            workbook,
            sheet_results,
            selected_sheet_name=selected_sheet_name,
            header_row_number=header_row_number,
            dataset=dataset,
            profile=profile,
            quality_report=quality_report,
            mapping_validation=mapping_validation,
            warnings=tuple(dict.fromkeys((*profile.warnings, *interpretation_warnings))),
            column_mappings=column_mappings or (),
            interpretation_summary=interpretation_summary,
            interpretation_source=interpretation_source,
            interpretation_warnings=interpretation_warnings,
            column_relationships=column_relationships,
        )

    @staticmethod
    def _result(
        status: PreparationStatus,
        workbook: RawWorkbook,
        sheets: tuple[SheetPreparation, ...],
        *,
        selected_sheet_name: str | None = None,
        header_row_number: int | None = None,
        dataset: Dataset | None = None,
        profile: DatasetProfile | None = None,
        quality_report: DataQualityReport | None = None,
        mapping_validation: MappingValidation | None = None,
        warnings: tuple[str, ...] = (),
        column_mappings: tuple[ColumnMapping, ...] = (),
        interpretation_summary: str | None = None,
        interpretation_source: str | None = None,
        interpretation_warnings: tuple[str, ...] = (),
        column_relationships: tuple[ColumnRelationship, ...] = (),
    ) -> PreparationResult:
        return PreparationResult(
            status=status,
            source_name=workbook.source_name,
            source_format=workbook.source_format,
            source_sha256=workbook.sha256,
            sheets=sheets,
            selected_sheet_name=selected_sheet_name,
            header_row_number=header_row_number,
            dataset=dataset,
            profile=profile,
            quality_report=quality_report,
            mapping_validation=mapping_validation,
            warnings=tuple(warnings),
            column_mappings=column_mappings,
            interpretation_summary=interpretation_summary,
            interpretation_source=interpretation_source,
            interpretation_warnings=interpretation_warnings,
            column_relationships=column_relationships,
        )
