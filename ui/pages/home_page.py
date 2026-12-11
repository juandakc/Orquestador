"""Inicio del workspace con accesos rápidos y estado del proyecto."""

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class HomePage(QWidget):
    def __init__(self, context, on_navigate, parent=None):
        super().__init__(parent)
        self.context = context
        self.on_navigate = on_navigate
        self.project_count = QLabel("0")
        self.file_count = QLabel("0")
        self.status_label = QLabel("Selecciona o crea un proyecto para comenzar.")
        self.status_label.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(18)
        title = QLabel("Centro de análisis")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        subtitle = QLabel(
            "Prepara fuentes, analiza información y genera informes empresariales con evidencia verificable."
        )
        subtitle.setObjectName("muted")
        layout.addWidget(subtitle)

        cards = QHBoxLayout()
        cards.addWidget(self._metric_card("Proyectos", self.project_count))
        cards.addWidget(self._metric_card("Archivos fuente", self.file_count))
        layout.addLayout(cards)

        actions = QFrame()
        actions.setObjectName("surface")
        actions_layout = QVBoxLayout(actions)
        actions_layout.setContentsMargins(20, 20, 20, 20)
        heading = QLabel("Comienza tu trabajo")
        heading.setObjectName("sectionTitle")
        actions_layout.addWidget(heading)
        project_button = QPushButton("Crear o seleccionar proyecto")
        project_button.setObjectName("primaryButton")
        data_button = QPushButton("Consultar archivos fuente")
        actions_layout.addWidget(project_button)
        actions_layout.addWidget(data_button)
        project_button.clicked.connect(lambda: self.on_navigate("projects"))
        data_button.clicked.connect(lambda: self.on_navigate("data"))
        layout.addWidget(actions)
        layout.addWidget(self.status_label)
        layout.addStretch(1)
        self.refresh()

    @staticmethod
    def _metric_card(label, value_label):
        card = QFrame()
        card.setObjectName("surface")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 18, 18, 18)
        title = QLabel(label)
        title.setObjectName("muted")
        value_label.setObjectName("pageTitle")
        layout.addWidget(title)
        layout.addWidget(value_label)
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
