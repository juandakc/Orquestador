"""Tema visual consistente para el workspace de escritorio."""

from core.branding.service import BrandStyle


def build_stylesheet(style: BrandStyle) -> str:
    primary = f"#{style.primary_color}"
    secondary = f"#{style.secondary_color}"
    text = f"#{style.text_color}"
    muted = f"#{style.muted_color}"
    return f"""
    QWidget {{
        background: #F5F7FA;
        color: {text};
        font-family: "Segoe UI", "Arial";
        font-size: 10pt;
    }}
    QFrame#sidebar {{
        background: #14283F;
        border: none;
    }}
    QFrame#contextPanel {{
        background: #FFFFFF;
        border-left: 1px solid #E1E6ED;
    }}
    QLabel#sidebarBrand {{
        color: #FFFFFF;
        font-size: 15pt;
        font-weight: 700;
        padding: 14px 8px;
    }}
    QPushButton#navigationButton {{
        background: transparent;
        color: #DCE5EF;
        border: none;
        border-radius: 8px;
        text-align: left;
        padding: 12px 14px;
        margin: 2px 6px;
        font-size: 10pt;
    }}
    QPushButton#navigationButton:hover {{
        background: #25415F;
        color: #FFFFFF;
    }}
    QPushButton#navigationButton[active="true"] {{
        background: {primary};
        color: #FFFFFF;
        font-weight: 700;
    }}
    QFrame#topbar {{
        background: #FFFFFF;
        border-bottom: 1px solid #E1E6ED;
    }}
    QLabel#pageTitle {{
        font-size: 18pt;
        font-weight: 700;
        color: {primary};
    }}
    QLabel#sectionTitle {{
        font-size: 13pt;
        font-weight: 700;
        color: {primary};
    }}
    QLabel#muted {{
        color: {muted};
    }}
    QFrame#surface {{
        background: #FFFFFF;
        border: 1px solid #E1E6ED;
        border-radius: 12px;
    }}
    QPushButton#primaryButton {{
        background: {primary};
        color: #FFFFFF;
        border: none;
        border-radius: 8px;
        padding: 10px 16px;
        font-weight: 700;
    }}
    QPushButton#primaryButton:hover {{
        background: #294A70;
    }}
    QPushButton#primaryButton:disabled {{
        background: #AAB7C5;
        color: #EEF2F6;
    }}
    QLineEdit, QTextEdit, QComboBox, QListWidget {{
        background: #FFFFFF;
        border: 1px solid #CBD5E1;
        border-radius: 7px;
        padding: 8px;
        selection-background-color: {secondary};
    }}
    QListWidget::item {{
        padding: 8px;
        border-bottom: 1px solid #EEF1F5;
    }}
    QListWidget::item:selected {{
        background: {secondary};
        color: {primary};
    }}
    """
