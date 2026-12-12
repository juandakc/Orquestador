"""Tema propio de Orquestador, independiente de la marca de cada cliente."""

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication


# Paleta neutral del producto. Los perfiles corporativos solo afectan entregables.
PRODUCT_COLORS = {
    "background": "#FFFFFF",
    "surface": "#FFFFFF",
    "sidebar": "#FFFFFF",
    "border": "#E7E7E7",
    "text": "#181818",
    "muted": "#737373",
    "accent": "#111111",
    "accent_soft": "#F0F0F0",
    "navigation": "#292929",
    "navigation_hover": "#F5F5F5",
    "navigation_icon": "#737373",
    "navigation_icon_active": "#181818",
    "input_border": "#D4D4D4",
    "focus": "#737373",
    "surface_pressed": "#EAEAEA",
    "surface_subtle": "#FAFAFA",
    "surface_hover": "#F5F5F5",
    "border_subtle": "#F0F0F0",
    "disabled_text": "#A3A3A3",
    "disabled_surface": "#F7F7F7",
    "primary_hover": "#333333",
    "primary_disabled_surface": "#E5E5E5",
    "primary_disabled_text": "#8A8A8A",
    "success": "#236B45",
    "success_surface": "#F1F7F3",
    "warning": "#805A13",
    "warning_surface": "#FAF6EC",
    "error": "#9A3434",
    "error_surface": "#FBF1F1",
}

PAGE_CONTENT_MARGINS = (32, 24, 32, 32)
PAGE_SECTION_SPACING = 16
SURFACE_CONTENT_MARGINS = (16, 16, 16, 16)
DIALOG_CONTENT_MARGINS = (20, 20, 20, 20)
CONTROL_SPACING = 8
SIDEBAR_CONTENT_MARGINS = (12, 16, 12, 16)
TOPBAR_CONTENT_MARGINS = (24, 16, 24, 16)
SIDEBAR_WIDTH = 224
COMPACT_SIDEBAR_WIDTH = 68
COMPACT_NAVIGATION_BREAKPOINT = 980
CONTEXT_PANEL_BREAKPOINT = 1440
CONTEXT_PANEL_WIDTH = 250


def preferred_font_family() -> str:
    application = QApplication.instance()
    if application is None:
        return "Segoe UI"

    installed = {
        family.casefold(): family for family in QFontDatabase.families()
    }
    for family in ("SF Pro Text", "SF Pro Display", "San Francisco"):
        if family.casefold() in installed:
            return installed[family.casefold()]
    if "segoe ui" in installed:
        return installed["segoe ui"]
    return application.font().family()


def build_stylesheet() -> str:
    colors = PRODUCT_COLORS
    font_family = preferred_font_family()
    return f"""
    QWidget {{
        background: transparent;
        color: {colors["text"]};
        font-family: "{font_family}";
        font-size: 10pt;
    }}
    QMainWindow, QWidget#appRoot, QFrame#workspace,
    QScrollArea#workspaceScroll, QStackedWidget {{
        background: {colors["background"]};
    }}
    QScrollArea#workspaceScroll {{
        border: none;
    }}
    QFrame#sidebar {{
        background: {colors["sidebar"]};
        border-right: 1px solid {colors["border"]};
    }}
    QFrame#contextPanel {{
        background: {colors["surface"]};
        border-left: 1px solid {colors["border"]};
    }}
    QFrame#navigationSeparator {{
        background: {colors["border"]};
        max-height: 1px;
        margin: 8px 8px;
    }}
    QLabel#productIdentity {{
        color: {colors["text"]};
        font-size: 12pt;
        font-weight: 600;
        padding: 12px 8px;
    }}
    QLabel#sidebarFooter {{
        color: {colors["muted"]};
        padding: 8px;
    }}
    QPushButton#navigationButton {{
        background: transparent;
        color: {colors["navigation"]};
        border: none;
        border-radius: 9px;
        text-align: left;
        padding: 10px 12px;
        margin: 2px 4px;
        font-size: 10pt;
    }}
    QPushButton#navigationButton[compact="true"] {{
        text-align: center;
        padding: 10px 2px;
        margin: 2px 3px;
        font-size: 9pt;
    }}
    QPushButton#navigationButton:hover {{
        background: {colors["navigation_hover"]};
        color: {colors["text"]};
    }}
    QPushButton#navigationButton:pressed {{
        background: {colors["surface_pressed"]};
    }}
    QPushButton#navigationButton:focus {{
        border: 1px solid {colors["focus"]};
    }}
    QPushButton#navigationButton[active="true"] {{
        background: {colors["accent_soft"]};
        color: {colors["text"]};
        font-weight: 600;
    }}
    QFrame#topbar {{
        background: {colors["surface"]};
        border-bottom: 1px solid {colors["border"]};
    }}
    QLabel#pageTitle {{
        font-size: 18pt;
        font-weight: 600;
        color: {colors["text"]};
    }}
    QLabel#sectionTitle {{
        font-size: 12pt;
        font-weight: 600;
        color: {colors["text"]};
    }}
    QLabel#muted {{
        color: {colors["muted"]};
    }}
    QFrame#surface {{
        background: {colors["surface"]};
        border: 1px solid {colors["border"]};
        border-radius: 10px;
    }}
    QLabel#fileDropZone {{
        background: {colors["surface_subtle"]};
        color: {colors["muted"]};
        border: 1px dashed {colors["input_border"]};
        border-radius: 10px;
        padding: 28px;
        font-size: 11pt;
        font-weight: 500;
    }}
    QFrame#metricCard {{
        background: {colors["surface"]};
        border: 1px solid {colors["border"]};
        border-radius: 10px;
    }}
    QLabel#metricTitle {{
        color: {colors["muted"]};
        font-size: 9pt;
    }}
    QLabel#metricValue {{
        color: {colors["text"]};
        font-size: 24pt;
        font-weight: 600;
    }}
    QLabel#metricDetail {{
        color: {colors["muted"]};
        font-size: 9pt;
    }}
    QFrame#homeActions {{
        background: {colors["surface"]};
        border: 1px solid {colors["border"]};
        border-radius: 10px;
    }}
    QLabel#homeStatus {{
        background: {colors["surface_hover"]};
        color: {colors["text"]};
        border-radius: 8px;
        padding: 10px 12px;
    }}
    QLabel#workflowWarning {{
        color: {colors["warning"]};
        background: {colors["warning_surface"]};
        border-radius: 7px;
        padding: 8px 10px;
    }}
    QLabel#fileSummary {{
        background: {colors["surface_subtle"]};
        border: 1px solid {colors["border_subtle"]};
        border-radius: 8px;
        padding: 10px 12px;
        font-weight: 500;
    }}
    QPushButton#advancedToggle {{
        border: none;
        padding: 6px 0;
        color: {colors["muted"]};
        text-align: left;
    }}
    QPushButton#advancedToggle:hover {{
        color: {colors["text"]};
        background: transparent;
    }}
    QPushButton {{
        background: {colors["surface"]};
        color: {colors["text"]};
        border: 1px solid {colors["border"]};
        border-radius: 8px;
        padding: 9px 13px;
    }}
    QPushButton:hover {{
        background: {colors["navigation_hover"]};
    }}
    QPushButton:pressed {{
        background: {colors["surface_pressed"]};
    }}
    QPushButton:focus {{
        border: 1px solid {colors["focus"]};
    }}
    QPushButton:disabled {{
        color: {colors["disabled_text"]};
        background: {colors["disabled_surface"]};
    }}
    QGroupBox {{
        background: {colors["surface"]};
        border: 1px solid {colors["border"]};
        border-radius: 10px;
        margin-top: 12px;
        padding: 14px 12px 12px 12px;
        font-weight: 600;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        subcontrol-position: top left;
        left: 12px;
        padding: 0 6px;
        color: {colors["text"]};
    }}
    QTableWidget, QTableView {{
        background: {colors["surface"]};
        alternate-background-color: {colors["surface_subtle"]};
        color: {colors["text"]};
        border: none;
        gridline-color: transparent;
        selection-background-color: {colors["surface_pressed"]};
        selection-color: {colors["text"]};
    }}
    QTableWidget::item, QTableView::item {{
        padding: 7px 9px;
        border-bottom: 1px solid {colors["border_subtle"]};
    }}
    QTableWidget::item:hover, QTableView::item:hover {{
        background: {colors["surface_hover"]};
    }}
    QHeaderView::section {{
        background: {colors["surface_subtle"]};
        color: {colors["muted"]};
        border: none;
        border-bottom: 1px solid {colors["border"]};
        padding: 9px;
        font-weight: 500;
    }}
    QCheckBox {{
        spacing: 8px;
        color: {colors["text"]};
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 9px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {colors["border"]};
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 9px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {colors["border"]};
        border-radius: 4px;
        min-width: 28px;
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        width: 0;
        height: 0;
    }}
    QPushButton#primaryButton {{
        background: {colors["accent"]};
        color: {colors["surface"]};
        border: none;
        border-radius: 8px;
        padding: 9px 15px;
        font-weight: 600;
    }}
    QPushButton#primaryButton:focus {{
        border: 2px solid {colors["focus"]};
    }}
    QPushButton#primaryButton:hover {{
        background: {colors["primary_hover"]};
    }}
    QPushButton#primaryButton:disabled {{
        background: {colors["primary_disabled_surface"]};
        color: {colors["primary_disabled_text"]};
    }}
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QListWidget,
    QSpinBox, QDoubleSpinBox {{
        background: {colors["surface"]};
        border: 1px solid {colors["input_border"]};
        border-radius: 7px;
        padding: 7px 8px;
        selection-background-color: {colors["surface_pressed"]};
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
    QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border: 1px solid {colors["focus"]};
    }}
    QListWidget::item {{
        padding: 8px 10px;
        border-bottom: 1px solid {colors["border_subtle"]};
    }}
    QListWidget::item:selected {{
        background: {colors["accent_soft"]};
        color: {colors["text"]};
    }}
    QLabel[status="success"] {{
        color: {colors["success"]};
        background: {colors["success_surface"]};
    }}
    QLabel[status="warning"] {{
        color: {colors["warning"]};
        background: {colors["warning_surface"]};
    }}
    QLabel[status="error"] {{
        color: {colors["error"]};
        background: {colors["error_surface"]};
    }}
    QToolTip {{
        background: {colors["text"]};
        color: {colors["surface"]};
        border: none;
        padding: 6px 8px;
    }}
    """
