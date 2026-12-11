"""Ventana principal con navegación adaptativa y workspace central."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QStyle,
    QStackedWidget,
    QVBoxLayout,
    QMessageBox,
    QWidget,
)

from core.platform.work_history import (
    HistoryConflictError,
    HistoryIntegrityError,
    HistoryNotFoundError,
    HistoryValidationError,
)
from ui.pages.files_page import FilesPage
from ui.pages.history_page import HistoryPage
from ui.pages.analysis_page import AnalysisPage
from ui.pages.backups_page import BackupsPage
from ui.pages.home_page import HomePage
from ui.pages.projects_page import ProjectsPage
from ui.pages.reports_page import ReportsPage
from ui.error_messages import safe_error_message
from ui.theme import build_stylesheet


PAGE_TITLES = {
    "home": "Inicio",
    "projects": "Proyectos",
    "data": "Datos",
    "analysis": "Análisis",
    "reports": "Informes",
    "history": "Historial",
    "settings": "Configuración",
}

NAVIGATION = (
    ("home", "Inicio"),
    ("projects", "Proyectos"),
    ("data", "Datos"),
    ("analysis", "Análisis"),
    ("reports", "Informes"),
    ("history", "Historial"),
    ("settings", "Configuración"),
)


class MainWindow(QMainWindow):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.context = context
        self.current_project = None
        self.current_source_file = None
        self.current_analysis_run_id = None
        self.current_page = "home"
        self.setWindowTitle("Orquestador | Análisis empresarial")
        self.resize(1480, 900)
        self.setMinimumSize(860, 600)

        self.setStyleSheet(build_stylesheet())

        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.setCentralWidget(root)

        self.sidebar = self._build_sidebar()
        self.workspace = self._build_workspace()
        self.context_panel = self._build_context_panel()
        root_layout.addWidget(self.sidebar)
        root_layout.addWidget(self.workspace, 1)
        root_layout.addWidget(self.context_panel)

        self._connect_pages()
        projects = self.context.projects.list_projects()
        if projects:
            self._on_project_selected(projects[0])
        else:
            self._on_project_selected(None)
        self.navigate("home")

    def _build_sidebar(self):
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(238)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 18, 12, 18)
        layout.setSpacing(8)

        self.product_identity = QLabel("ORQUESTADOR")
        self.product_identity.setObjectName("productIdentity")
        self.product_identity.setAccessibleName("Orquestador")
        self.product_identity.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.product_identity)
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setStyleSheet("color: #E5E7EB;")
        layout.addWidget(separator)

        navigation_icons = {
            "home": QStyle.StandardPixmap.SP_DirHomeIcon,
            "projects": QStyle.StandardPixmap.SP_DirIcon,
            "data": QStyle.StandardPixmap.SP_DriveHDIcon,
            "analysis": QStyle.StandardPixmap.SP_ComputerIcon,
            "reports": QStyle.StandardPixmap.SP_FileIcon,
            "history": QStyle.StandardPixmap.SP_BrowserReload,
            "settings": QStyle.StandardPixmap.SP_FileDialogDetailedView,
        }
        self.navigation_buttons = {}
        for page_key, label in NAVIGATION:
            button = QPushButton(label)
            button.setObjectName("navigationButton")
            button.setAccessibleName(label)
            button.setToolTip(label)
            button.setIcon(self.style().standardIcon(navigation_icons[page_key]))
            button.setIconSize(QSize(18, 18))
            button.setProperty("compact", False)
            button.setProperty("active", False)
            button.clicked.connect(
                lambda checked=False, key=page_key: self.navigate(key)
            )
            self.navigation_buttons[page_key] = button
            layout.addWidget(button)
        layout.addStretch(1)

        self.sidebar_footer = QLabel("Análisis con evidencia")
        self.sidebar_footer.setStyleSheet("color: #6B7280; padding: 8px;")
        self.sidebar_footer.setAlignment(Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.sidebar_footer)
        return sidebar

    def _build_workspace(self):
        workspace = QFrame()
        workspace.setObjectName("workspace")
        layout = QVBoxLayout(workspace)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.topbar = QFrame()
        self.topbar.setObjectName("topbar")
        topbar_layout = QHBoxLayout(self.topbar)
        topbar_layout.setContentsMargins(26, 18, 26, 18)
        self.page_title = QLabel("Inicio")
        self.page_title.setObjectName("pageTitle")
        self.project_summary = QLabel("Sin proyecto seleccionado")
        self.project_summary.setObjectName("muted")
        self.project_summary.setWordWrap(True)
        self.project_summary.setMaximumWidth(360)
        topbar_layout.addWidget(self.page_title)
        topbar_layout.addStretch(1)
        topbar_layout.addWidget(self.project_summary)
        layout.addWidget(self.topbar)

        self.page_stack = QStackedWidget()
        self.pages = {
            "home": HomePage(self.context, self.navigate),
            "projects": ProjectsPage(self.context.projects),
            "data": FilesPage(
                self.context.source_files,
                self.context.dataset_preparation,
            ),
            "analysis": AnalysisPage(
                self.context.analysis_workflow,
                ai_planner=self.context.ai_analysis_planner,
            ),
            "reports": ReportsPage(
                self.context.business_intelligence,
                self.context.report_generator,
            ),
            "history": HistoryPage(self.context.work_history),
            "settings": BackupsPage(
                self.context.backup_service,
                self.context.config_store,
                manual_backups_enabled=self.context.config.backup_manual_enabled,
                ollama_provider=self.context.ollama_provider,
            ),
        }
        for page in self.pages.values():
            self.page_stack.addWidget(page)

        self.workspace_scroll = QScrollArea()
        self.workspace_scroll.setObjectName("workspaceScroll")
        self.workspace_scroll.setWidgetResizable(True)
        self.workspace_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.workspace_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.workspace_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.workspace_scroll.setWidget(self.page_stack)
        layout.addWidget(self.workspace_scroll, 1)
        return workspace

    def _build_context_panel(self):
        panel = QFrame()
        panel.setObjectName("contextPanel")
        panel.setFixedWidth(265)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 24, 18, 18)
        layout.setSpacing(12)

        heading = QLabel("Contexto del trabajo")
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        self.context_project = QLabel("Sin proyecto")
        self.context_project.setWordWrap(True)
        self.context_source = QLabel("Sin archivo seleccionado")
        self.context_source.setWordWrap(True)
        self.context_status = QLabel("Estado: esperando proyecto")
        self.context_status.setWordWrap(True)
        self.context_audit = QLabel("Auditoría: no ejecutada")
        self.context_audit.setWordWrap(True)

        for label, value in (
            ("Proyecto activo", self.context_project),
            ("Archivo fuente", self.context_source),
            ("Preparación", self.context_status),
            ("Verificación", self.context_audit),
        ):
            caption = QLabel(label)
            caption.setObjectName("muted")
            layout.addWidget(caption)
            layout.addWidget(value)

        layout.addStretch(1)
        privacy = QLabel("Procesamiento local\nSin envío externo automático")
        privacy.setObjectName("muted")
        privacy.setWordWrap(True)
        layout.addWidget(privacy)
        return panel

    def _connect_pages(self):
        self.pages["projects"].project_selected.connect(self._on_project_selected)
        self.pages["data"].source_file_selected.connect(self._on_source_file_selected)
        self.pages["data"].preparation_completed.connect(self._on_preparation_completed)
        self.pages["analysis"].analysis_completed.connect(self._on_analysis_completed)
        self.pages["analysis"].analysis_attempted.connect(self._on_analysis_attempted)
        self.pages["reports"].report_finalized.connect(self._on_report_finalized)
        self.pages["settings"].restoration_completed.connect(
            self._on_backup_restored
        )

    def navigate(self, page_key: str):
        if page_key not in self.pages:
            raise KeyError(f"Página desconocida: {page_key}")
        self.current_page = page_key
        self.page_stack.setCurrentWidget(self.pages[page_key])
        self.page_title.setText(PAGE_TITLES[page_key])
        for key, button in self.navigation_buttons.items():
            button.setProperty("active", key == page_key)
            button.style().unpolish(button)
            button.style().polish(button)

    def _on_project_selected(self, project):
        self.current_project = project
        self.current_source_file = None
        self.current_analysis_run_id = None
        self.pages["history"].set_project(project)
        self.pages["analysis"].set_preparation(None)
        self.pages["reports"].set_workflow_result(None)
        self.context_audit.setText("Auditoría: no ejecutada")
        self.pages["data"].set_project(project)
        self.pages["home"].refresh(project)
        self.context_project.setText(project.name if project else "Sin proyecto")
        self.context_source.setText("Sin archivo seleccionado")
        self.context_status.setText(
            "Estado: proyecto listo" if project else "Estado: esperando proyecto"
        )
        summary = project.name if project else "Sin proyecto seleccionado"
        self.project_summary.setText(summary)
        self.project_summary.setToolTip(summary)

    def _on_source_file_selected(self, source_file):
        self.current_source_file = source_file
        self.current_analysis_run_id = None
        self.context_source.setText(source_file.original_name)
        self.context_status.setText("Estado: archivo registrado y protegido")
        self.pages["analysis"].set_preparation(None)
        self.pages["reports"].set_workflow_result(None)
        self.context_audit.setText("Auditoría: no ejecutada")

    def _on_preparation_completed(self, preparation):
        self.pages["analysis"].set_preparation(preparation)
        self.pages["reports"].set_workflow_result(None)
        self.context_status.setText("Estado: dataset preparado y mappings confirmados")
        self.context_audit.setText("Auditoría: pendiente de ejecutar")

    def _on_analysis_completed(self, workflow_result):
        self.pages["reports"].set_workflow_result(workflow_result)
        if workflow_result is None:
            self.current_analysis_run_id = None
            self.context_audit.setText("Auditoría: no ejecutada")
        elif workflow_result.reportable:
            self.context_audit.setText("Auditoría: verificada")
        else:
            self.context_audit.setText("Auditoría: no verificada")

    def _on_analysis_attempted(self, workflow_result, request):
        if self.current_project is None or self.current_source_file is None:
            self.context_status.setText(
                "No se pudo guardar la ejecución: falta proyecto o archivo fuente."
            )
            return
        try:
            run = self.context.work_history.record_analysis_run(
                self.current_project.id,
                self.current_source_file.id,
                workflow_result,
                request,
            )
        except (HistoryValidationError, OSError, ValueError) as exc:
            self.current_analysis_run_id = None
            self.context_status.setText(
                "No se pudo guardar el historial: "
                + safe_error_message(
                    exc,
                    "Ocurrió un problema de almacenamiento local. Verifica los permisos e inténtalo nuevamente.",
                )
            )
            return
        self.current_analysis_run_id = run.id
        self.pages["history"].refresh()
        self.context_status.setText(
            "Ejecución guardada en el historial."
            if run.reportable
            else "Ejecución guardada; el resultado no quedó verificado."
        )

    def _on_report_finalized(self, artifact):
        if self.current_analysis_run_id is None:
            self.context_status.setText(
                "El informe se generó, pero no se encontró una ejecución histórica asociada."
            )
            return
        try:
            self.context.work_history.record_report_artifact(
                self.current_analysis_run_id,
                artifact,
            )
        except (
            HistoryConflictError,
            HistoryIntegrityError,
            HistoryNotFoundError,
            HistoryValidationError,
            OSError,
            ValueError,
        ) as exc:
            self.context_status.setText(
                "El informe se generó, pero no se pudo registrar en el historial: "
                + safe_error_message(
                    exc,
                    "Ocurrió un problema de almacenamiento local. Verifica los permisos e inténtalo nuevamente.",
                )
            )
            return
        self.pages["history"].refresh()
        self.context_status.setText("Informe final guardado en el historial del proyecto.")

    def _on_backup_restored(self, result):
        projects = self.context.projects.list_projects()
        self._on_project_selected(projects[0] if projects else None)
        self.context_status.setText(
            "Respaldo restaurado. "
            f"Copia de seguridad previa: {result.safety_backup.path.name}."
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "context_panel"):
            return

        width = event.size().width()
        show_context = width >= 1240
        compact_navigation = width < 980

        self.context_panel.setVisible(show_context)
        self.sidebar.setFixedWidth(76 if compact_navigation else 238)
        self.product_identity.setText("O" if compact_navigation else "ORQUESTADOR")
        self.product_identity.setToolTip(
            "Orquestador" if compact_navigation else ""
        )
        self.sidebar_footer.setVisible(not compact_navigation)
        self.project_summary.setVisible(width >= 980)
        self.project_summary.setToolTip(self.project_summary.text())

        labels = dict(NAVIGATION)
        for page_key, button in self.navigation_buttons.items():
            button.setText("" if compact_navigation else labels[page_key])
            button.setToolTip(labels[page_key] if compact_navigation else "")
            button.setAccessibleName(labels[page_key])
            button.setProperty("compact", compact_navigation)
            button.style().unpolish(button)
            button.style().polish(button)

    def closeEvent(self, event):
        if self.pages["settings"].operation_in_progress:
            QMessageBox.information(
                self,
                "Operación de respaldos en curso",
                "Espera a que termine la operación de respaldos antes de cerrar.",
            )
            event.ignore()
            return
        if self.pages["settings"].models_in_progress:
            QMessageBox.information(
                self,
                "Consulta de modelos en curso",
                "Espera a que termine la consulta de modelos locales antes de cerrar.",
            )
            event.ignore()
            return
        if self.pages["analysis"].planning_in_progress:
            QMessageBox.information(
                self,
                "Plan de análisis en curso",
                "Espera a que termine la solicitud al Gateway antes de cerrar.",
            )
            event.ignore()
            return
        super().closeEvent(event)
