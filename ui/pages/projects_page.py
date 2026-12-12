"""Gestión visual de proyectos locales."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.error_messages import safe_error_message
from ui.theme import (
    PAGE_CONTENT_MARGINS,
    PAGE_SECTION_SPACING,
    SURFACE_CONTENT_MARGINS,
)


class ProjectsPage(QWidget):
    project_selected = Signal(object)

    def __init__(self, project_service, parent=None):
        super().__init__(parent)
        self.project_service = project_service
        self.name_input = QLineEdit()
        self.name_input.setAccessibleName("Nombre del proyecto")
        self.name_input.setPlaceholderText("Ej. Cierre financiero mensual")
        self.name_label = QLabel("Nombre del proyecto")
        self.name_label.setBuddy(self.name_input)

        self.description_input = QLineEdit()
        self.description_input.setAccessibleName("Descripción (opcional)")
        self.description_input.setPlaceholderText("Agrega una referencia para identificarlo")
        self.description_label = QLabel("Descripción (opcional)")
        self.description_label.setBuddy(self.description_input)
        self.create_button = QPushButton("Crear trabajo")
        self.create_button.setObjectName("primaryButton")
        self.project_list = QListWidget()
        self.message_label = QLabel()
        self.message_label.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*PAGE_CONTENT_MARGINS)
        layout.setSpacing(PAGE_SECTION_SPACING)

        form = QFrame()
        form.setObjectName("surface")
        form_layout = QVBoxLayout(form)
        form_layout.setContentsMargins(*SURFACE_CONTENT_MARGINS)
        form_layout.addWidget(QLabel("Comenzar un trabajo"))
        form_layout.addWidget(self.name_label)
        form_layout.addWidget(self.name_input)
        form_layout.addWidget(self.description_label)
        form_layout.addWidget(self.description_input)
        form_layout.addWidget(self.create_button)
        layout.addWidget(form)

        self.projects_heading = QLabel("Trabajos guardados")
        self.empty_state = QLabel(
            "Aún no hay trabajos guardados. Crea uno para empezar."
        )
        self.empty_state.setObjectName("muted")
        self.empty_state.setWordWrap(True)
        layout.addWidget(self.projects_heading)
        layout.addWidget(self.empty_state)
        layout.addWidget(self.project_list, 1)
        layout.addWidget(self.message_label)

        self.create_button.clicked.connect(self.create_project)
        self.project_list.itemClicked.connect(self._select_item)
        self.refresh()

    def refresh(self):
        self.project_list.clear()
        projects = self.project_service.list_projects()
        has_projects = bool(projects)
        self.projects_heading.setVisible(has_projects)
        self.empty_state.setVisible(not has_projects)
        self.project_list.setVisible(has_projects)

        for project in projects:
            item = QListWidgetItem(project.name)
            item.setData(Qt.ItemDataRole.UserRole, project.id)
            tooltip = project.name
            if project.description:
                tooltip = f"{project.name}\n{project.description}"
            item.setToolTip(tooltip)
            self.project_list.addItem(item)

    def select_project(self, project_id):
        for row in range(self.project_list.count()):
            item = self.project_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == project_id:
                self.project_list.setCurrentItem(item)
                return
        self.project_list.clearSelection()

    def create_project(self):
        try:
            project = self.project_service.create_project(
                self.name_input.text(),
                self.description_input.text(),
            )
        except (ValueError, OSError) as exc:
            self.message_label.setText(
                safe_error_message(
                    exc,
                    "No se pudo crear el proyecto por un problema de almacenamiento local.",
                )
            )
            return None
        self.name_input.clear()
        self.description_input.clear()
        self.message_label.setText(f"Proyecto creado: {project.name}")
        self.refresh()
        self.project_selected.emit(project)
        return project

    def _select_item(self, item):
        project_id = item.data(Qt.ItemDataRole.UserRole)
        project = self.project_service.get_project(project_id)
        self.project_selected.emit(project)
