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
    QPushButton#primaryButton {{
        background: {colors["accent"]};
        color: #FFFFFF;
        border: none;
        border-radius: 8px;
        padding: 10px 16px;
        font-weight: 700;
    }}
    QPushButton#primaryButton:hover {{
        background: #1D4ED8;
    }}
    QPushButton#primaryButton:disabled {{
        background: #AAB7C5;
        color: #EEF2F6;
    }}
    QLineEdit, QTextEdit, QComboBox, QListWidget {{
        background: {colors["surface"]};
        border: 1px solid #CBD5E1;
        border-radius: 7px;
        padding: 8px;
        selection-background-color: {colors["accent_soft"]};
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
