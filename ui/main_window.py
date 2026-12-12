"""Ventana única con un recorrido guiado para completar un análisis."""

import sqlite3
from dataclasses import dataclass

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QScrollArea,
    QStackedWidget,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.platform.work_history import (
    HistoryConflictError,
    HistoryIntegrityError,
    HistoryNotFoundError,
    HistoryValidationError,
)
from core.platform.workflow_drafts import WorkflowDraftError
from ui.error_messages import safe_error_message
from ui.pages.analysis_page import AnalysisPage
from ui.pages.backups_page import BackupsPage
from ui.pages.files_page import FilesPage
from ui.pages.history_page import HistoryPage
from ui.pages.preparation_dialog import PreparationDialog
from ui.pages.projects_page import ProjectsPage
from ui.pages.reports_page import ReportsPage
from ui.theme import (
    CONTROL_SPACING,
    PAGE_CONTENT_MARGINS,
    PAGE_SECTION_SPACING,
    PRODUCT_COLORS,
    TOPBAR_CONTENT_MARGINS,
    build_stylesheet,
)


@dataclass(frozen=True)
class WorkflowStep:
    key: str
    label: str
    instruction: str


WORKFLOW_STEPS = (
    WorkflowStep("start", "Cargar archivo", "Carga un Excel o CSV para comenzar."),
    WorkflowStep("files", "Revisar archivo", "Comprueba la información detectada y continúa."),
    WorkflowStep("review", "Preparar datos", "Revisa calidad y confirma el significado de las columnas."),
    WorkflowStep("analysis", "Definir análisis", "Describe qué necesitas conocer."),
    WorkflowStep("plan", "Revisar plan", "Revisa indicadores, filtros y supuestos antes de ejecutar."),
    WorkflowStep("results", "Resultados y auditoría", "Revisa resultados verificados y advertencias."),
    WorkflowStep("report", "Informe", "Genera, revisa y aprueba el informe."),
)
_STEP_INDEX = {step.key: index for index, step in enumerate(WORKFLOW_STEPS)}
_STEP_PAGE = {
    "start": "data",
    "files": "review",
    "review": "review",
    "analysis": "analysis",
    "plan": "analysis",
    "results": "analysis",
    "report": "reports",
}
_LEGACY_PAGE_STEPS = {
    "home": "start",
    "projects": "start",
    "data": "files",
    "analysis": "analysis",
    "reports": "report",
}


class MainWindow(QMainWindow):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.context = context
        self.current_project = None
        self.current_source_file = None
        self.current_analysis_run_id = None
        self.current_workflow_result = None
        self.current_step = "start"
        self.current_page = "projects"
        self._auxiliary_page = None
        self._preparation_page = None
        self._saved_state = {}
        self._resume_message = ""
        self.setWindowTitle("Orquestador | Análisis empresarial")
        self.resize(1480, 900)
        self.setMinimumSize(820, 600)

        self.setStyleSheet(build_stylesheet() + self._stylesheet())

        root = QWidget()
        root.setObjectName("appRoot")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.setCentralWidget(root)
        root_layout.addWidget(self._build_topbar())
        root_layout.addWidget(self._build_workflow_header())
        root_layout.addWidget(self._build_workspace(), 1)
        root_layout.addWidget(self._build_workflow_footer())
        self.context_status = self.workflow_status
        self.context_audit = self.pages["analysis"].audit_label

        self._draft_timer = QTimer(self)
        self._draft_timer.setSingleShot(True)
        self._draft_timer.setInterval(350)
        self._draft_timer.timeout.connect(self._save_workflow_draft)

        self._connect_pages()
        self._restore_saved_draft()
        self._update_workflow_view()

    @staticmethod
    def _stylesheet():
        return f"""
        QWidget#appRoot, QFrame#workspace, QScrollArea#workspaceScroll,
        QStackedWidget {{ background: {PRODUCT_COLORS["background"]}; }}
        QFrame#topbar {{
            background: {PRODUCT_COLORS["surface"]};
            border-bottom: 1px solid {PRODUCT_COLORS["border"]};
        }}
        QLabel#productIdentity {{
            color: {PRODUCT_COLORS["text"]};
            font-size: 12pt;
            font-weight: 600;
        }}
        QLabel#pageTitle {{
            color: {PRODUCT_COLORS["text"]};
            font-size: 18pt;
            font-weight: 600;
        }}
        QLabel#muted {{ color: {PRODUCT_COLORS["muted"]}; }}
        QLabel#workflowInstruction {{
            color: {PRODUCT_COLORS["muted"]};
            font-size: 10pt;
        }}
        QLabel#workflowStatus {{
            color: {PRODUCT_COLORS["muted"]};
            background: {PRODUCT_COLORS["surface_subtle"]};
            border-radius: 6px;
            padding: 8px 10px;
        }}
        QProgressBar {{
            border: none;
            background: {PRODUCT_COLORS["border_subtle"]};
            border-radius: 2px;
            max-height: 4px;
        }}
        QProgressBar::chunk {{
            background: {PRODUCT_COLORS["accent"]};
            border-radius: 2px;
        }}
        QPushButton#primaryButton {{
            background: {PRODUCT_COLORS["accent"]};
            color: {PRODUCT_COLORS["surface"]};
            border: none;
            border-radius: 8px;
            padding: 10px 18px;
            font-weight: 600;
        }}
        QPushButton#primaryButton:hover {{ background: {PRODUCT_COLORS["primary_hover"]}; }}
        QPushButton#primaryButton:disabled {{
            background: {PRODUCT_COLORS["primary_disabled_surface"]};
            color: {PRODUCT_COLORS["primary_disabled_text"]};
        }}
        QPushButton {{
            background: {PRODUCT_COLORS["surface"]};
            color: {PRODUCT_COLORS["text"]};
            border: 1px solid {PRODUCT_COLORS["border"]};
            border-radius: 8px;
            padding: 9px 14px;
        }}
        QPushButton:hover {{ background: {PRODUCT_COLORS["surface_hover"]}; }}
        QScrollArea#workspaceScroll {{ border: none; }}
        """

    def _build_topbar(self):
        self.topbar = QFrame()
        self.topbar.setObjectName("topbar")
        layout = QHBoxLayout(self.topbar)
        layout.setContentsMargins(*TOPBAR_CONTENT_MARGINS)
        layout.setSpacing(PAGE_SECTION_SPACING)

        self.product_identity = QLabel("ORQUESTADOR")
        self.product_identity.setObjectName("productIdentity")
        layout.addWidget(self.product_identity)
        layout.addSpacing(CONTROL_SPACING)
        self.page_title = QLabel("Comenzar")
        self.page_title.setObjectName("pageTitle")
        layout.addWidget(self.page_title)
        layout.addStretch(1)

        self.project_summary = QLabel("Trabajo nuevo")
        self.project_summary.setObjectName("muted")
        self.project_summary.setWordWrap(True)
        self.project_summary.setMaximumWidth(360)
        layout.addWidget(self.project_summary)

        self.more_menu = QMenu(self)
        self.history_action = self.more_menu.addAction("Historial")
        self.settings_action = self.more_menu.addAction("Configuración")
        self.history_action.triggered.connect(
            lambda: self._show_auxiliary_page("history")
        )
        self.settings_action.triggered.connect(
            lambda: self._show_auxiliary_page("settings")
        )
        self.more_button = QToolButton()
        self.more_button.setText("Más")
        self.more_button.setAccessibleName("Más opciones")
        self.more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more_button.setMenu(self.more_menu)
        layout.addWidget(self.more_button)
        return self.topbar

    def _build_workflow_header(self):
        header = QWidget()
        layout = QVBoxLayout(header)
        layout.setContentsMargins(32, 16, 32, 8)
        layout.setSpacing(8)
        self.progress_label = QLabel("Paso 1 de 7 · Comenzar")
        self.progress_label.setObjectName("muted")
        self.step_indicator = QProgressBar()
        self.step_indicator.setAccessibleName("Progreso del trabajo")
        self.step_indicator.setRange(0, len(WORKFLOW_STEPS))
        self.step_indicator.setValue(1)
        self.step_indicator.setTextVisible(False)
        self.step_instruction = QLabel(WORKFLOW_STEPS[0].instruction)
        self.step_instruction.setObjectName("workflowInstruction")
        self.step_instruction.setWordWrap(True)
        layout.addWidget(self.progress_label)
        layout.addWidget(self.step_indicator)
        layout.addWidget(self.step_instruction)
        return header

    def _build_workspace(self):
        workspace = QFrame()
        workspace.setObjectName("workspace")
        layout = QVBoxLayout(workspace)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.page_stack = QStackedWidget()
        self.pages = {
            "projects": ProjectsPage(self.context.projects),
            "data": FilesPage(
                self.context.source_files,
                self.context.dataset_preparation,
                self.context.projects,
                ai_interpreter=self.context.ai_data_interpreter,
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
        self._review_placeholder = QLabel(
            "Agrega un archivo para comenzar su revisión."
        )
        self._review_placeholder.setContentsMargins(*PAGE_CONTENT_MARGINS)
        self._review_placeholder.setObjectName("muted")
        self.pages["review"] = self._review_placeholder
        self.pages["finish"] = self._build_finish_page()
        for page in self.pages.values():
            self.page_stack.addWidget(page)
        self.pages["data"].prepare_button.hide()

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

    def _build_finish_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(*PAGE_CONTENT_MARGINS)
        layout.setSpacing(PAGE_SECTION_SPACING)
        self.finish_heading = QLabel("Trabajo guardado")
        self.finish_heading.setObjectName("sectionTitle")
        self.finish_detail = QLabel(
            "El análisis y el informe quedaron guardados en el historial del proyecto."
        )
        self.finish_detail.setWordWrap(True)
        self.finish_report_summary = QLabel()
        self.finish_report_summary.setObjectName("muted")
        layout.addWidget(self.finish_heading)
        layout.addWidget(self.finish_detail)
        layout.addWidget(self.finish_report_summary)
        layout.addStretch(1)
        return page

    def _build_workflow_footer(self):
        footer = QWidget()
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(32, 8, 32, 18)
        footer_layout.setSpacing(CONTROL_SPACING)
        self.workflow_status = QLabel()
        self.workflow_status.setObjectName("workflowStatus")
        self.workflow_status.setWordWrap(True)
        actions = QHBoxLayout()
        self.back_button = QPushButton("Atrás")
        self.continue_button = QPushButton("Continuar")
        self.continue_button.setObjectName("primaryButton")
        actions.addWidget(self.back_button)
        actions.addStretch(1)
        actions.addWidget(self.continue_button)
        footer_layout.addWidget(self.workflow_status)
        footer_layout.addLayout(actions)
        self.back_button.clicked.connect(self._go_back)
        self.continue_button.clicked.connect(self._continue)
        return footer

    def _connect_pages(self):
        self.pages["projects"].project_selected.connect(self._on_project_selected)
        self.pages["data"].project_created.connect(self._on_project_selected)
        self.pages["data"].source_file_selected.connect(self._on_source_file_selected)
        self.pages["data"].preparation_completed.connect(
            self._on_preparation_completed
        )
        self.pages["analysis"].analysis_completed.connect(self._on_analysis_completed)
        self.pages["analysis"].analysis_attempted.connect(self._on_analysis_attempted)
        self.pages["analysis"].plan_ready.connect(self._on_plan_ready)
        self.pages["analysis"].draft_changed.connect(self._schedule_draft_save)
        self.pages["reports"].report_finalized.connect(self._on_report_finalized)
        self.pages["reports"].draft_changed.connect(self._schedule_draft_save)
        self.pages["settings"].restoration_completed.connect(self._on_backup_restored)

    def _restore_saved_draft(self):
        try:
            draft = self.context.workflow_drafts.load()
        except (WorkflowDraftError, OSError, sqlite3.Error):
            self._resume_message = (
                "No se pudo recuperar el progreso guardado. Puedes iniciar un trabajo nuevo."
            )
            self.workflow_status.setText(self._resume_message)
            return
        if draft is None:
            return

        self._saved_state = draft["state"]
        project_id = draft["project_id"]
        source_file_id = draft["source_file_id"]
        try:
            if project_id is not None:
                self._on_project_selected(self.context.projects.get_project(project_id))
                self._saved_state = draft["state"]
            if source_file_id is not None:
                source_file = self.context.source_files.get_source_file(source_file_id)
                if self.current_project is None or source_file.project_id != self.current_project.id:
                    raise ValueError("El archivo guardado no pertenece al trabajo activo.")
                self.pages["data"].select_source_file(source_file_id)
                self.current_source_file = source_file
                self.context_source_label(source_file.original_name)
        except (LookupError, OSError, ValueError) as exc:
            self._resume_message = safe_error_message(
                exc,
                "No se pudo recuperar el trabajo guardado. Elige un proyecto y un archivo.",
            )
            self.current_step = "start"
            self.workflow_status.setText(self._resume_message)
            return

        state = self._saved_state
        preparation_state = state.get("preparation")
        saved_step = draft["step"]
        if (
            self.current_source_file is not None
            and isinstance(preparation_state, dict)
            and saved_step in {"review", "analysis", "results", "report", "finish"}
        ):
            preparation_page = self._ensure_preparation_page(restore=False)
            preparation_page.restore_draft_state(preparation_state)

        self.pages["reports"].restore_draft_state(state.get("report", {}))
        if self.pages["analysis"].preparation is not None:
            self.pages["analysis"].restore_draft_state(state.get("analysis", {}))

        if saved_step in {"results", "report"}:
            self.current_step = "analysis"
            self._resume_message = (
                "La ejecución anterior permanece en Historial. Revisa la solicitud "
                "guardada y ejecútala de nuevo para continuar."
            )
        else:
            self.current_step = saved_step
            if saved_step in {"finish", "files"} and saved_step == "finish":
                self.current_step = "report"
        if self._resume_message:
            self.workflow_status.setText(self._resume_message)

    def _ensure_preparation_page(self, *, restore=True):
        if self.current_source_file is None:
            return None
        if (
            self._preparation_page is not None
            and self._preparation_page.source_file.id == self.current_source_file.id
        ):
            return self._preparation_page

        old_page = self.pages["review"]
        if old_page is not self._review_placeholder:
            self.page_stack.removeWidget(old_page)
            old_page.deleteLater()

        page = PreparationDialog(
            self.context.dataset_preparation,
            self.context.source_files,
            self.current_source_file,
            self.page_stack,
            embedded=True,
            ai_interpreter=self.context.ai_data_interpreter,
        )
        page.preparation_completed.connect(self._on_preparation_completed)
        page.draft_changed.connect(self._schedule_draft_save)
        page.draft_changed.connect(self._refresh_continue_state)
        if old_page is self._review_placeholder:
            self.page_stack.removeWidget(old_page)
        self.pages["review"] = page
        self.page_stack.addWidget(page)
        self._preparation_page = page
        if restore and isinstance(self._saved_state.get("preparation"), dict):
            page.restore_draft_state(self._saved_state["preparation"])
        return page

    def _refresh_continue_state(self, *_):
        if self._auxiliary_page is None:
            self.continue_button.setEnabled(self._can_continue())

    def _discard_preparation_page(self):
        if self._preparation_page is not None:
            self.page_stack.removeWidget(self._preparation_page)
            self._preparation_page.deleteLater()
            self._preparation_page = None
        if self.pages["review"] is not self._review_placeholder:
            self.pages["review"] = self._review_placeholder
            self.page_stack.addWidget(self._review_placeholder)

    def navigate(self, page_key: str):
        if page_key in {"history", "settings"}:
            self._show_auxiliary_page(page_key)
            return
        step_key = page_key if page_key in _STEP_PAGE else _LEGACY_PAGE_STEPS.get(page_key)
        if step_key is None:
            raise KeyError(f"Página desconocida: {page_key}")
        if step_key == "review":
            self._ensure_preparation_page()
        self._auxiliary_page = None
        self.current_step = step_key
        self._update_workflow_view()

    def _show_auxiliary_page(self, page_key):
        if page_key not in {"history", "settings"}:
            raise KeyError(f"Página auxiliar desconocida: {page_key}")
        self._draft_timer.stop()
        self._save_workflow_draft()
        self._auxiliary_page = page_key
        self.current_page = page_key
        self.page_stack.setCurrentWidget(self.pages[page_key])
        self.page_title.setText(
            "Historial" if page_key == "history" else "Configuración"
        )
        self.progress_label.hide()
        self.step_indicator.hide()
        self.step_instruction.hide()
        self.back_button.setText("Volver al trabajo")
        self.back_button.setVisible(True)
        self.back_button.setEnabled(True)
        self.continue_button.hide()

    def _update_workflow_view(self):
        if self._auxiliary_page is not None:
            return
        step = WORKFLOW_STEPS[_STEP_INDEX[self.current_step]]
        page_key = _STEP_PAGE[self.current_step]
        self.current_page = page_key
        if page_key == "review":
            preparation_page = self._ensure_preparation_page()
            if (
                preparation_page is not None
                and preparation_page.preparation_result is None
            ):
                preparation_page.inspect_source()
        if page_key == "analysis":
            self.pages["analysis"].set_stage_mode(
                "plan" if self.current_step == "plan" else
                "results" if self.current_step == "results" else
                "configuration"
            )

        self.page_stack.setCurrentWidget(self.pages[page_key])
        self.page_title.setText(step.label)
        self.progress_label.setText(
            f"Paso {_STEP_INDEX[self.current_step] + 1} de "
            f"{len(WORKFLOW_STEPS)} · {step.label}"
        )
        self.step_indicator.setValue(_STEP_INDEX[self.current_step] + 1)
        self.progress_label.show()
        self.step_indicator.show()
        self.step_instruction.setText(step.instruction)
        self.step_instruction.show()
        if (
            self.current_step in {"files", "review"}
            and self.workflow_status.text().startswith("Archivo seleccionado:")
        ):
            self.workflow_status.clear()
        self.back_button.setText("Atrás")
        self.back_button.setVisible(self.current_step != "start")
        self.continue_button.setText("Continuar")
        self.continue_button.setVisible(True)
        self.continue_button.setEnabled(self._can_continue())
        if self.current_project is None:
            self.project_summary.setText("Trabajo nuevo")
        else:
            self.project_summary.setText(self.current_project.name)
        self.project_summary.setToolTip(self.project_summary.text())
        if self._resume_message:
            self.workflow_status.setText(self._resume_message)

    def _can_continue(self):
        if self.current_step == "start":
            return (
                self.current_project is not None
                and self.current_source_file is not None
            )
        if self.current_step == "files":
            return bool(
                self._preparation_page is not None
                and self._preparation_page.can_continue
            )
        if self.current_step == "review":
            return bool(
                self._preparation_page is not None
                and self._preparation_page.preparation_result is not None
                and self._preparation_page.preparation_result.ready_for_semantic_analysis
            )
        if self.current_step == "analysis":
            return bool(
                self.pages["analysis"].preparation is not None
                and str(self.pages["analysis"].plan_request_input.toPlainText()).strip()
            )
        if self.current_step == "plan":
            return bool(
                self.pages["analysis"].ai_plan is not None
                and self.pages["analysis"].ai_plan.is_executable
                or self.pages["analysis"].manual_plan_ready()
            )
        if self.current_step == "results":
            return bool(
                self.current_workflow_result is not None
                and self.current_workflow_result.reportable
            )
        if self.current_step == "report":
            return bool(
                self.pages["reports"].artifact is not None
                or (
                    self.current_workflow_result is not None
                    and self.current_workflow_result.reportable
                )
            )
        return True

    def _continue(self):
        if self._auxiliary_page is not None:
            return
        if not self._can_continue():
            self.workflow_status.setText(
                "Completa la tarea de esta etapa para poder continuar."
            )
            return

        if self.current_step == "start":
            page = self._ensure_preparation_page()
            if page is None:
                return
            if page.preparation_result is None and page.inspect_source() is None:
                return
            self.current_step = "files"
            self._update_workflow_view()
            self._schedule_draft_save()
            return
        if self.current_step == "files":
            page = self._ensure_preparation_page()
            result = (
                page.confirm_interpretation()
                if page is not None
                else None
            )
            if result is not None and result.ready_for_semantic_analysis:
                self.current_step = "review"
                self._update_workflow_view()
                self._schedule_draft_save()
            return
        if self.current_step == "review":
            page = self._ensure_preparation_page()
            if (
                page is not None
                and page.preparation_result is not None
                and page.preparation_result.ready_for_semantic_analysis
            ):
                self.current_step = "analysis"
                self._update_workflow_view()
                self._schedule_draft_save()
            return
        if self.current_step == "analysis":
            page = self.pages["analysis"]
            page.propose_ai_plan()
            return
        if self.current_step == "plan":
            page = self.pages["analysis"]
            if page.ai_plan is not None:
                page.approve_ai_plan()
            else:
                page.run_analysis()
            if self.current_workflow_result is not None:
                self.current_step = "results"
                self._update_workflow_view()
                self._schedule_draft_save()
            return
        if self.current_step == "results":
            if self.current_workflow_result is not None and self.current_workflow_result.reportable:
                self.current_step = "report"
                self._update_workflow_view()
                self._schedule_draft_save()
            return
        if self.current_step == "report":
            report_page = self.pages["reports"]
            if report_page.artifact is not None:
                self._show_finish_summary(report_page.artifact)
                return
            if report_page.business_result is None:
                report_page.build_business_intelligence()
                return
            if report_page.preview is None:
                report_page.generate_preview()
                return
            if not report_page.preview_opened:
                report_page.open_preview()
                return
            if not report_page.approval_check.isChecked():
                report_page.status_label.setText(
                    "Abre la vista previa y marca la aprobación explícita antes de finalizar."
                )
                return
            report_page.finalize_report()
            return

    def _go_back(self):
        if self._auxiliary_page is not None:
            self._auxiliary_page = None
            self._update_workflow_view()
            return
        previous_index = max(0, _STEP_INDEX[self.current_step] - 1)
        self.current_step = WORKFLOW_STEPS[previous_index].key
        self._update_workflow_view()
        self._schedule_draft_save()

    def _start_new_work(self):
        self._draft_timer.stop()
        try:
            self.context.workflow_drafts.clear()
        except (OSError, sqlite3.Error):
            self.workflow_status.setText(
                "No se pudo limpiar el progreso anterior. El historial y los archivos se conservaron."
            )
            return
        self._saved_state = {}
        self._resume_message = ""
        self.current_project = None
        self.current_source_file = None
        self.current_analysis_run_id = None
        self.current_workflow_result = None
        self.pages["projects"].refresh()
        self.pages["projects"].select_project(None)
        self.pages["data"].set_project(None)
        self._discard_preparation_page()
        self.pages["analysis"].set_preparation(None)
        self.pages["reports"].set_workflow_result(None)
        self.finish_report_summary.clear()
        self._auxiliary_page = None
        self.current_step = "start"
        self.workflow_status.clear()
        self._update_workflow_view()

    def _schedule_draft_save(self, *_):
        self._draft_timer.start()

    def _save_workflow_draft(self):
        if self._auxiliary_page is not None:
            return
        state = {
            "preparation": (
                self._preparation_page.draft_state()
                if self._preparation_page is not None
                else self._saved_state.get("preparation", {})
            ),
            "analysis": self.pages["analysis"].draft_state(),
            "report": self.pages["reports"].draft_state(),
        }
        draft = {
            "schema_version": 1,
            "step": self.current_step,
            "project_id": self.current_project.id if self.current_project else None,
            "source_file_id": (
                self.current_source_file.id if self.current_source_file else None
            ),
            "state": state,
        }
        try:
            self.context.workflow_drafts.save(draft)
        except (OSError, sqlite3.Error, ValueError):
            self.workflow_status.setText(
                "No se pudo guardar el progreso. Los archivos y resultados ya guardados siguen disponibles."
            )

    def _show_finish_summary(self, artifact):
        if artifact is None:
            return
        self.finish_report_summary.setText(
            f"{artifact.title} · {artifact.format.value} · Informe final guardado."
        )
        self.finish_detail.setText(
            "El análisis auditado y su informe quedaron guardados en el historial del proyecto."
        )

    def _on_project_selected(self, project):
        previous_id = self.current_project.id if self.current_project else None
        next_id = project.id if project else None
        self.current_project = project
        self.pages["projects"].select_project(next_id)
        self.pages["history"].set_project(project)
        if previous_id != next_id:
            self.current_source_file = None
            self.current_analysis_run_id = None
            self.current_workflow_result = None
            self._saved_state = {}
            self._discard_preparation_page()
            self.pages["data"].set_project(project)
            self.pages["analysis"].set_preparation(None)
            self.pages["reports"].set_workflow_result(None)
        summary = project.name if project else "Trabajo nuevo"
        self.project_summary.setText(summary)
        self.project_summary.setToolTip(summary)
        self._resume_message = ""
        if previous_id != next_id and project is not None:
            self.workflow_status.setText(f"Trabajo seleccionado: {project.name}")
        self._update_workflow_view()
        self._schedule_draft_save()

    def _on_source_file_selected(self, source_file):
        previous_id = (
            self.current_source_file.id if self.current_source_file else None
        )
        self.current_source_file = source_file
        if previous_id != source_file.id:
            self.current_analysis_run_id = None
            self.current_workflow_result = None
            self._saved_state = {}
            self._discard_preparation_page()
            self.pages["analysis"].set_preparation(None)
            self.pages["reports"].set_workflow_result(None)
        self._update_workflow_view()
        self._schedule_draft_save()

    def context_source_label(self, source_name):
        self.workflow_status.setText(f"Archivo seleccionado: {source_name}")

    def _on_preparation_completed(self, preparation):
        current = self.pages["analysis"].preparation
        if current is None or not self._same_preparation(current, preparation):
            previous_analysis_state = (
                self.pages["analysis"].draft_state()
                if current is not None
                else None
            )
            self.pages["analysis"].set_preparation(preparation)
            if previous_analysis_state is not None:
                self.pages["analysis"].restore_draft_state(previous_analysis_state)
            self.pages["reports"].set_workflow_result(None)
            self.current_analysis_run_id = None
            self.current_workflow_result = None
            self.workflow_status.setText(
                "La información está preparada. Revisa de nuevo el análisis porque cambiaron los datos confirmados."
                if previous_analysis_state is not None
                else "Preparación completa: mappings confirmados. Ya puedes definir el análisis."
            )
        else:
            self.workflow_status.setText(
                "La información confirmada no cambió; puedes continuar."
            )
        self._update_workflow_view()
        self._schedule_draft_save()

    @staticmethod
    def _same_preparation(left, right):
        return (
            left.source_sha256 == right.source_sha256
            and left.selected_sheet_name == right.selected_sheet_name
            and left.header_row_number == right.header_row_number
            and left.column_mappings == right.column_mappings
        )

    def _on_analysis_completed(self, workflow_result):
        self.current_workflow_result = workflow_result
        preparation = getattr(self.pages.get("analysis"), "preparation", None)
        self.pages["reports"].set_workflow_result(workflow_result, preparation)
        if workflow_result is None:
            self.current_analysis_run_id = None
            self.workflow_status.setText("El análisis está pendiente.")
            self.context_audit.setText("Auditoría: no ejecutada")
        elif workflow_result.reportable:
            self.context_audit.setText("Auditoría: verificada")
            self.workflow_status.setText(
                "Resultado auditado y listo para revisar."
            )
        else:
            self.context_audit.setText("Auditoría: fallida o no verificada")
            self.workflow_status.setText(
                "El resultado no superó la verificación. Revisa las advertencias antes de continuar."
            )
        self._update_workflow_view()
        self._schedule_draft_save()

    def _on_plan_ready(self, plan):
        if self.current_step == "analysis":
            self.current_step = "plan"
            self._update_workflow_view()
            self._schedule_draft_save()

    def _on_analysis_attempted(self, workflow_result, request):
        if self.current_project is None or self.current_source_file is None:
            self.workflow_status.setText(
                "No se pudo guardar la ejecución: falta trabajo o archivo fuente."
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
            self.workflow_status.setText(
                "No se pudo guardar el historial: "
                + safe_error_message(
                    exc,
                    "Ocurrió un problema de almacenamiento local. Verifica los permisos e inténtalo nuevamente.",
                )
            )
            return
        self.current_analysis_run_id = run.id
        self.pages["history"].refresh()
        self.workflow_status.setText(
            "Ejecución guardada en Historial."
            if run.reportable
            else "Ejecución guardada; el resultado no quedó verificado."
        )
        self._schedule_draft_save()

    def _on_report_finalized(self, artifact):
        if self.current_analysis_run_id is None:
            self.workflow_status.setText(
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
            self.workflow_status.setText(
                "El informe se generó, pero no se pudo registrar en el historial: "
                + safe_error_message(
                    exc,
                    "Ocurrió un problema de almacenamiento local. Verifica los permisos e inténtalo nuevamente.",
                )
            )
            return
        self.pages["history"].refresh()
        self._show_finish_summary(artifact)
        self.workflow_status.setText("Informe final guardado en Historial.")
        self._update_workflow_view()
        self._schedule_draft_save()

    def _on_backup_restored(self, result):
        projects = self.context.projects.list_projects()
        self._on_project_selected(projects[0] if projects else None)
        self.workflow_status.setText(
            "Respaldo restaurado. "
            f"Copia de seguridad previa: {result.safety_backup.path.name}."
        )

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
        self._draft_timer.stop()
        self._save_workflow_draft()
        super().closeEvent(event)
