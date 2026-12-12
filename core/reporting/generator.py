"""Generación de informes corporativos con vista previa y aprobación explícita."""

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from xml.sax.saxutils import escape

from openpyxl import load_workbook
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from PIL import Image as PILImage, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image as PDFImage,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from core.business_intelligence.models import (
    BusinessInsight,
    BusinessIntelligenceResult,
    InsightKind,
)
from core.branding.service import BrandProfile, BrandingService
from core.ingestion.dataset import Dataset
from core.ingestion.semantic_mapping import ColumnMapping, MappingValidator

from .errors import (
    ReportApprovalRequiredError,
    ReportGenerationError,
    StaleReportPreviewError,
)
from .models import ReportArtifact, ReportFormat, ReportPreview


class ReportGenerator:
    """Renderiza artefactos desde BI verificado; el borrador nunca es el entregable final."""

    def __init__(
        self,
        branding_service: BrandingService,
        output_root: Path,
        *,
        default_profile_id: str = "marina_vital",
    ):
        self.branding = branding_service
        self.output_root = Path(output_root).expanduser()
        self.default_profile_id = default_profile_id

    def preview(
        self,
        business_result: BusinessIntelligenceResult,
        report_format: ReportFormat,
        *,
        title: str,
        report_type: str = "business_analysis",
        profile_id: str | None = None,
        dataset: Dataset | None = None,
        column_mappings: tuple[ColumnMapping, ...] = (),
    ) -> ReportPreview:
        self._validate_business_result(business_result)
        self._validate_report_context(business_result, dataset, column_mappings)
        selected_format = self._format(report_format)
        safe_title = self._validate_title(title)
        selected_profile_id = profile_id or self.default_profile_id
        profile = self.branding.get_profile(
            selected_profile_id,
            report_type=report_type,
        )
        self.branding.require_logo(profile)
        if selected_format is ReportFormat.XLSX:
            self.branding.require_excel_template(profile)

        root = self._ensure_output_root()
        preview_dir = root / "previews"
        if preview_dir.is_symlink():
            raise ReportGenerationError("La carpeta de vistas previas no puede ser un enlace simbólico.")
        preview_dir.mkdir(parents=True, exist_ok=True)
        if preview_dir.is_symlink():
            raise ReportGenerationError("La carpeta de vistas previas no puede ser un enlace simbólico.")

        preview_id = uuid4().hex
        fingerprint = self._fingerprint(
            business_result,
            dataset=dataset,
            column_mappings=column_mappings,
        )
        path = preview_dir / (
            f"{self._slug(safe_title)}_{business_result.source_sha256[:8]}_{preview_id}.{selected_format.value}"
        )
        self._render(
            business_result,
            profile,
            selected_format,
            path,
            safe_title,
            report_type,
            draft=True,
            dataset=dataset,
            column_mappings=column_mappings,
        )
        return ReportPreview(
            preview_id=preview_id,
            title=safe_title,
            report_type=report_type,
            format=selected_format,
            path=path,
            source_sha256=business_result.source_sha256,
            data_fingerprint=fingerprint,
            preview_sha256=self._hash_file(path),
            brand_profile_id=profile.profile_id,
            brand_version=profile.version,
            draft=True,
        )

    def finalize(
        self,
        preview: ReportPreview,
        business_result: BusinessIntelligenceResult,
        *,
        approved: bool,
        dataset: Dataset | None = None,
        column_mappings: tuple[ColumnMapping, ...] = (),
    ) -> ReportArtifact:
        if approved is not True:
            raise ReportApprovalRequiredError(
                "El informe no puede finalizarse sin aprobación explícita de la vista previa."
            )
        self._validate_business_result(business_result)
        self._validate_report_context(business_result, dataset, column_mappings)
        if not isinstance(preview, ReportPreview) or not preview.draft:
            raise StaleReportPreviewError("La vista previa no es válida o ya fue finalizada.")
        if preview.path.is_symlink() or not preview.path.is_file():
            raise StaleReportPreviewError("El archivo de vista previa ya no existe o no es seguro.")
        if self._hash_file(preview.path) != preview.preview_sha256:
            raise StaleReportPreviewError(
                "El archivo de vista previa fue modificado después de su generación."
            )
        if not self._is_within(preview.path, self._ensure_output_root()):
            raise StaleReportPreviewError("La vista previa está fuera del espacio administrado de informes.")
        if (
            preview.source_sha256 != business_result.source_sha256
            or preview.data_fingerprint
            != self._fingerprint(
                business_result,
                dataset=dataset,
                column_mappings=column_mappings,
            )
        ):
            raise StaleReportPreviewError(
                "Los datos cambiaron después de generar la vista previa; debe generarse y aprobarse otra."
            )

        profile = self.branding.get_profile(
            preview.brand_profile_id,
            report_type=preview.report_type,
        )
        if profile.version != preview.brand_version:
            raise StaleReportPreviewError(
                "La identidad corporativa cambió después de generar la vista previa."
            )
        self.branding.require_logo(profile)
        if preview.format is ReportFormat.XLSX:
            self.branding.require_excel_template(profile)

        artifact_id = uuid4().hex
        output_path = self._ensure_output_root() / (
            f"{self._slug(preview.title)}_{business_result.source_sha256[:8]}_{artifact_id}.{preview.format.value}"
        )
        self._render(
            business_result,
            profile,
            preview.format,
            output_path,
            preview.title,
            preview.report_type,
            draft=False,
            dataset=dataset,
            column_mappings=column_mappings,
        )
        return ReportArtifact(
            artifact_id=artifact_id,
            title=preview.title,
            report_type=preview.report_type,
            format=preview.format,
            path=output_path,
            sha256=self._hash_file(output_path),
            source_sha256=business_result.source_sha256,
            data_fingerprint=preview.data_fingerprint,
            brand_profile_id=profile.profile_id,
            brand_version=profile.version,
            draft=False,
        )

    @staticmethod
    def _validate_business_result(result: BusinessIntelligenceResult) -> None:
        if not isinstance(result, BusinessIntelligenceResult) or not result.reportable:
            raise ReportGenerationError(
                "Solo se pueden generar informes desde resultados BI con auditoría verificada."
            )
        if not isinstance(result.source_sha256, str) or not re.fullmatch(
            r"[0-9a-f]{64}",
            result.source_sha256,
        ):
            raise ReportGenerationError("El resultado BI no contiene una huella SHA-256 válida.")

    @staticmethod
    def _validate_report_context(
        result: BusinessIntelligenceResult,
        dataset: Dataset | None,
        column_mappings: tuple[ColumnMapping, ...],
    ) -> None:
        if dataset is None:
            if column_mappings:
                raise ReportGenerationError(
                    "No se pueden incluir mappings sin la fuente de datos correspondiente."
                )
            return
        if not isinstance(dataset, Dataset) or dataset.source_sha256 != result.source_sha256:
            raise ReportGenerationError(
                "La fuente de datos no corresponde al resultado BI auditado."
            )
        if not isinstance(column_mappings, tuple) or any(
            not isinstance(mapping, ColumnMapping) for mapping in column_mappings
        ):
            raise ReportGenerationError(
                "Los mappings del informe no tienen un formato válido."
            )
        validation = MappingValidator().validate(dataset, column_mappings)
        if not validation.valid:
            raise ReportGenerationError(
                "Los mappings del informe no coinciden con la fuente validada."
            )

    @staticmethod
    def _format(report_format: ReportFormat) -> ReportFormat:
        try:
            return report_format if isinstance(report_format, ReportFormat) else ReportFormat(report_format)
        except (TypeError, ValueError) as exc:
            raise ReportGenerationError(f"Formato de informe no compatible: {report_format!r}.") from exc

    @staticmethod
    def _validate_title(title: str) -> str:
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > 160:
            raise ReportGenerationError("El título debe contener entre 1 y 160 caracteres.")
        return title.strip()

    @staticmethod
    def _slug(value: str) -> str:
        slug = re.sub(r"[^A-Z0-9]+", "_", value.upper()).strip("_")
        return slug[:80] or "INFORME"

    def _ensure_output_root(self) -> Path:
        if self.output_root.is_symlink():
            raise ReportGenerationError("La carpeta de informes no puede ser un enlace simbólico.")
        self.output_root.mkdir(parents=True, exist_ok=True)
        return self.output_root.resolve()

    @staticmethod
    def _is_within(path: Path, root: Path) -> bool:
        try:
            path.resolve().relative_to(root.resolve())
            return True
        except ValueError:
            return False

    @staticmethod
    def _hash_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @classmethod
    def _fingerprint(
        cls,
        result: BusinessIntelligenceResult,
        *,
        dataset: Dataset | None = None,
        column_mappings: tuple[ColumnMapping, ...] = (),
    ) -> str:
        payload = {
            "source_sha256": result.source_sha256,
            "audit_status": result.audit_status.value,
            "row_counts": [
                result.total_row_count,
                result.included_row_count,
                result.excluded_row_count,
            ],
            "filters": [
                {
                    "column_id": item.column_id,
                    "operator": item.operator.value,
                    "value": repr(item.value),
                }
                for item in result.applied_filters
            ],
            "insights": [
                {
                    "kind": item.kind.value,
                    "code": item.code,
                    "title": item.title,
                    "metric_name": item.metric_name,
                    "metric_operation": (
                        item.metric_operation.value if item.metric_operation else None
                    ),
                    "currency": item.currency,
                    "value": str(item.value) if item.value is not None else None,
                    "dimensions": [
                        [column_id, repr(value)] for column_id, value in item.dimensions
                    ],
                    "rows": item.source_row_numbers,
                    "is_grand_total": item.is_grand_total,
                    "non_null_count": item.non_null_count,
                    "null_count": item.null_count,
                    "message": item.message,
                    "evidence": item.evidence,
                }
                for item in result.insights
            ],
            "warnings": result.warnings,
            "dataset": (
                {
                    "sheet_name": dataset.sheet_name,
                    "header_row_number": dataset.header_row_number,
                    "columns": [
                        {
                            "id": column.id,
                            "label": column.display_label,
                        }
                        for column in dataset.columns
                    ],
                    "rows": [
                        [
                            row.source_row_number,
                            [repr(value) for value in row.values],
                        ]
                        for row in dataset.rows
                    ],
                }
                if dataset is not None
                else None
            ),
            "column_mappings": [
                [
                    mapping.column_id,
                    mapping.semantic_name,
                    mapping.semantic_type,
                    mapping.role,
                    mapping.currency,
                ]
                for mapping in column_mappings
            ],
        }
        serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def _render(
        self,
        result: BusinessIntelligenceResult,
        profile: BrandProfile,
        report_format: ReportFormat,
        path: Path,
        title: str,
        report_type: str,
        *,
        draft: bool,
        dataset: Dataset | None,
        column_mappings: tuple[ColumnMapping, ...],
    ) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if report_format is ReportFormat.XLSX:
            self._render_excel(
                result,
                profile,
                path,
                title,
                draft,
                dataset=dataset,
                column_mappings=column_mappings,
            )
        elif report_format is ReportFormat.PDF:
            self._render_pdf(result, profile, path, title, draft)
        else:
            self._render_image(result, profile, path, title, draft, report_format)

    def _render_excel(
        self,
        result: BusinessIntelligenceResult,
        profile: BrandProfile,
        path: Path,
        title: str,
        draft: bool,
        *,
        dataset: Dataset | None,
        column_mappings: tuple[ColumnMapping, ...],
    ) -> None:
        workbook = load_workbook(profile.excel_template_path)
        report_sheets = (
            "INFORME",
            "LIMITACIONES",
            "Resumen",
            "Vendedores",
            "Clientes",
            "Cartera",
            "Datos",
            "Limitaciones",
        )
        for sheet_name in report_sheets:
            if sheet_name in workbook.sheetnames:
                del workbook[sheet_name]
        sheet = workbook.create_sheet("Resumen")
        sheet.sheet_view.showGridLines = False
        style = profile.default_style
        primary = style.primary_color
        secondary = style.secondary_color
        white_font = Font(name=style.font_name, bold=True, color="FFFFFF")
        thin = Side(style="thin", color="BFBFBF")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)

        logo = ExcelImage(str(profile.logo_path))
        logo.width = 190
        logo.height = 64
        sheet.add_image(logo, "A1")
        sheet.merge_cells("D1:H1")
        self._set_literal_cell_value(sheet["D1"], title)
        sheet["D1"].font = Font(name=style.font_name, bold=True, size=style.title_size, color="FFFFFF")
        sheet["D1"].fill = PatternFill("solid", fgColor=primary)
        sheet["D1"].alignment = Alignment(vertical="center", wrap_text=True)
        sheet.merge_cells("D2:H2")
        self._set_literal_cell_value(sheet["D2"], profile.company_name)
        sheet["D2"].font = Font(name=style.font_name, bold=True, size=style.heading_size, color=primary)
        sheet["D2"].alignment = Alignment(vertical="center")
        sheet.merge_cells("A4:H4")
        self._set_literal_cell_value(
            sheet["A4"],
            "BORRADOR - PENDIENTE DE APROBACIÓN" if draft else "INFORME APROBADO",
        )
        sheet["A4"].font = Font(name=style.font_name, bold=True, color=primary)
        sheet["A4"].fill = PatternFill("solid", fgColor=secondary)

        metadata = (
            ("SHA-256 fuente", result.source_sha256),
            ("Estado de auditoría", result.audit_status.value),
            ("Filas totales", result.total_row_count),
            ("Filas incluidas", result.included_row_count),
            ("Filas excluidas", result.excluded_row_count),
            ("Filtros aplicados", self._filters_text(result)),
        )
        for row_number, (label, value) in enumerate(metadata, start=6):
            self._set_literal_cell_value(sheet.cell(row_number, 1), label)
            sheet.cell(row_number, 1).font = Font(bold=True, color=primary)
            self._set_literal_cell_value(sheet.cell(row_number, 2), str(value))
            sheet.merge_cells(start_row=row_number, start_column=2, end_row=row_number, end_column=8)

        header_row = 13
        headers = [
            "Tipo",
            "Indicador",
            "Dimensiones",
            "Valor",
            "Operación",
            "Valores presentes",
            "Valores vacíos",
            "Filas fuente",
        ]
        for column, label in enumerate(headers, start=1):
            cell = sheet.cell(header_row, column, label)
            cell.fill = PatternFill("solid", fgColor=primary)
            cell.font = white_font
            cell.border = border
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        facts = [item for item in result.insights if item.kind is InsightKind.FACT]
        for row_number, fact in enumerate(facts, start=header_row + 1):
            values = (
                "TOTAL GENERAL" if fact.is_grand_total else "HECHO",
                fact.title,
                self._dimensions_text(fact),
                fact.value,
                fact.metric_operation.value if fact.metric_operation else "",
                fact.non_null_count,
                fact.null_count,
                ", ".join(map(str, fact.source_row_numbers)),
            )
            for column, value in enumerate(values, start=1):
                cell = sheet.cell(row_number, column)
                self._set_literal_cell_value(cell, value)
                cell.border = border
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if column == 4 and value is not None:
                    if fact.currency:
                        cell.number_format = f'"{fact.currency}" #,##0.00'
                    else:
                        cell.number_format = "#,##0.00" if hasattr(value, "as_tuple") else "#,##0"
            if fact.is_grand_total:
                for column in range(1, len(headers) + 1):
                    sheet.cell(row_number, column).fill = PatternFill("solid", fgColor=secondary)
                    sheet.cell(row_number, column).font = Font(bold=True, color=primary)

        sheet.freeze_panes = f"A{header_row + 1}"
        last_row = max(header_row + len(facts), header_row)
        sheet.auto_filter.ref = f"A{header_row}:H{last_row}"
        widths = (18, 28, 34, 18, 16, 18, 16, 26)
        for index, width in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.row_dimensions[1].height = 48
        sheet.row_dimensions[header_row].height = 36
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.print_title_rows = f"1:{header_row}"

        self._render_dimension_sheet(
            workbook,
            "Vendedores",
            ("vendedor", "seller", "salesperson", "ejecutivo", "asesor", "comercial"),
            result,
            column_mappings,
            primary,
            secondary,
            white_font,
            border,
            style.font_name,
        )
        self._render_dimension_sheet(
            workbook,
            "Clientes",
            ("cliente", "customer", "client"),
            result,
            column_mappings,
            primary,
            secondary,
            white_font,
            border,
            style.font_name,
        )
        self._render_dimension_sheet(
            workbook,
            "Cartera",
            (
                "cartera",
                "saldo",
                "deuda",
                "estado pago",
                "estado de pago",
                "payment status",
                "por pagar",
                "vencimiento",
            ),
            result,
            column_mappings,
            primary,
            secondary,
            white_font,
            border,
            style.font_name,
        )
        self._render_source_data_sheet(
            workbook,
            dataset,
            result,
            primary,
            secondary,
            white_font,
            border,
        )

        limitations = workbook.create_sheet("Limitaciones")
        limitations.sheet_view.showGridLines = False
        for column, label in enumerate(("Tipo", "Limitación o advertencia", "Evidencia"), start=1):
            cell = limitations.cell(1, column, label)
            cell.fill = PatternFill("solid", fgColor=primary)
            cell.font = white_font
            cell.border = border
        limitation_items = [
            item for item in result.insights if item.kind is InsightKind.LIMITATION
        ]
        limitation_rows = [
            (
                "ALCANCE DEL INFORME",
                "Este libro presenta valores calculados por el análisis determinista auditado. "
                "No recalcula automáticamente resultados al editar una fecha de corte o umbral.",
                "Para incorporar esos parámetros, deben formar parte del análisis aprobado.",
            ),
        ]
        if dataset is None:
            limitation_rows.append(
                (
                    "FUENTE",
                    "No se adjuntó el detalle de filas originales a este informe.",
                    "La hoja Datos queda explicada, pero sin registros de origen.",
                )
            )
        limitation_rows.extend(
            (
                "LIMITACIÓN",
                item.message or item.title,
                " | ".join(item.evidence),
            )
            for item in limitation_items
        )
        for row_number, values in enumerate(limitation_rows, start=2):
            for column, value in enumerate(values, start=1):
                cell = limitations.cell(row_number, column)
                self._set_literal_cell_value(cell, value)
                cell.border = border
                cell.alignment = Alignment(vertical="top", wrap_text=True)
        limitations.column_dimensions["A"].width = 18
        limitations.column_dimensions["B"].width = 90
        limitations.column_dimensions["C"].width = 72
        limitations.freeze_panes = "A2"
        workbook.active = workbook.sheetnames.index("Resumen")
        workbook.save(path)

    @staticmethod
    def _normalize_dimension(value: str) -> str:
        normalized = unicodedata.normalize("NFKD", value.casefold())
        normalized = "".join(char for char in normalized if not unicodedata.combining(char))
        return " ".join(re.sub(r"[^a-z0-9]+", " ", normalized).split())

    @staticmethod
    def _set_literal_cell_value(cell, value) -> None:
        cell.value = value
        if isinstance(value, str):
            cell.data_type = "s"

    def _render_dimension_sheet(
        self,
        workbook,
        sheet_name: str,
        aliases: tuple[str, ...],
        result: BusinessIntelligenceResult,
        column_mappings: tuple[ColumnMapping, ...],
        primary: str,
        secondary: str,
        white_font: Font,
        border: Border,
        font_name: str,
    ) -> None:
        sheet = workbook.create_sheet(sheet_name)
        sheet.sheet_view.showGridLines = False
        self._set_literal_cell_value(sheet["A1"], sheet_name)
        sheet["A1"].font = Font(name=font_name, bold=True, size=16, color=primary)
        sheet.merge_cells("A1:F1")
        sheet["A2"] = "Desglose basado únicamente en dimensiones calculadas y auditadas."
        sheet["A2"].alignment = Alignment(wrap_text=True)
        sheet.merge_cells("A2:F2")

        labels = {mapping.column_id: mapping.semantic_name or mapping.column_id for mapping in column_mappings}
        normalized_aliases = tuple(self._normalize_dimension(alias) for alias in aliases)
        dimension_ids = []
        facts = [
            insight
            for insight in result.insights
            if insight.kind is InsightKind.FACT and not insight.is_grand_total
        ]
        for fact in facts:
            for column_id, _ in fact.dimensions:
                if column_id not in dimension_ids:
                    dimension_ids.append(column_id)
        matching_id = next(
            (
                column_id
                for column_id in dimension_ids
                if any(
                    alias in self._normalize_dimension(labels.get(column_id, column_id))
                    for alias in normalized_aliases
                )
            ),
            None,
        )
        if matching_id is None:
            sheet["A4"] = (
                "El análisis aprobado no calculó esta dimensión. "
                "No se generan cifras inferidas."
            )
            sheet["A4"].alignment = Alignment(wrap_text=True)
            sheet.column_dimensions["A"].width = 90
            return

        all_dimensions = [
            column_id
            for column_id in dimension_ids
            if any(column_id == item_id for fact in facts for item_id, _ in fact.dimensions)
        ]
        metric_titles = list(dict.fromkeys(fact.title for fact in facts))
        headers = [labels.get(column_id, column_id) for column_id in all_dimensions]
        headers.extend(metric_titles)
        headers.append("Filas fuente")
        header_row = 4
        for column, label in enumerate(headers, start=1):
            cell = sheet.cell(header_row, column)
            self._set_literal_cell_value(cell, label)
            cell.fill = PatternFill("solid", fgColor=primary)
            cell.font = white_font
            cell.border = border
            cell.alignment = Alignment(horizontal="center", wrap_text=True)

        grouped = {}
        for fact in facts:
            dimensions = dict(fact.dimensions)
            key = tuple((column_id, repr(dimensions.get(column_id))) for column_id in all_dimensions)
            record = grouped.setdefault(
                key,
                {
                    "dimensions": dimensions,
                    "metrics": {},
                    "source_rows": set(),
                },
            )
            record["metrics"][fact.title] = fact.value
            record["source_rows"].update(fact.source_row_numbers)

        for row_number, key in enumerate(sorted(grouped), start=header_row + 1):
            record = grouped[key]
            values = [
                record["dimensions"].get(column_id)
                for column_id in all_dimensions
            ]
            values.extend(record["metrics"].get(metric) for metric in metric_titles)
            values.append(len(record["source_rows"]))
            for column, value in enumerate(values, start=1):
                cell = sheet.cell(row_number, column)
                self._set_literal_cell_value(cell, value)
                cell.border = border
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if column > len(all_dimensions) and column <= len(all_dimensions) + len(metric_titles):
                    if hasattr(value, "as_tuple"):
                        cell.number_format = "#,##0.00"
            for column in range(1, len(headers) + 1):
                if row_number % 2 == 0:
                    sheet.cell(row_number, column).fill = PatternFill("solid", fgColor=secondary)

        sheet.freeze_panes = f"A{header_row + 1}"
        sheet.auto_filter.ref = f"A{header_row}:{get_column_letter(len(headers))}{header_row + len(grouped)}"
        for column in range(1, len(headers) + 1):
            sheet.column_dimensions[get_column_letter(column)].width = 24

    @staticmethod
    def _render_source_data_sheet(
        workbook,
        dataset: Dataset | None,
        result: BusinessIntelligenceResult,
        primary: str,
        secondary: str,
        white_font: Font,
        border: Border,
    ) -> None:
        sheet = workbook.create_sheet("Datos")
        sheet.sheet_view.showGridLines = False
        ReportGenerator._set_literal_cell_value(
            sheet["A1"],
            "Datos originales usados en la preparación",
        )
        sheet["A1"].font = Font(bold=True, size=14, color=primary)
        if dataset is None:
            sheet["A3"] = "No se adjuntó el dataset preparado a este informe."
            sheet["A3"].alignment = Alignment(wrap_text=True)
            sheet.column_dimensions["A"].width = 72
            return

        sheet["A2"] = f"Hoja de origen: {dataset.sheet_name} · Valores sin modificar"
        headers = ["Fila origen"] + [
            column.display_label for column in dataset.columns
        ] + ["Presencia en resultado auditado"]
        header_row = 4
        for column, label in enumerate(headers, start=1):
            cell = sheet.cell(header_row, column)
            ReportGenerator._set_literal_cell_value(cell, label)
            cell.fill = PatternFill("solid", fgColor=primary)
            cell.font = white_font
            cell.border = border
            cell.alignment = Alignment(horizontal="center", wrap_text=True)

        included_rows = {
            row_number
            for insight in result.insights
            if insight.kind is InsightKind.FACT and not insight.is_grand_total
            for row_number in insight.source_row_numbers
        }
        for row_number, row in enumerate(dataset.rows, start=header_row + 1):
            values = [row.source_row_number, *row.values]
            values.append(
                "Incluida"
                if row.source_row_number in included_rows
                else "No reportada como incluida"
            )
            for column, value in enumerate(values, start=1):
                cell = sheet.cell(row_number, column)
                ReportGenerator._set_literal_cell_value(cell, value)
                cell.border = border
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if row_number % 2 == 0:
                    cell.fill = PatternFill("solid", fgColor=secondary)
        sheet.freeze_panes = f"A{header_row + 1}"
        sheet.auto_filter.ref = (
            f"A{header_row}:{get_column_letter(len(headers))}{header_row + len(dataset.rows)}"
        )
        sheet.column_dimensions["A"].width = 14
        for column in range(2, len(headers) + 1):
            sheet.column_dimensions[get_column_letter(column)].width = 22

    def _render_pdf(
        self,
        result: BusinessIntelligenceResult,
        profile: BrandProfile,
        path: Path,
        title: str,
        draft: bool,
    ) -> None:
        style = profile.default_style
        primary = colors.HexColor(f"#{style.primary_color}")
        secondary = colors.HexColor(f"#{style.secondary_color}")
        stylesheet = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "CorporateTitle",
            parent=stylesheet["Title"],
            fontName="Helvetica-Bold",
            fontSize=19,
            textColor=primary,
            leading=23,
            spaceAfter=5,
        )
        body_style = ParagraphStyle(
            "CorporateBody",
            parent=stylesheet["BodyText"],
            fontName="Helvetica",
            fontSize=8,
            leading=11,
        )
        heading_style = ParagraphStyle(
            "CorporateHeading",
            parent=stylesheet["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=11,
            textColor=primary,
            spaceBefore=10,
            spaceAfter=5,
        )
        story = [
            PDFImage(str(profile.logo_path), width=48 * mm, height=16 * mm),
            Spacer(1, 4 * mm),
            Paragraph(escape(title), title_style),
            Paragraph(escape(profile.company_name), body_style),
            Spacer(1, 4 * mm),
        ]
        metadata = [
            ["Estado de auditoría", result.audit_status.value, "SHA-256", result.source_sha256[:16] + "…"],
            ["Filas totales", str(result.total_row_count), "Incluidas", str(result.included_row_count)],
            ["Excluidas", str(result.excluded_row_count), "Filtros", escape(self._filters_text(result))],
        ]
        meta_table = Table(metadata, colWidths=[34 * mm, 48 * mm, 28 * mm, 125 * mm])
        meta_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), secondary),
            ("BACKGROUND", (2, 0), (2, -1), secondary),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#BFBFBF")),
            ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.extend([meta_table, Paragraph("Indicadores verificados", heading_style)])

        facts = [item for item in result.insights if item.kind is InsightKind.FACT]
        fact_rows = [[
            "Tipo",
            "Indicador",
            "Dimensiones",
            "Valor",
            "Operación",
            "Presentes",
            "Vacíos",
            "Filas fuente",
        ]]
        for fact in facts:
            fact_rows.append([
                "Total general" if fact.is_grand_total else "Hecho",
                Paragraph(escape(fact.title), body_style),
                Paragraph(escape(self._dimensions_text(fact)), body_style),
                self._display_value(fact.value, fact.currency),
                fact.metric_operation.value if fact.metric_operation else "",
                str(fact.non_null_count),
                str(fact.null_count),
                ", ".join(map(str, fact.source_row_numbers)),
            ])
        if len(fact_rows) == 1:
            fact_rows.append(["", "No hay indicadores calculados.", "", "", "", "", "", ""])
        fact_table = Table(
            fact_rows,
            repeatRows=1,
            colWidths=[22 * mm, 43 * mm, 42 * mm, 25 * mm, 22 * mm, 20 * mm, 18 * mm, 37 * mm],
        )
        fact_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), primary),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#BFBFBF")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F6FA")]),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(fact_table)

        limitations = [item for item in result.insights if item.kind is InsightKind.LIMITATION]
        if limitations:
            story.append(Paragraph("Limitaciones y advertencias", heading_style))
            for item in limitations:
                story.append(Paragraph("• " + escape(item.message or item.title), body_style))
                story.append(Spacer(1, 1.5 * mm))

        def page_decor(canvas, document):
            canvas.saveState()
            page_width, page_height = landscape(A4)
            if draft:
                canvas.setFillColor(colors.HexColor("#D0D0D0"))
                canvas.setFont("Helvetica-Bold", 27)
                canvas.translate(page_width / 2, page_height / 2)
                canvas.rotate(28)
                canvas.drawCentredString(0, 0, "BORRADOR - PENDIENTE DE APROBACIÓN")
                canvas.restoreState()
                canvas.saveState()
            canvas.setFillColor(colors.HexColor(f"#{style.muted_color}"))
            canvas.setFont("Helvetica", 7)
            canvas.drawString(14 * mm, 8 * mm, profile.company_name)
            canvas.drawRightString(page_width - 14 * mm, 8 * mm, f"Página {document.page}")
            canvas.restoreState()

        document = SimpleDocTemplate(
            str(path),
            pagesize=landscape(A4),
            rightMargin=12 * mm,
            leftMargin=12 * mm,
            topMargin=12 * mm,
            bottomMargin=15 * mm,
            title=title,
            author=profile.company_name,
        )
        document.build(story, onFirstPage=page_decor, onLaterPages=page_decor)

    def _render_image(
        self,
        result: BusinessIntelligenceResult,
        profile: BrandProfile,
        path: Path,
        title: str,
        draft: bool,
        report_format: ReportFormat,
    ) -> None:
        width = 1600
        facts = [item for item in result.insights if item.kind is InsightKind.FACT]
        limitations = [item for item in result.insights if item.kind is InsightKind.LIMITATION]
        row_height = 58
        height = 650 + row_height * max(len(facts), 1) + 78 * len(limitations)
        image = PILImage.new("RGB", (width, height), "#FFFFFF")
        draw = ImageDraw.Draw(image)
        style = profile.default_style
        primary = f"#{style.primary_color}"
        secondary = f"#{style.secondary_color}"
        title_font = self._font(42)
        heading_font = self._font(25)
        body_font = self._font(21)
        small_font = self._font(17)

        logo = PILImage.open(profile.logo_path).convert("RGBA")
        logo.thumbnail((250, 90))
        image.paste(logo, (60, 42), logo)
        draw.text((350, 48), title, fill=primary, font=title_font)
        draw.text((350, 108), profile.company_name, fill="#555555", font=heading_font)
        if draft:
            draw.rounded_rectangle((60, 170, width - 60, 220), radius=10, fill=secondary)
            draw.text((80, 180), "BORRADOR - PENDIENTE DE APROBACIÓN", fill=primary, font=heading_font)

        meta_y = 250 if draft else 190
        metadata = (
            f"Auditoría: {result.audit_status.value}",
            f"Filas: {result.total_row_count} | Incluidas: {result.included_row_count} | Excluidas: {result.excluded_row_count}",
            f"Fuente SHA-256: {result.source_sha256[:24]}…",
            f"Filtros: {self._filters_text(result)}",
        )
        for line in metadata:
            draw.text((65, meta_y), line, fill=f"#{style.text_color}", font=body_font)
            meta_y += 38

        table_top = meta_y + 18
        columns = [
            ("Tipo", 160),
            ("Indicador", 270),
            ("Dimensiones", 310),
            ("Valor", 180),
            ("Operación", 170),
            ("Presentes", 150),
            ("Vacíos", 120),
            ("Filas fuente", 180),
        ]
        x_positions = [60]
        for _, column_width in columns:
            x_positions.append(x_positions[-1] + column_width)
        draw.rounded_rectangle(
            (60, table_top, x_positions[-1], table_top + 48),
            radius=8,
            fill=primary,
        )
        for index, (label, _) in enumerate(columns):
            draw.text((x_positions[index] + 8, table_top + 10), label, fill="#FFFFFF", font=small_font)

        current_y = table_top + 48
        for row_index, fact in enumerate(facts):
            fill = secondary if fact.is_grand_total else ("#FFFFFF" if row_index % 2 == 0 else "#F4F6FA")
            draw.rectangle((60, current_y, x_positions[-1], current_y + row_height), fill=fill, outline="#D0D0D0")
            values = (
                "TOTAL" if fact.is_grand_total else "HECHO",
                fact.title,
                self._dimensions_text(fact),
                self._display_value(fact.value, fact.currency),
                fact.metric_operation.value if fact.metric_operation else "",
                str(fact.non_null_count),
                str(fact.null_count),
                ", ".join(map(str, fact.source_row_numbers)),
            )
            for index, value in enumerate(values):
                draw.text(
                    (x_positions[index] + 8, current_y + 16),
                    self._truncate(str(value), 28 if index in {1, 2, 7} else 16),
                    fill=f"#{style.text_color}",
                    font=small_font,
                )
            current_y += row_height

        if not facts:
            draw.text((75, current_y + 12), "No hay indicadores calculados.", fill=f"#{style.text_color}", font=body_font)
            current_y += row_height

        if limitations:
            current_y += 28
            draw.text((65, current_y), "Limitaciones y advertencias", fill=primary, font=heading_font)
            current_y += 45
            for item in limitations:
                lines = self._wrap_text(item.message or item.title, 115)
                for line in lines:
                    draw.text((75, current_y), line, fill=f"#{style.text_color}", font=small_font)
                    current_y += 28
                current_y += 10

        footer = f"{profile.company_name} | Orquestador | {datetime.now(timezone.utc):%Y-%m-%d}"
        draw.text((65, height - 45), footer, fill=f"#{style.muted_color}", font=small_font)
        if report_format is ReportFormat.JPG:
            image.save(path, format="JPEG", quality=94, optimize=True)
        else:
            image.save(path, format="PNG", optimize=True)

    @staticmethod
    def _filters_text(result: BusinessIntelligenceResult) -> str:
        if not result.applied_filters:
            return "Ninguno"
        return "; ".join(
            f"{item.column_id} {item.operator.value} {item.value!s}"
            for item in result.applied_filters
        )

    @staticmethod
    def _dimensions_text(insight: BusinessInsight) -> str:
        if not insight.dimensions:
            return "Sin agrupación"
        return " | ".join(f"{column_id}: {value}" for column_id, value in insight.dimensions)

    @staticmethod
    def _display_value(value, currency: str | None = None) -> str:
        if value is None:
            return "Sin dato"
        if isinstance(value, float):
            raise ReportGenerationError("Los valores float no se admiten en informes financieros.")
        prefix = f"{currency} " if currency else ""
        return f"{prefix}{value}"

    @staticmethod
    def _font(size: int):
        for font_name in ("DejaVuSans.ttf", "Arial.ttf", "LiberationSans-Regular.ttf"):
            try:
                return ImageFont.truetype(font_name, size)
            except OSError:
                continue
        return ImageFont.load_default()

    @staticmethod
    def _truncate(value: str, max_length: int) -> str:
        return value if len(value) <= max_length else value[: max_length - 1] + "…"

    @staticmethod
    def _wrap_text(value: str, max_length: int) -> tuple[str, ...]:
        words = value.split()
        lines = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if len(candidate) > max_length and current:
                lines.append(current)
                current = word
            else:
                current = candidate
        if current:
            lines.append(current)
        return tuple(lines)
