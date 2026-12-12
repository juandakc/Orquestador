"""Página base para módulos que se habilitarán en las siguientes entregas."""

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ui.theme import PAGE_CONTENT_MARGINS, PAGE_SECTION_SPACING


class PlaceholderPage(QWidget):
    def __init__(self, title: str, description: str, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*PAGE_CONTENT_MARGINS)
        layout.setSpacing(PAGE_SECTION_SPACING)
        heading = QLabel(title)
        heading.setObjectName("pageTitle")
        detail = QLabel(description)
        detail.setObjectName("muted")
        detail.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(detail)
        layout.addStretch(1)
