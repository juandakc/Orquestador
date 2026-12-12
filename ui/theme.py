"""Tema propio de Orquestador, independiente de la marca de cada cliente."""

# Paleta neutral del producto. Los perfiles corporativos solo afectan entregables.
PRODUCT_COLORS = {
    "background": "#F7F8FA",
    "surface": "#FFFFFF",
    "sidebar": "#F9FAFB",
    "border": "#E5E7EB",
    "text": "#111827",
    "muted": "#6B7280",
    "accent": "#2563EB",
    "accent_soft": "#DBEAFE",
    "navigation": "#374151",
    "navigation_hover": "#EEF2F7",
}


def build_stylesheet() -> str:
    colors = PRODUCT_COLORS
    return f"""
    QWidget {{
        background: {colors["background"]};
        color: {colors["text"]};
        font-family: "Segoe UI", "Arial";
        font-size: 10pt;
    }}
    QFrame#sidebar {{
        background: {colors["sidebar"]};
        border-right: 1px solid {colors["border"]};
    }}
    QFrame#contextPanel {{
        background: {colors["surface"]};
        border-left: 1px solid {colors["border"]};
    }}
    QLabel#productIdentity {{
        color: {colors["text"]};
        font-size: 14pt;
        font-weight: 700;
        letter-spacing: 0.5px;
        padding: 14px 8px;
    }}
    QPushButton#navigationButton {{
        background: transparent;
        color: {colors["navigation"]};
        border: none;
        border-radius: 8px;
        text-align: left;
        padding: 11px 14px;
        margin: 2px 6px;
        font-size: 10pt;
    }}
    QPushButton#navigationButton[compact="true"] {{
        text-align: center;
        padding: 10px 4px;
        margin: 2px 4px;
        font-size: 9pt;
    }}
    QPushButton#navigationButton:hover {{
        background: {colors["navigation_hover"]};
        color: {colors["text"]};
    }}
    QPushButton#navigationButton:focus {{
        border: 2px solid #93C5FD;
    }}
    QPushButton#navigationButton[active="true"] {{
        background: {colors["accent_soft"]};
        color: {colors["accent"]};
        font-weight: 700;
    }}
    QFrame#topbar {{
        background: {colors["surface"]};
        border-bottom: 1px solid {colors["border"]};
    }}
    QLabel#pageTitle {{
        font-size: 18pt;
        font-weight: 700;
        color: {colors["text"]};
    }}
    QLabel#sectionTitle {{
        font-size: 13pt;
        font-weight: 700;
        color: {colors["text"]};
    }}
    QLabel#muted {{
        color: {colors["muted"]};
    }}
    QFrame#surface {{
        background: {colors["surface"]};
        border: 1px solid {colors["border"]};
        border-radius: 12px;
    }}
    QPushButton {{
        background: {colors["surface"]};
        color: {colors["text"]};
        border: 1px solid {colors["border"]};
        border-radius: 8px;
        padding: 9px 14px;
    }}
    QPushButton:hover {{
        background: {colors["navigation_hover"]};
    }}
    QPushButton:focus {{
        border: 2px solid #93C5FD;
    }}
    QPushButton:disabled {{
        color: #9CA3AF;
        background: #F3F4F6;
    }}
    QGroupBox {{
        background: {colors["surface"]};
        border: 1px solid {colors["border"]};
        border-radius: 12px;
        margin-top: 14px;
        padding: 16px 12px 12px 12px;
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
        alternate-background-color: #F8FAFC;
        color: {colors["text"]};
        border: 1px solid {colors["border"]};
        border-radius: 8px;
        gridline-color: {colors["border"]};
        selection-background-color: {colors["accent_soft"]};
        selection-color: {colors["text"]};
    }}
    QTableWidget::item, QTableView::item {{
        padding: 8px 10px;
        border-bottom: 1px solid #EEF1F5;
    }}
    QTableWidget::item:hover, QTableView::item:hover {{
        background: #F1F5F9;
    }}
    QHeaderView::section {{
        background: #F8FAFC;
        color: {colors["muted"]};
        border: none;
        border-bottom: 1px solid {colors["border"]};
        padding: 9px 10px;
        font-weight: 600;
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
        background: #CBD5E1;
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 9px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: #CBD5E1;
        border-radius: 4px;
        min-width: 28px;
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        width: 0;
        height: 0;
    }}
    QLabel#fileDropZone {{
        background: {colors["surface"]};
        color: {colors["muted"]};
        border: 2px dashed #CBD5E1;
        border-radius: 10px;
        padding: 28px;
        font-size: 12pt;
        font-weight: 500;
    }}
    QLabel#fileDropZone:hover {{
        background: #F8FAFC;
        border-color: {colors["accent"]};
        color: {colors["text"]};
    }}
    QLabel#fileDropZone:focus {{
        border: 2px solid {colors["accent"]};
    }}
    QLabel#fileDropZone:disabled {{
        color: #9CA3AF;
        border-color: #E5E7EB;
    }}
    QPushButton#primaryButton {{
        background: {colors["accent"]};
        color: #FFFFFF;
        border: none;
        border-radius: 8px;
        padding: 10px 16px;
        font-weight: 700;
    }}
    QPushButton#primaryButton:focus {{
        border: 2px solid #93C5FD;
    }}
    QPushButton#primaryButton:hover {{
        background: #1D4ED8;
    }}
    QPushButton#primaryButton:disabled {{
        background: #AAB7C5;
        color: #EEF2F6;
    }}
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QListWidget,
    QSpinBox, QDoubleSpinBox {{
        background: {colors["surface"]};
        border: 1px solid #CBD5E1;
        border-radius: 7px;
        padding: 8px;
        selection-background-color: {colors["accent_soft"]};
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
    QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border: 1px solid {colors["accent"]};
    }}
    QListWidget::item {{
        padding: 8px;
        border-bottom: 1px solid #EEF1F5;
    }}
    QListWidget::item:selected {{
        background: {colors["accent_soft"]};
        color: {colors["accent"]};
    }}
    """
