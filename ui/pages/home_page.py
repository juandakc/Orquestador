"""Inicio del workspace con accesos rápidos y estado del proyecto."""

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ui.theme import (
    CONTROL_SPACING,
    PAGE_CONTENT_MARGINS,
    PAGE_SECTION_SPACING,
)


class HomePage(QWidget):
    def __init__(self, context, on_navigate, parent=None):
        super().__init__(parent)
        self.context = context
        self.on_navigate = on_navigate
        self.project_count = QLabel("0")
        self.file_count = QLabel("0")
        self.status_label = QLabel("Selecciona o crea un proyecto para comenzar.")
        self.status_label.setWordWrap(True)
        self.status_label.setObjectName("homeStatus")
        self.project_count.setObjectName("metricValue")
        self.file_count.setObjectName("metricValue")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*PAGE_CONTENT_MARGINS)
        layout.setSpacing(PAGE_SECTION_SPACING)
        title = QLabel("Tu espacio de análisis")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        subtitle = QLabel(
            "Organiza tus fuentes, revisa los resultados y genera informes con "
            "evidencia verificable."
        )
        subtitle.setObjectName("muted")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        cards = QHBoxLayout()
        cards.setSpacing(PAGE_SECTION_SPACING)
        cards.addWidget(
            self._metric_card(
                "Proyectos",
                self.project_count,
                "Espacios de trabajo locales",
            )
        )
        cards.addWidget(
            self._metric_card(
                "Archivos fuente",
                self.file_count,
                "CSV y libros Excel registrados",
            )
        )
        layout.addLayout(cards)

        actions = QFrame()
        actions.setObjectName("homeActions")
        actions_layout = QVBoxLayout(actions)
        actions_layout.setContentsMargins(22, 20, 22, 22)
        actions_layout.setSpacing(CONTROL_SPACING)
        heading = QLabel("Comienza tu trabajo")
        heading.setObjectName("sectionTitle")
        actions_layout.addWidget(heading)
        action_detail = QLabel(
            "Crea un proyecto y agrega tus datos para iniciar un análisis."
        )
        action_detail.setObjectName("muted")
        action_detail.setWordWrap(True)
        actions_layout.addWidget(action_detail)

        action_buttons = QHBoxLayout()
        action_buttons.setSpacing(CONTROL_SPACING)
        project_button = QPushButton("Crear o seleccionar proyecto")
        project_button.setObjectName("primaryButton")
        data_button = QPushButton("Consultar archivos fuente")
        project_button.setMinimumHeight(44)
        data_button.setMinimumHeight(44)
        action_buttons.addWidget(project_button, 1)
        action_buttons.addWidget(data_button, 1)
        actions_layout.addLayout(action_buttons)
        project_button.clicked.connect(lambda: self.on_navigate("projects"))
        data_button.clicked.connect(lambda: self.on_navigate("data"))
        layout.addWidget(actions)
        layout.addWidget(self.status_label)
        layout.addStretch(1)
        self.refresh()

    @staticmethod
    def _metric_card(label, value_label, detail):
        card = QFrame()
        card.setObjectName("metricCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(6)
        title = QLabel(label)
        title.setObjectName("metricTitle")
        detail_label = QLabel(detail)
        detail_label.setObjectName("metricDetail")
        detail_label.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(value_label)
        layout.addWidget(detail_label)
        return card

    def refresh(self, project=None):
        projects = self.context.projects.list_projects()
        self.project_count.setText(str(len(projects)))
        file_count = (
            len(self.context.source_files.list_source_files(project.id))
            if project is not None
            else sum(
                len(self.context.source_files.list_source_files(item.id))
                for item in projects
            )
        )
        self.file_count.setText(str(file_count))
        self.status_label.setText(
            f"Proyecto activo: {project.name}"
            if project is not None
            else "No hay proyecto activo. Crea uno para empezar."
        )
