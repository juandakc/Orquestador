import unittest
from types import SimpleNamespace
from unittest.mock import patch

from ui.theme import (
    PAGE_CONTENT_MARGINS,
    PAGE_SECTION_SPACING,
    PRODUCT_COLORS,
    build_stylesheet,
    preferred_font_family,
)


class ThemeFontSelectionTests(unittest.TestCase):
    @staticmethod
    def _application(font_family="Segoe UI"):
        return SimpleNamespace(
            font=lambda: SimpleNamespace(family=lambda: font_family)
        )

    def test_prefers_sf_pro_text_when_installed(self):
        with (
            patch(
                "ui.theme.QApplication.instance",
                return_value=self._application(),
            ),
            patch(
                "ui.theme.QFontDatabase.families",
                return_value=["Segoe UI", "SF Pro Text"],
            ),
        ):
            self.assertEqual(preferred_font_family(), "SF Pro Text")

    def test_uses_segoe_ui_when_sf_pro_is_not_installed(self):
        with (
            patch(
                "ui.theme.QApplication.instance",
                return_value=self._application("Sans Serif"),
            ),
            patch(
                "ui.theme.QFontDatabase.families",
                return_value=["Arial", "Segoe UI"],
            ),
        ):
            self.assertEqual(preferred_font_family(), "Segoe UI")

    def test_uses_qt_system_font_when_sf_pro_and_segoe_are_unavailable(self):
        with (
            patch(
                "ui.theme.QApplication.instance",
                return_value=self._application("System UI"),
            ),
            patch("ui.theme.QFontDatabase.families", return_value=["Arial"]),
        ):
            self.assertEqual(preferred_font_family(), "System UI")

    def test_stylesheet_uses_the_selected_font_family(self):
        with (
            patch(
                "ui.theme.QApplication.instance",
                return_value=self._application(),
            ),
            patch(
                "ui.theme.QFontDatabase.families",
                return_value=["SF Pro Text"],
            ),
        ):
            self.assertIn(
                'font-family: "SF Pro Text";',
                build_stylesheet(),
            )

    def test_stylesheet_keeps_page_surfaces_transparent_on_the_root_background(self):
        with (
            patch(
                "ui.theme.QApplication.instance",
                return_value=self._application(),
            ),
            patch("ui.theme.QFontDatabase.families", return_value=["Segoe UI"]),
        ):
            stylesheet = build_stylesheet()

        self.assertIn("background: transparent;", stylesheet)
        self.assertIn("QWidget#appRoot", stylesheet)


class NeutralDesignSystemTests(unittest.TestCase):
    def test_product_palette_uses_neutral_white_surfaces_and_black_actions(self):
        self.assertEqual(PRODUCT_COLORS["background"], "#FFFFFF")
        self.assertEqual(PRODUCT_COLORS["surface"], "#FFFFFF")
        self.assertEqual(PRODUCT_COLORS["accent"], "#111111")
        self.assertEqual(PRODUCT_COLORS["accent_soft"], "#F0F0F0")

    def test_stylesheet_uses_neutral_navigation_and_primary_button(self):
        stylesheet = build_stylesheet()

        self.assertIn("background: #111111;", stylesheet)
        self.assertIn("background: #F0F0F0;", stylesheet)
        self.assertNotIn("#0066CC", stylesheet)

    def test_page_spacing_is_shared_across_sections(self):
        self.assertEqual(PAGE_CONTENT_MARGINS, (32, 24, 32, 32))
        self.assertEqual(PAGE_SECTION_SPACING, 16)


if __name__ == "__main__":
    unittest.main()
