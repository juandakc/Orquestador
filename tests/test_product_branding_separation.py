"""La identidad visual del producto no depende del perfil corporativo del cliente."""

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel

from core.platform.application import ApplicationContext
from core.platform.paths import AppPaths
from ui.main_window import MainWindow
from ui.theme import build_stylesheet


class ProductBrandingSeparationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt_app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        paths = AppPaths(Path(self.temp_dir.name) / "orquestador")
        self.context = ApplicationContext.initialize(paths)
        self.window = MainWindow(self.context)
        self.addCleanup(self.window.close)

    def test_desktop_theme_is_independent_from_customer_brand_styles(self):
        stylesheet = build_stylesheet()

        self.assertIn("QFrame#sidebar", stylesheet)
        self.assertIn("QLabel#pageTitle", stylesheet)
        self.assertNotIn("#1F3864", stylesheet)

    def test_product_theme_styles_forms_tables_and_accessible_controls(self):
        stylesheet = build_stylesheet()

        self.assertIn("QGroupBox", stylesheet)
        self.assertIn("QTableWidget", stylesheet)
        self.assertIn("QTableWidget::item", stylesheet)
        self.assertIn("QPushButton#navigationButton:focus", stylesheet)
        self.assertIn("QPushButton#primaryButton:focus", stylesheet)
        self.assertIn("QPlainTextEdit", stylesheet)
        self.assertIn("QSpinBox", stylesheet)
        self.assertIn("QHeaderView::section", stylesheet)
        self.assertIn("QScrollBar:vertical", stylesheet)
        self.assertIn("QPushButton:focus", stylesheet)

    def test_sidebar_identifies_orquestador_without_customer_logo(self):
        identity = self.window.findChild(QLabel, "productIdentity")

        self.assertIsNotNone(identity)
        self.assertEqual(identity.text(), "ORQUESTADOR")
        self.assertFalse(hasattr(self.window, "brand_profile"))

    def test_customer_branding_remains_available_to_report_generator(self):
        profile = self.context.branding_service.get_profile(
            self.context.config.branding_profile
        )

        self.assertEqual(profile.company_name, "Marina Vital")
        self.assertIsNotNone(self.context.report_generator)


if __name__ == "__main__":
    unittest.main()
