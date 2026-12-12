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
    QMenu,
    QProgressBar,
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
        self.current_preparation = None
        self.current_workflow_result = None
        self.workflow_step = 0
        self.workflow_stage_labels = (
            "Cargar archivo",
            "Revisar estructura",
            "Preparar datos",
            "Definir análisis",
            "Revisar plan",
            "Resultados y auditoría",
            "Informe",
        )
        self.workflow_stage_pages = (
            "data", "data", "data", "analysis", "analysis", "analysis", "reports"
        )
        self.current_page = "data"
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
        self.pages["projects"].hide()
        self.pages["data"].prepare_button.hide()
        self.project_summary.hide()
        self._on_project_selected(None)
        self.sidebar.hide()
        self.context_panel.hide()
        self.navigate("data")
        self._update_workflow_controls()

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
        self.workspace_identity = QLabel("ORQUESTADOR")
        self.workspace_identity.setObjectName("productIdentity")
        self.workspace_identity.setAccessibleName("Orquestador")
        self.page_title = QLabel("Cargar archivo")
        self.page_title.setObjectName("pageTitle")
        self.project_summary = QLabel("Sin proyecto seleccionado")
        self.project_summary.setObjectName("muted")
        self.project_summary.setWordWrap(True)
        self.project_summary.setMaximumWidth(360)
        topbar_layout.addWidget(self.workspace_identity)
        topbar_layout.addSpacing(24)
        topbar_layout.addWidget(self.page_title)
        topbar_layout.addStretch(1)
        topbar_layout.addWidget(self.project_summary)
        self.more_button = QPushButton("Más")
        self.more_button.setObjectName("secondaryButton")
        self.more_menu = QMenu(self)
        history_action = self.more_menu.addAction("Historial")
        settings_action = self.more_menu.addAction("Configuración")
        self.more_menu.addSeparator()
        return_action = self.more_menu.addAction("Volver al trabajo")
        history_action.triggered.connect(lambda: self.navigate("history"))
        settings_action.triggered.connect(lambda: self.navigate("settings"))
        return_action.triggered.connect(self._return_to_workflow)
        self.more_button.setMenu(self.more_menu)
        topbar_layout.addWidget(self.more_button)
        layout.addWidget(self.topbar)

        self.page_stack = QStackedWidget()
        self.pages = {
            "home": HomePage(self.context, self.navigate),
            "projects": ProjectsPage(self.context.projects),
            "data": FilesPage(
                self.context.source_files,
                self.context.dataset_preparation,
                self.context.projects,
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

        self.workflow_footer = QFrame()
        self.workflow_footer.setObjectName("workflowFooter")
        footer_layout = QVBoxLayout(self.workflow_footer)
        footer_layout.setContentsMargins(28, 10, 28, 18)
        footer_layout.setSpacing(8)
        self.workflow_progress_label = QLabel("Paso 1 de 7 · Cargar archivo")
        self.workflow_progress_label.setObjectName("muted")
        self.workflow_progress = QProgressBar()
        self.workflow_progress.setRange(0, 7)
        self.workflow_progress.setValue(1)
        self.workflow_progress.setTextVisible(False)
        self.workflow_progress.setFixedHeight(5)
        footer_layout.addWidget(self.workflow_progress_label)
        footer_layout.addWidget(self.workflow_progress)
        actions = QHBoxLayout()
        actions.addStretch(1)
        self.back_button = QPushButton("Atrás")
        self.continue_button = QPushButton("Continuar")
        self.continue_button.setObjectName("primaryButton")
        actions.addWidget(self.back_button)
        actions.addWidget(self.continue_button)
        footer_layout.addLayout(actions)
        layout.addWidget(self.workflow_footer)
        self.back_button.clicked.connect(self._go_back)
        self.continue_button.clicked.connect(self._continue_workflow)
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
        self.context_status = QLabel("Estado: esperando archivo")
        self.context_status.setWordWrap(True)
        self.context_audit = QLabel("Auditoría: no ejecutada")
        self.context_audit.setWordWrap(True)

        for label, value in (
            ("Espacio de trabajo", self.context_project),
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
        self.pages["data"].project_created.connect(self._on_project_selected)
        self.pages["data"].source_file_selected.connect(self._on_source_file_selected)
        self.pages["data"].preparation_opened.connect(self._on_preparation_opened)
        self.pages["data"].preparation_closed.connect(self._on_preparation_closed)
        self.pages["data"].preparation_stage_changed.connect(
            self._on_preparation_stage_changed
        )
        self.pages["data"].preparation_state_changed.connect(
            self._update_workflow_controls
        )
        self.pages["data"].preparation_completed.connect(self._on_preparation_completed)
        self.pages["analysis"].plan_ready.connect(self._on_plan_ready)
        self.pages["analysis"].plan_invalidated.connect(self._on_plan_invalidated)
        self.pages["analysis"].planning_finished.connect(
            self._update_workflow_controls
        )
        self.pages["analysis"].request_changed.connect(
            self._update_workflow_controls
        )
        self.pages["analysis"].analysis_completed.connect(self._on_analysis_completed)
        self.pages["analysis"].analysis_attempted.connect(self._on_analysis_attempted)
        self.pages["reports"].report_finalized.connect(self._on_report_finalized)
        self.pages["reports"].workflow_state_changed.connect(
            self._update_workflow_controls
        )
        self.pages["settings"].restoration_completed.connect(
            self._on_backup_restored
        )

    def navigate(self, page_key: str):
        if page_key not in self.pages:
            raise KeyError(f"Página desconocida: {page_key}")
        self.current_page = page_key
        self.page_stack.setCurrentWidget(self.pages[page_key])
        if page_key in {"data", "analysis", "reports"}:
            if page_key == "data":
                review = self.pages["data"].preparation_dialog
                self.workflow_step = (
                    review.review_stage
                    if review is not None and not review.isHidden()
                    else 0
                )
            elif page_key == "analysis":
                if self.current_workflow_result is not None:
                    self.workflow_step = 5
                elif self.pages["analysis"].ai_plan is not None:
                    self.workflow_step = 4
                else:
                    self.workflow_step = 3
            else:
                self.workflow_step = 6
            self.workflow_footer.show()
            self.page_title.setText(self.workflow_stage_labels[self.workflow_step])
        else:
            self.workflow_footer.hide()
            self.page_title.setText(PAGE_TITLES[page_key])
        self._update_workflow_controls()

    def _on_project_selected(self, project):
        self.current_project = project
        if project is not None:
            self.pages["projects"].name_input.clear()
        self.current_preparation = None
        self.current_workflow_result = None
        self.current_source_file = None
        self.current_analysis_run_id = None
        self.pages["history"].set_project(project)
        self.pages["analysis"].set_preparation(None)
        self.pages["reports"].set_workflow_result(None)
        self.context_audit.setText("Auditoría: no ejecutada")
        self.pages["data"].set_project(project)
        self.pages["home"].refresh(project)
        self.pages["projects"].refresh()
        self._update_workflow_controls()
        self.context_project.setText(project.name if project else "Sin proyecto")
        self.context_source.setText("Sin archivo seleccionado")
        self.context_status.setText(
            "Estado: espacio de trabajo preparado" if project else "Estado: esperando archivo"
        )
        summary = project.name if project else "Sin proyecto seleccionado"
        self.project_summary.setText(summary)
        self.project_summary.setToolTip(summary)

    def _on_source_file_selected(self, source_file):
        self.current_source_file = source_file
        self.current_preparation = None
        self.current_workflow_result = None
        self.current_analysis_run_id = None
        self.context_source.setText(source_file.original_name)
        self.context_status.setText("Estado: archivo registrado y protegido")
        self.pages["analysis"].set_preparation(None)
        self.pages["reports"].set_workflow_result(None)
        self.context_audit.setText("Auditoría: no ejecutada")
        self._update_workflow_controls()

    def _on_preparation_completed(self, preparation):
        self.current_preparation = preparation
        self.pages["analysis"].set_preparation(preparation)
        self.pages["reports"].set_workflow_result(None)
        self.context_status.setText("Estado: datos preparados y asignaciones confirmadas")
        self.context_audit.setText("Auditoría: pendiente de ejecutar")
        if self.current_page == "data":
            self.navigate("analysis")

    def _on_preparation_stage_changed(self, stage):
        if self.current_page == "data":
            self.workflow_step = stage
            self.page_title.setText(self.workflow_stage_labels[stage])
            self._update_workflow_controls()

    def _on_plan_ready(self, plan):
        if self.current_page == "analysis":
            self.workflow_step = 4
            self.page_title.setText(self.workflow_stage_labels[4])
            self._update_workflow_controls()

    def _on_plan_invalidated(self):
        if self.current_page == "analysis" and self.workflow_step == 4:
            self.workflow_step = 3
            self.page_title.setText(self.workflow_stage_labels[3])
            self._update_workflow_controls()

    def _on_analysis_completed(self, workflow_result):
        self.current_workflow_result = workflow_result
        self.pages["reports"].set_workflow_result(workflow_result)
        if self.current_page == "analysis" and workflow_result is not None:
            self.workflow_step = 5
            self.page_title.setText(self.workflow_stage_labels[5])
        self._update_workflow_controls()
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
        self._update_workflow_controls()

    def _on_backup_restored(self, result):
        projects = self.context.projects.list_projects()
        self._on_project_selected(projects[0] if projects else None)
        self.context_status.setText(
            "Respaldo restaurado. "
            f"Copia de seguridad previa: {result.safety_backup.path.name}."
        )


    def _update_workflow_controls(self):
        if not hasattr(self, "workflow_footer"):
            return
        if self.current_page not in {"data", "analysis", "reports"}:
            return

        self.workflow_progress_label.setText(
            f"Paso {self.workflow_step + 1} de 7 · "
            f"{self.workflow_stage_labels[self.workflow_step]}"
        )
        self.workflow_progress.setValue(self.workflow_step + 1)
        self.back_button.setEnabled(0 < self.workflow_step < 6)
        self.continue_button.show()

        if self.workflow_step == 0:
            ready = self.current_source_file is not None
            label = "Continuar"
        elif self.workflow_step == 1:
            review = self.pages["data"].preparation_dialog
            ready = review is not None and review.can_build_dataset
            label = "Generar vista previa"
        elif self.workflow_step == 2:
            review = self.pages["data"].preparation_dialog
            ready = review is not None and review.can_validate_mappings
            label = "Confirmar columnas y continuar"
        elif self.workflow_step == 3:
            analysis = self.pages["analysis"]
            if analysis.ai_planner is None:
                ready = False
                label = "Define el análisis"
            else:
                ready = (
                    bool(analysis.plan_request_input.toPlainText().strip())
                    and analysis.generate_plan_button.isEnabled()
                    and not analysis.planning_in_progress
                )
                label = "Proponer análisis"
        elif self.workflow_step == 4:
            analysis = self.pages["analysis"]
            ready = bool(
                analysis.ai_plan is not None
                and analysis.ai_plan.is_executable
                and analysis.approve_plan_button.isEnabled()
            )
            label = "Aprobar plan y ejecutar"
        elif self.workflow_step == 5:
            ready = bool(
                self.current_workflow_result is not None
                and getattr(self.current_workflow_result, "reportable", False)
            )
            label = "Continuar al informe"
        else:
            reports = self.pages["reports"]
            if reports.artifact is not None:
                ready = True
                label = "Finalizar"
            elif reports.business_result is None:
                ready = bool(
                    self.current_workflow_result is not None
                    and getattr(self.current_workflow_result, "reportable", False)
                )
                label = "Preparar informe"
            elif not reports.business_result.reportable:
                ready = False
                label = "Revisar advertencias"
            elif reports.preview is None:
                ready = True
                label = "Generar vista previa"
            elif not reports.preview_opened:
                ready = True
                label = "Abrir vista previa"
            elif not reports.approval_check.isChecked():
                ready = False
                label = "Revisar y aprobar borrador"
            else:
                ready = reports.finalize_button.isEnabled()
                label = "Aprobar y generar informe"

        self.continue_button.setText(label)
        self.continue_button.setEnabled(ready)

    def _go_back(self):
        if self.workflow_step == 1:
            self.pages["data"]._show_upload_view()
            return
        if self.workflow_step == 2:
            review = self.pages["data"].preparation_dialog
            if review is not None:
                review.return_to_structure_review()
            return
        if self.workflow_step in {3, 4, 5}:
            if self.workflow_step == 3:
                self.navigate("data")
                self.pages["data"]._open_preparation()
                return
            self.workflow_step = 3 if self.workflow_step == 4 else (
                4 if self.pages["analysis"].ai_plan is not None else 3
            )
            if self.workflow_step == 4:
                plan = self.pages["analysis"].ai_plan
                self.pages["analysis"].approve_plan_button.setEnabled(
                    plan is not None and plan.is_executable
                )
            self.page_title.setText(self.workflow_stage_labels[self.workflow_step])
            self._update_workflow_controls()
            return
        if self.workflow_step == 6:
            self.navigate("analysis")

    def _return_to_workflow(self):
        target_step = self.workflow_step
        if target_step in {0, 1, 2}:
            self.navigate("data")
            if target_step in {1, 2}:
                self.pages["data"]._open_preparation()
        elif target_step in {3, 4, 5}:
            self.navigate("analysis")
            self.workflow_step = 5 if self.current_workflow_result is not None else (
                4 if self.pages["analysis"].ai_plan is not None else 3
            )
            self.page_title.setText(self.workflow_stage_labels[self.workflow_step])
            self._update_workflow_controls()
        else:
            self.navigate("reports")

    def _on_preparation_opened(self):
        if self.current_page == "data":
            review = self.pages["data"].preparation_dialog
            self.workflow_step = review.review_stage if review is not None else 1
            self.page_title.setText(self.workflow_stage_labels[self.workflow_step])
            self._update_workflow_controls()

    def _on_preparation_closed(self):
        if self.current_page == "data":
            self.workflow_step = 0
            self.page_title.setText(self.workflow_stage_labels[0])
            self._update_workflow_controls()

    def _continue_workflow(self):
        if self.workflow_step == 0:
            if self.current_source_file is not None:
                self.pages["data"]._open_preparation()
        elif self.workflow_step == 1:
            review = self.pages["data"].preparation_dialog
            if review is not None:
                review.build_dataset()
        elif self.workflow_step == 2:
            review = self.pages["data"].preparation_dialog
            if review is not None:
                review.validate_mappings()
        elif self.workflow_step == 3:
            analysis = self.pages["analysis"]
            if analysis.ai_planner is not None:
                analysis.propose_ai_plan()
                self._update_workflow_controls()
            else:
                analysis.run_analysis()
        elif self.workflow_step == 4:
            self.pages["analysis"].approve_ai_plan()
            self._update_workflow_controls()
        elif self.workflow_step == 5:
            if self.current_workflow_result is not None and self.current_workflow_result.reportable:
                self.navigate("reports")
        elif self.workflow_step == 6:
            reports = self.pages["reports"]
            if reports.artifact is None:
                if reports.business_result is None:
                    reports.build_business_intelligence()
                elif reports.preview is None:
                    reports.generate_preview()
                elif not reports.preview_opened:
                    reports.open_preview()
                elif reports.approval_check.isChecked():
                    reports.finalize_report()
                self._update_workflow_controls()
                return
            QMessageBox.information(
                self,
                "Trabajo finalizado",
                "El análisis y el informe quedaron guardados. Puedes iniciar otro trabajo cuando lo necesites.",
            )
            self.current_project = None
            self.current_source_file = None
            self.current_preparation = None
            self.current_workflow_result = None
            self.current_analysis_run_id = None
            self.pages["analysis"].set_preparation(None)
            self.pages["reports"].set_workflow_result(None)
            self.pages["projects"].refresh()
            self._on_project_selected(None)
            self.navigate("data")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "sidebar"):
            self.sidebar.hide()
        if hasattr(self, "context_panel"):
            self.context_panel.hide()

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
