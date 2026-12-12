import tempfile
import unittest
from decimal import Decimal
from dataclasses import replace
from pathlib import Path

from openpyxl import Workbook, load_workbook
from PIL import Image as PILImage, ImageDraw

from core.audit.models import AuditReport, AuditStatus
from core.analytics.models import MetricOperation
from core.business_intelligence.models import (
    BusinessInsight,
    BusinessIntelligenceResult,
    InsightKind,
)
from core.branding.service import BrandProfile, BrandStyle, BrandingService
from core.ingestion.dataset import Dataset, DatasetColumn, DatasetRow
from core.ingestion.semantic_mapping import ColumnMapping
from core.reporting.generator import (
    ReportApprovalRequiredError,
    ReportFormat,
    ReportGenerationError,
    ReportGenerator,
    StaleReportPreviewError,
)


class ReportGenerationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.assets = self.root / "assets"
        self.assets.mkdir()
        self.logo = self.assets / "marina_vital_logo.png"
        image = PILImage.new("RGB", (120, 40), "white")
        ImageDraw.Draw(image).text((5, 10), "MARINA VITAL", fill="black")
        image.save(self.logo)
        self.template = self.assets / "marina_vital_template.xlsx"
        workbook = Workbook()
        workbook.active.title = "PLANTILLA"
        workbook.save(self.template)

        self.branding = BrandingService(assets_root=self.assets)
        self.generator = ReportGenerator(
            branding_service=self.branding,
            output_root=self.root / "reports",
        )
        self.business_result = BusinessIntelligenceResult(
            source_sha256="a" * 64,
            audit_status=AuditStatus.PASSED,
            audit_report=AuditReport(
                status=AuditStatus.PASSED,
                source_sha256="a" * 64,
                calculation_policy_version="decimal-v1",
                checked_row_count=2,
                checked_record_count=1,
                checked_metric_count=1,
                findings=(),
            ),
            total_row_count=2,
            included_row_count=2,
            excluded_row_count=0,
            applied_filters=(),
            insights=(
                BusinessInsight(
                    kind=InsightKind.FACT,
                    code="VERIFIED_METRIC",
                    title="Total facturado",
                    metric_name="total_invoiced",
                    metric_operation=MetricOperation.SUM,
                    currency="COP",
                    value=Decimal("1250.50"),
                    source_row_numbers=(2, 3),
                    non_null_count=2,
                    null_count=0,
                    evidence=("source_sha256=" + "a" * 64,),
                ),
                BusinessInsight(
                    kind=InsightKind.LIMITATION,
                    code="ANALYSIS_LIMITATION_001",
                    title="Advertencia",
                    message="Una observación requiere revisión.",
                ),
            ),
            warnings=("Una observación requiere revisión.",),
        )

    def test_branding_profile_resolves_central_logo_and_template(self):
        profile = self.branding.get_profile("marina_vital")

        self.assertEqual(profile.company_name, "Marina Vital")
        self.assertEqual(profile.logo_path, self.logo)
        self.assertEqual(profile.excel_template_path, self.template)

    def test_centrally_authorized_report_type_style_override_is_applied(self):
        custom_profile = BrandProfile(
            profile_id="marina_vital",
            company_name="Marina Vital",
            logo_path=Path("marina_vital_logo.png"),
            excel_template_path=Path("marina_vital_template.xlsx"),
            version="2.0",
            default_style=BrandStyle(),
            report_style_overrides=(
                ("financial", BrandStyle(primary_color="AA0000")),
            ),
        )
        service = BrandingService(
            assets_root=self.assets,
            profiles=(custom_profile,),
        )

        profile = service.get_profile("marina_vital", report_type="financial")

        self.assertEqual(profile.default_style.primary_color, "AA0000")

    def test_symlinked_brand_asset_is_rejected(self):
        outside = self.root / "outside.png"
        outside.write_bytes(b"outside")
        self.logo.unlink()
        try:
            self.logo.symlink_to(outside)
        except OSError as exc:
            if getattr(exc, "winerror", None) == 1314:
                self.skipTest("Windows requires developer privileges or elevated mode for symlinks")
            raise

        with self.assertRaises(ValueError):
            self.branding.get_profile("marina_vital")

    def test_preview_creates_draft_for_all_supported_formats(self):
        for report_format in ReportFormat:
            with self.subTest(report_format=report_format):
                preview = self.generator.preview(
                    self.business_result,
                    report_format,
                    title="Informe financiero",
                )

                self.assertTrue(preview.path.is_file())
                self.assertTrue(preview.draft)
                self.assertEqual(preview.source_sha256, self.business_result.source_sha256)
                self.assertEqual(preview.format, report_format)

    def test_excel_preview_preserves_template_and_adds_report_sheets(self):
        preview = self.generator.preview(
            self.business_result,
            ReportFormat.XLSX,
            title="Informe financiero",
        )
        workbook = load_workbook(preview.path)

        self.assertIn("PLANTILLA", workbook.sheetnames)
        self.assertIn("Resumen", workbook.sheetnames)
        self.assertIn("Vendedores", workbook.sheetnames)
        self.assertIn("Clientes", workbook.sheetnames)
        self.assertIn("Cartera", workbook.sheetnames)
        self.assertIn("Datos", workbook.sheetnames)
        self.assertIn("Limitaciones", workbook.sheetnames)
        self.assertEqual(workbook.active.title, "Resumen")
        sheet = workbook["Resumen"]
        self.assertIn("BORRADOR", sheet["A4"].value)
        self.assertEqual(len(sheet._images), 1)
        self.assertEqual(sheet["D14"].number_format, '"COP" #,##0.00')

    def test_xlsx_includes_audited_breakdown_and_original_source_rows(self):
        dataset = Dataset(
            source_name="ventas.csv",
            source_format="csv",
            source_sha256="a" * 64,
            sheet_name="ventas",
            header_row_number=1,
            columns=(
                DatasetColumn("column_0001", 0, "Vendedor", "Vendedor", True, False),
                DatasetColumn("column_0002", 1, "Cliente", "Cliente", True, False),
                DatasetColumn("column_0003", 2, "Total", "Total", True, False),
            ),
            rows=(
                DatasetRow(2, ("Ana", "Cliente 1", Decimal("1250.50")), 3, False),
                DatasetRow(3, ("Ana", "=1+1", Decimal("200.00")), 3, False),
            ),
            warnings=(),
        )
        mappings = (
            ColumnMapping("column_0001", "salesperson", "text", "dimension", True),
            ColumnMapping("column_0002", "client", "text", "dimension", True),
            ColumnMapping(
                "column_0003",
                "total",
                "currency",
                "measure",
                True,
                currency="COP",
            ),
        )
        seller_fact = replace(
            self.business_result.insights[0],
            dimensions=(("column_0001", "Ana"),),
            source_row_numbers=(2, 3),
        )
        result = replace(
            self.business_result,
            insights=(seller_fact, self.business_result.insights[1]),
        )
        preview = self.generator.preview(
            result,
            ReportFormat.XLSX,
            title="Informe de ventas",
            dataset=dataset,
            column_mappings=mappings,
        )
        workbook = load_workbook(preview.path, data_only=True)

        self.assertEqual(workbook["Vendedores"]["A4"].value, "salesperson")
        self.assertEqual(workbook["Vendedores"]["A5"].value, "Ana")
        self.assertEqual(
            Decimal(str(workbook["Vendedores"]["B5"].value)),
            Decimal("1250.50"),
        )
        self.assertIn("no calculó esta dimensión", workbook["Clientes"]["A4"].value)
        self.assertEqual(workbook["Datos"]["B5"].value, "Ana")
        self.assertEqual(workbook["Datos"]["C5"].value, "Cliente 1")
        self.assertEqual(workbook["Datos"]["E5"].value, "Incluida")
        self.assertEqual(workbook["Datos"]["C6"].value, "=1+1")
        self.assertEqual(workbook["Datos"]["C6"].data_type, "s")
        self.assertIn(
            "no recalcula automáticamente",
            workbook["Limitaciones"]["B2"].value.casefold(),
        )

    def test_finalization_rejects_changed_prepared_source_context(self):
        dataset = Dataset(
            source_name="ventas.csv",
            source_format="csv",
            source_sha256="a" * 64,
            sheet_name="ventas",
            header_row_number=1,
            columns=(DatasetColumn("column_0001", 0, "Vendedor", "Vendedor", True, False),),
            rows=(DatasetRow(2, ("Ana",), 1, False),),
            warnings=(),
        )
        mappings = (
            ColumnMapping("column_0001", "salesperson", "text", "dimension", True),
        )
        preview = self.generator.preview(
            self.business_result,
            ReportFormat.XLSX,
            title="Informe de ventas",
            dataset=dataset,
            column_mappings=mappings,
        )
        changed_dataset = replace(
            dataset,
            rows=(DatasetRow(2, ("Beatriz",), 1, False),),
        )

        with self.assertRaises(StaleReportPreviewError):
            self.generator.finalize(
                preview,
                self.business_result,
                approved=True,
                dataset=changed_dataset,
                column_mappings=mappings,
            )

    def test_finalize_requires_explicit_approval(self):
        preview = self.generator.preview(
            self.business_result,
            ReportFormat.XLSX,
            title="Informe financiero",
        )

        with self.assertRaises(ReportApprovalRequiredError):
            self.generator.finalize(
                preview,
                self.business_result,
                approved=False,
            )

    def test_finalize_creates_final_artifact_without_draft_marker(self):
        preview = self.generator.preview(
            self.business_result,
            ReportFormat.XLSX,
            title="Informe financiero",
        )

        artifact = self.generator.finalize(
            preview,
            self.business_result,
            approved=True,
        )
        workbook = load_workbook(artifact.path)

        self.assertTrue(artifact.path.is_file())
        self.assertFalse(artifact.draft)
        self.assertNotIn("BORRADOR", str(workbook["Resumen"]["A4"].value))

    def test_preview_file_tampering_blocks_finalization(self):
        preview = self.generator.preview(
            self.business_result,
            ReportFormat.PDF,
            title="Informe financiero",
        )
        preview.path.write_bytes(b"archivo modificado")

        with self.assertRaises(StaleReportPreviewError):
            self.generator.finalize(preview, self.business_result, approved=True)

    def test_preview_cannot_be_finalized_with_changed_business_data(self):
        preview = self.generator.preview(
            self.business_result,
            ReportFormat.PDF,
            title="Informe financiero",
        )
        changed_result = replace(
            self.business_result,
            warnings=("El contenido del informe cambió.",),
        )

        with self.assertRaises(StaleReportPreviewError):
            self.generator.finalize(preview, changed_result, approved=True)

    def test_missing_logo_blocks_report_generation(self):
        self.logo.unlink()
        with self.assertRaises(FileNotFoundError):
            self.generator.preview(
                self.business_result,
                ReportFormat.PDF,
                title="Informe financiero",
            )

    def test_missing_excel_template_blocks_xlsx_preview(self):
        self.template.unlink()
        with self.assertRaises(FileNotFoundError):
            self.generator.preview(
                self.business_result,
                ReportFormat.XLSX,
                title="Informe financiero",
            )

    def test_non_reportable_business_result_is_rejected(self):
        result = BusinessIntelligenceResult(
            **{
                **self.business_result.__dict__,
                "audit_status": AuditStatus.FAILED,
            }
        )

        with self.assertRaises(ReportGenerationError):
            self.generator.preview(result, ReportFormat.PDF, title="Informe")


if __name__ == "__main__":
    unittest.main()
