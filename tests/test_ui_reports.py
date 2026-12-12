import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from openpyxl import Workbook
from PIL import Image as PILImage, ImageDraw
from PySide6.QtWidgets import QApplication

from core.analytics.models import AnalysisRequest, MetricDefinition, MetricOperation
from core.analytics.workflow import AnalysisWorkflow
from core.business_intelligence.engine import BusinessIntelligenceEngine
from core.branding.service import BrandingService
from core.ingestion.preparation import DatasetPreparationService
from core.ingestion.semantic_mapping import ColumnMapping
from core.reporting.generator import ReportGenerator
from core.reporting.models import ReportFormat
from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from ui.main_window import MainWindow
from ui.pages.reports_page import ReportsPage


class ReportsPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.context = ApplicationContext.initialize(AppPaths(self.root / "app"))
        assets = self.root / "assets"
        assets.mkdir()
        logo = assets / "marina_vital_logo.png"
        image = PILImage.new("RGB", (160, 48), "white")
        ImageDraw.Draw(image).text((8, 12), "MARINA VITAL", fill="black")
        image.save(logo)
        template = assets / "marina_vital_template.xlsx"
        workbook = Workbook()
        workbook.active.title = "PLANTILLA"
        workbook.save(template)

        branding = BrandingService(assets_root=assets)
        generator = ReportGenerator(branding, self.root / "reports")
        self.page = ReportsPage(BusinessIntelligenceEngine(), generator)
        self.addCleanup(self.page.close)

        source = self.root / "pagos.csv"
        source.write_text(
            "Estado de pago,Importe\nPagadas,100.50\nPor Pagar,200.00\nPagadas,50.25\n",
            encoding="utf-8",
        )
        self.preparation = DatasetPreparationService().prepare(
            source,
            selected_sheet_name="pagos",
            header_row_number=1,
            column_mappings=(
                ColumnMapping("column_0001", "payment_status", "payment_status", "dimension", True),
                ColumnMapping("column_0002", "amount", "currency", "measure", True, currency="COP"),
            ),
        )
        request = AnalysisRequest(
            group_by=("column_0001",),
            metrics=(
                MetricDefinition("total_amount", "Total importe", MetricOperation.SUM, "column_0002"),
            ),
            include_grand_total=True,
        )
        self.workflow_result = AnalysisWorkflow().execute(self.preparation, request)

    def test_desktop_routes_verified_analysis_into_reports(self):
        window = MainWindow(self.context)
        self.addCleanup(window.close)
        window.pages["analysis"].preparation = self.preparation

        window.pages["analysis"].analysis_completed.emit(self.workflow_result)

        self.assertIs(
            window.pages["reports"].workflow_result,
            self.workflow_result,
        )
        self.assertIs(
            window.pages["reports"].dataset,
            self.preparation.dataset,
        )
        self.assertEqual(window.context_audit.text(), "Auditoría: verificada")

    def test_reports_are_blocked_without_a_verified_analysis(self):
        self.page.set_workflow_result(None)

        self.assertFalse(self.page.build_insights_button.isEnabled())
        self.page.build_business_intelligence()

        self.assertIsNone(self.page.business_result)
        self.assertIn("análisis auditado", self.page.status_label.text().casefold())

    def test_report_preview_must_be_opened_and_approved_before_finalization(self):
        self.page.set_workflow_result(self.workflow_result, self.preparation)
        self.page.build_business_intelligence()

        self.assertIsNotNone(self.page.business_result)
        self.assertTrue(self.page.business_result.reportable)
        self.assertGreater(self.page.facts_table.rowCount(), 0)

        self.page.generate_preview()

        self.assertTrue(self.page.preview.path.is_file())
        self.assertIn(self.page.preview.path.name, self.page.preview_label.text())
        self.assertNotIn(str(self.page.preview.path.parent), self.page.preview_label.text())
        self.assertTrue(self.page.preview.draft)
        self.assertFalse(self.page.finalize_button.isEnabled())
        from openpyxl import load_workbook

        report_workbook = load_workbook(self.page.preview.path, data_only=True)
        self.assertIn("Datos", report_workbook.sheetnames)
        self.assertEqual(report_workbook["Datos"]["B5"].value, "Pagadas")

        with patch("ui.pages.reports_page.QDesktopServices.openUrl", return_value=True):
            self.page.open_preview()

        self.assertTrue(self.page.preview_opened)
        self.page.approval_check.setChecked(True)
        self.assertTrue(self.page.finalize_button.isEnabled())
        artifact = self.page.finalize_report()

        self.assertTrue(artifact.path.is_file())
        self.assertIn(artifact.path.name, self.page.artifact_label.text())
        self.assertNotIn(str(artifact.path.parent), self.page.artifact_label.text())
        self.assertFalse(artifact.draft)
        self.assertEqual(self.page.artifact, artifact)

    def test_report_preview_storage_errors_do_not_expose_local_paths(self):
        self.page.set_workflow_result(self.workflow_result)
        self.page.build_business_intelligence()
        marker = "PRIVATE_PATH_C_Users_analyst_reports_preview"

        with patch.object(
            self.page.report_generator,
            "preview",
            side_effect=OSError(f"cannot write {marker}"),
        ):
            result = self.page.generate_preview()

        self.assertIsNone(result)
        self.assertNotIn(marker, self.page.status_label.text())
        self.assertIn("Verifica los permisos", self.page.status_label.text())

    def test_changing_format_invalidates_preview_and_requires_new_review(self):
        self.page.set_workflow_result(self.workflow_result)
        self.page.build_business_intelligence()
        self.page.generate_preview()

        self.page.format_combo.setCurrentIndex(
            (self.page.format_combo.currentIndex() + 1) % self.page.format_combo.count()
        )

        self.assertIsNone(self.page.preview)
        self.assertFalse(self.page.approval_check.isChecked())
        self.assertFalse(self.page.finalize_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
