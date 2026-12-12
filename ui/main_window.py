"""Ventana única con un recorrido guiado para completar un análisis."""

import sqlite3
import unicodedata
from dataclasses import dataclass

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices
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
from core.platform.conversations import (
    ConversationNotFoundError,
    ConversationValidationError,
)
from core.platform.workflow_drafts import WorkflowDraftError
from ui.error_messages import safe_error_message
from ui.pages.analysis_page import AnalysisPage
from ui.pages.backups_page import BackupsPage
from ui.pages.conversation_page import ConversationPage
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
        self.current_page = "chat"
        self._chat_mode = True
        self._auxiliary_page = None
        self._preparation_page = None
        self._active_conversation_id = None
        self._conversation_request_text = ""
        self._conversation_operation = None
        self._conversation_generation = 0
        self._chat_preparation_waiting = False
        self._last_report_history_saved = False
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
        self.workflow_footer = self._build_workflow_footer()
        root_layout.addWidget(self.workflow_footer)
        self.context_status = self.workflow_status
        self.context_audit = self.pages["analysis"].audit_label

        self._draft_timer = QTimer(self)
        self._draft_timer.setSingleShot(True)
        self._draft_timer.setInterval(350)
        self._draft_timer.timeout.connect(self._save_workflow_draft)

        self._connect_pages()
        self.pages["chat"].set_provider_status(
            context.config.ai_provider_id,
            context.config.ai_model,
            configured=(
                context.config.ai_provider_id == "ollama"
                and context.config.local_ai_enabled
                and bool(context.config.ai_model)
            ),
        )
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
        self.page_title = QLabel("Conversación")
        self.page_title.setObjectName("pageTitle")
        layout.addWidget(self.page_title)
        layout.addStretch(1)

        self.project_summary = QLabel("Trabajo nuevo")
        self.project_summary.setObjectName("muted")
        self.project_summary.setWordWrap(True)
        self.project_summary.setMaximumWidth(360)
        self.project_summary.hide()
        layout.addWidget(self.project_summary)

        self.more_menu = QMenu(self)
        self.conversations_menu = self.more_menu.addMenu("Conversaciones recientes")
        self.conversations_menu.aboutToShow.connect(
            self._refresh_conversations_menu
        )
        self.history_action = self.more_menu.addAction("Historial de análisis")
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
        self.new_conversation_button = QPushButton("Análisis nuevo")
        self.new_conversation_button.clicked.connect(self._start_new_conversation)
        layout.addWidget(self.new_conversation_button)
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
            "chat": ConversationPage(),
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
        self.pages["chat"].message_submitted.connect(
            self._on_conversation_message_submitted
        )
        self.pages["chat"].action_requested.connect(
            self._on_conversation_action
        )
        self.pages["projects"].project_selected.connect(self._on_project_selected)
        self.pages["data"].project_created.connect(self._on_project_selected)
        self.pages["data"].source_file_selected.connect(self._on_source_file_selected)
        self.pages["data"].preparation_completed.connect(
            self._on_preparation_completed
        )
        self.pages["analysis"].analysis_completed.connect(self._on_analysis_completed)
        self.pages["analysis"].analysis_attempted.connect(self._on_analysis_attempted)
        self.pages["analysis"].analysis_failed.connect(
            self._on_conversation_analysis_failed
        )
        self.pages["analysis"].plan_ready.connect(self._on_plan_ready)
        self.pages["analysis"].plan_failed.connect(
            self._on_conversation_plan_failed
        )
        self.pages["analysis"].draft_changed.connect(self._schedule_draft_save)
        self.pages["reports"].report_finalized.connect(self._on_report_finalized)
        self.pages["reports"].draft_changed.connect(self._schedule_draft_save)
        self.pages["settings"].restoration_completed.connect(self._on_backup_restored)
        self.pages["settings"].configuration_saved.connect(
            self._on_configuration_saved
        )

    def _ensure_conversation(self):
        if self._active_conversation_id is not None:
            return self.context.conversations.get_conversation(
                self._active_conversation_id
            )
        conversation = self.context.conversations.create_conversation(
            project_id=(
                self.current_project.id if self.current_project is not None else None
            )
        )
        self._active_conversation_id = conversation.id
        return conversation

    def _refresh_conversations_menu(self):
        self.conversations_menu.clear()
        try:
            conversations = self.context.conversations.list_conversations(limit=30)
        except (ConversationValidationError, OSError, sqlite3.Error):
            unavailable = self.conversations_menu.addAction(
                "No se pudo consultar el historial"
            )
            unavailable.setEnabled(False)
            return
        if not conversations:
            empty = self.conversations_menu.addAction("Todavía no hay conversaciones")
            empty.setEnabled(False)
            return
        for conversation in conversations:
            action = self.conversations_menu.addAction(conversation.title)
            action.setToolTip(
                f"Actualizada: {conversation.updated_at.replace('T', ' ')}"
            )
            action.triggered.connect(
                lambda checked=False, item_id=conversation.id:
                    self._load_conversation(item_id)
            )

    def _load_conversation(self, conversation_id):
        if self.pages["chat"].send_button.isEnabled() is False:
            self.pages["chat"].set_status(
                "Espera a que termine el análisis antes de cambiar de conversación."
            )
            return False
        try:
            conversation = self.context.conversations.get_conversation(
                conversation_id
            )
            messages = self.context.conversations.list_messages(conversation_id)
        except (
            ConversationNotFoundError,
            ConversationValidationError,
            OSError,
            sqlite3.Error,
        ) as exc:
            self.pages["chat"].set_status(
                "No se pudo abrir la conversación: "
                + safe_error_message(exc, "El historial local no está disponible.")
            )
            return False

        if not self._start_new_work():
            return False
        self.pages["chat"].clear_conversation()
        self._active_conversation_id = conversation.id
        self._conversation_request_text = ""
        for index, message in enumerate(messages):
            if message.status == "processing":
                try:
                    message = self.context.conversations.update_message(
                        message.id,
                        "La aplicación se cerró antes de completar esta operación. "
                        "Puedes continuar enviando una nueva solicitud.",
                        status="failed",
                    )
                except (ConversationValidationError, OSError, sqlite3.Error):
                    pass
            attachment_name = ""
            if message.source_file_id is not None:
                try:
                    attachment_name = self.context.source_files.get_source_file(
                        message.source_file_id
                    ).original_name
                except (LookupError, OSError, ValueError):
                    attachment_name = "Archivo fuente no disponible"
            self.pages["chat"].add_message(
                message,
                attachment_name=attachment_name,
            )
            if message.role == "user":
                self._conversation_request_text = (
                    f"{self._conversation_request_text}\n\n{message.content}"
                    if self._conversation_request_text
                    else message.content
                )
            if message.report_artifact_id is not None:
                self.pages["chat"].add_action(
                    message.id,
                    "Abrir informe guardado",
                    f"open_saved_report:{message.report_artifact_id}",
                )

        if conversation.project_id is not None:
            try:
                project = self.context.projects.get_project(conversation.project_id)
                self._on_project_selected(project)
                source_message = next(
                    (
                        message
                        for message in reversed(messages)
                        if message.source_file_id is not None
                    ),
                    None,
                )
                if source_message is not None:
                    source_file = self.context.source_files.get_source_file(
                        source_message.source_file_id
                    )
                    self.pages["data"].select_source_file(source_file.id)
                    self._on_source_file_selected(source_file)
            except (LookupError, OSError, ValueError, sqlite3.Error) as exc:
                self.pages["chat"].set_status(
                    "La conversación se recuperó, pero no se pudo cargar su fuente: "
                    + safe_error_message(
                        exc,
                        "Selecciona un archivo fuente disponible para continuar.",
                    )
                )
        self._chat_mode = True
        self._auxiliary_page = None
        self._update_workflow_view()
        return True

    def _start_new_conversation(self):
        if (
            self.pages["analysis"].planning_in_progress
            or self.pages["analysis"].analysis_in_progress
        ):
            self.pages["chat"].set_status(
                "Espera a que termine el análisis antes de iniciar otro."
            )
            return
        self._chat_mode = True
        if not self._start_new_work():
            return
        self.pages["chat"].clear_conversation()
        self._active_conversation_id = None
        self._conversation_request_text = ""
        self._conversation_operation = None
        self._chat_preparation_waiting = False
        self._chat_mode = True
        self._auxiliary_page = None
        self._update_workflow_view()
        self.pages["chat"].set_status(
            "Conversación nueva · adjunta un Excel o CSV y describe tu objetivo."
        )

    def _on_conversation_message_submitted(self, content, attachment_path):
        if (
            self.pages["analysis"].planning_in_progress
            or self.pages["analysis"].analysis_in_progress
            or self.pages["chat"].send_button.isEnabled() is False
        ):
            self.pages["chat"].set_status("Ya hay una solicitud en curso.")
            return
        self._chat_mode = True
        self._auxiliary_page = None
        self._update_workflow_view()
        try:
            conversation = self._ensure_conversation()
        except (ConversationValidationError, OSError, sqlite3.Error) as exc:
            self.pages["chat"].set_status(
                "No se pudo iniciar la conversación: "
                + safe_error_message(exc, "El almacenamiento local no está disponible.")
            )
            return

        source_file = None
        attachment_name = ""
        if attachment_path is not None:
            try:
                self.pages["data"].set_project(self.current_project)
                source_file = self.pages["data"].import_source_file(attachment_path)
                attachment_name = source_file.original_name
                conversation = self.context.conversations.attach_project(
                    conversation.id,
                    source_file.project_id,
                )
            except (ConversationValidationError, OSError, ValueError, sqlite3.Error) as exc:
                self._record_upload_failure(
                    conversation.id,
                    content,
                    attachment_path.name,
                    exc,
                )
                return
        elif (
            conversation.project_id is not None
            and self.current_source_file is not None
            and self.current_source_file.project_id == conversation.project_id
        ):
            source_file = self.current_source_file
            attachment_name = source_file.original_name

        user_content = content.strip()
        if not user_content and source_file is not None:
            user_content = f"Analiza el archivo {source_file.original_name}."
        try:
            user_message = self.context.conversations.add_message(
                conversation.id,
                "user",
                user_content,
                source_file_id=source_file.id if source_file is not None else None,
            )
        except (ConversationValidationError, OSError, sqlite3.Error) as exc:
            self.pages["chat"].set_status(
                "No se pudo guardar tu mensaje: "
                + safe_error_message(exc, "El almacenamiento local no está disponible.")
            )
            return
        self.pages["chat"].add_message(
            user_message,
            attachment_name=attachment_name,
        )
        self._conversation_request_text = self._build_conversation_request(
            conversation.id
        )
        if source_file is None:
            self._add_chat_assistant_message(
                conversation.id,
                "Para analizar información, adjunta un archivo Excel o CSV. "
                "También puedes preguntar sobre el trabajo asociado a esta conversación.",
            )
            self.pages["chat"].set_status("Esperando un archivo de datos.")
            return

        if len(self._conversation_request_text) > 4000:
            self._add_chat_assistant_message(
                conversation.id,
                "La solicitud y su contexto superan el límite actual de planificación "
                "(4.000 caracteres). Inicia una conversación nueva con una petición más breve.",
                status="failed",
            )
            return

        self._conversation_generation += 1
        operation = {
            "generation": self._conversation_generation,
            "conversation_id": conversation.id,
            "source_file_id": source_file.id,
            "request_text": self._conversation_request_text,
            "latest_request": user_content,
            "wants_report": self._request_wants_report(user_content),
            "history_persisted": False,
            "stage": "preparing",
        }
        try:
            assistant = self.context.conversations.add_message(
                conversation.id,
                "assistant",
                "Estoy analizando la información. Primero revisaré la estructura, "
                "interpretaré los datos y comprobaré la consistencia antes de calcular.",
                status="processing",
                source_file_id=source_file.id,
            )
        except (ConversationValidationError, OSError, sqlite3.Error) as exc:
            self.pages["chat"].set_status(
                "No se pudo guardar el estado del análisis: "
                + safe_error_message(exc, "El almacenamiento local no está disponible.")
            )
            return
        operation["assistant_message_id"] = assistant.id
        self._conversation_operation = operation
        self.pages["chat"].add_message(assistant)
        self._set_chat_busy(True)

        current_preparation = self.pages["analysis"].preparation
        if (
            current_preparation is not None
            and current_preparation.source_sha256 == source_file.sha256
            and current_preparation.ready_for_semantic_analysis
        ):
            self._on_preparation_completed(current_preparation)
            return
        self._chat_preparation_waiting = True
        self.pages["chat"].set_status("Inspeccionando e interpretando el archivo…")
        page = self._ensure_preparation_page()
        result = page.inspect_source() if page is not None else None
        if result is None:
            self._fail_conversation_operation(
                "No se pudo inspeccionar el archivo. Revisa que siga disponible y vuelve a adjuntarlo."
            )
            return
        self._maybe_continue_conversation_preparation(
            operation["generation"]
        )

    def _record_upload_failure(self, conversation_id, content, file_name, error):
        message = content.strip() or f"Analiza el archivo {file_name}."
        try:
            user = self.context.conversations.add_message(
                conversation_id,
                "user",
                message,
            )
            self.pages["chat"].add_message(user, attachment_name=file_name)
            response = self.context.conversations.add_message(
                conversation_id,
                "assistant",
                "No se pudo adjuntar el archivo: "
                + safe_error_message(error, "Verifica el formato y los permisos del archivo."),
                status="failed",
            )
            self.pages["chat"].add_message(response)
        except (ConversationValidationError, OSError, sqlite3.Error):
            self.pages["chat"].set_status(
                "No se pudo adjuntar ni registrar el mensaje en el historial local."
            )

    def _build_conversation_request(self, conversation_id):
        messages = self.context.conversations.list_messages(conversation_id)
        user_requests = [
            message.content for message in messages if message.role == "user"
        ][-4:]
        return "\n\n".join(
            f"Solicitud del usuario: {request}" for request in user_requests
        )

    @staticmethod
    def _request_wants_report(text):
        normalized = unicodedata.normalize("NFKD", text.casefold())
        normalized = "".join(
            character
            for character in normalized
            if not unicodedata.combining(character)
        )
        return any(word in normalized for word in ("informe", "reporte", "report"))

    def _add_chat_assistant_message(
        self,
        conversation_id,
        content,
        *,
        status="complete",
        source_file_id=None,
        analysis_run_id=None,
        report_artifact_id=None,
    ):
        try:
            message = self.context.conversations.add_message(
                conversation_id,
                "assistant",
                content,
                status=status,
                source_file_id=source_file_id,
                analysis_run_id=analysis_run_id,
                report_artifact_id=report_artifact_id,
            )
        except (ConversationValidationError, OSError, sqlite3.Error) as exc:
            self.pages["chat"].set_status(
                "No se pudo guardar la respuesta: "
                + safe_error_message(exc, "El almacenamiento local no está disponible.")
            )
            return None
        self.pages["chat"].add_message(message)
        return message

    def _update_chat_assistant_message(
        self,
        content,
        *,
        status="complete",
        analysis_run_id=None,
        report_artifact_id=None,
    ):
        operation = self._conversation_operation
        if operation is None:
            return None
        message_id = operation.get("assistant_message_id")
        try:
            message = self.context.conversations.update_message(
                message_id,
                content,
                status=status,
                analysis_run_id=analysis_run_id,
                report_artifact_id=report_artifact_id,
            )
        except (ConversationNotFoundError, ConversationValidationError, OSError, sqlite3.Error) as exc:
            self.pages["chat"].set_status(
                "No se pudo guardar el estado de la respuesta: "
                + safe_error_message(exc, "El historial local no está disponible.")
            )
            return None
        return self.pages["chat"].update_message(message)

    def _set_chat_busy(self, busy):
        self.pages["chat"].set_busy(busy)
        self.new_conversation_button.setEnabled(not busy)

    def _maybe_continue_conversation_preparation(self, generation):
        operation = self._conversation_operation
        if (
            operation is None
            or operation["generation"] != generation
            or not self._chat_preparation_waiting
        ):
            return
        page = self._ensure_preparation_page()
        if page is None:
            self._fail_conversation_operation(
                "No se pudo iniciar la preparación del archivo."
            )
            return
        if page.interpretation_pending:
            self.pages["chat"].set_status(
                "Interpretando una muestra del archivo con IA local…"
            )
            return
        if page.preparation_result is None or page.preparation_result.dataset is None:
            self._fail_conversation_operation(
                "No se encontró una tabla utilizable en el archivo."
            )
            return
        if not page.can_continue:
            pending = page.pending_confirmations()
            details = "\n".join(f"• {item}" for item in pending)
            content = (
                "Necesito confirmar algunos datos antes de analizar."
                + (f"\n{details}" if details else "")
                + "\nAbre la revisión para resolver únicamente estas dudas."
            )
            self._chat_preparation_waiting = False
            self._conversation_operation["stage"] = "review"
            card = self._update_chat_assistant_message(content)
            if card is not None:
                self.pages["chat"].clear_actions(
                    self._conversation_operation["assistant_message_id"]
                )
                self.pages["chat"].add_action(
                    self._conversation_operation["assistant_message_id"],
                    "Resolver dudas del archivo",
                    "review_preparation",
                )
            self._set_chat_busy(False)
            self.pages["chat"].set_status("Se necesita una confirmación antes de continuar.")
            return
        self._chat_preparation_waiting = False
        self._conversation_operation["stage"] = "confirming"
        result = page.confirm_interpretation()
        if result is None or not result.ready_for_semantic_analysis:
            self._fail_conversation_operation(
                "No se pudo validar la preparación. Revisa las decisiones y vuelve a intentarlo."
            )

    def _start_conversation_plan(self, generation):
        operation = self._conversation_operation
        if operation is None or operation["generation"] != generation:
            return
        page = self.pages["analysis"]
        page.plan_request_input.setPlainText(operation["request_text"])
        operation["stage"] = "planning"
        self.pages["chat"].set_status("Preparando un plan de análisis con IA local…")
        task = page.propose_ai_plan()
        if task is None and not page.planning_in_progress:
            reason = page.plan_status_label.text()
            self._fail_conversation_operation(
                reason or "No se pudo preparar un plan. Revisa la configuración de IA local.",
                offer_settings=True,
            )

    def _fail_conversation_operation(self, content, *, offer_settings=False):
        operation = self._conversation_operation
        if operation is None:
            return
        operation["stage"] = "failed"
        card = self._update_chat_assistant_message(content, status="failed")
        message_id = operation["assistant_message_id"]
        if card is not None:
            self.pages["chat"].clear_actions(message_id)
            if offer_settings:
                self.pages["chat"].add_action(
                    message_id,
                    "Abrir configuración",
                    "open_settings",
                )
        self._chat_preparation_waiting = False
        self._set_chat_busy(False)

    def _schedule_conversation_preparation_check(self, *_):
        operation = self._conversation_operation
        if operation is None or not self._chat_preparation_waiting:
            return
        generation = operation["generation"]
        QTimer.singleShot(
            0,
            lambda: self._maybe_continue_conversation_preparation(generation),
        )

    def _on_conversation_action(self, message_id, action_id):
        operation = self._conversation_operation
        if action_id.startswith("open_saved_report:"):
            artifact_id = action_id.split(":", 1)[1]
            try:
                report_path = self.context.work_history.verify_report_path(artifact_id)
            except (HistoryIntegrityError, HistoryNotFoundError, OSError, ValueError) as exc:
                self.pages["chat"].set_status(
                    "No se pudo verificar el informe guardado: "
                    + safe_error_message(exc, "El informe ya no está disponible.")
                )
                return
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(report_path))):
                self.pages["chat"].set_status(
                    "El sistema no pudo abrir el informe. Está disponible en el historial."
                )
            return
        if action_id == "open_settings":
            self._show_auxiliary_page("settings")
            return
        if action_id == "review_preparation":
            if operation is None or message_id != operation["assistant_message_id"]:
                return
            self._chat_mode = False
            self._auxiliary_page = None
            self.current_step = "files"
            self._update_workflow_view()
            return
        if operation is None or message_id != operation["assistant_message_id"]:
            return
        if action_id == "approve_plan":
            page = self.pages["analysis"]
            operation["stage"] = "analysis"
            self.pages["chat"].clear_actions(message_id)
            self._update_chat_assistant_message(
                "✓ Archivo comprendido\n"
                "✓ Plan aprobado por ti\n"
                "Calculando indicadores y ejecutando la auditoría independiente…",
                status="processing",
            )
            self.pages["chat"].set_status(
                "El motor determinista está calculando y el auditor verificando resultados…"
            )
            self._set_chat_busy(True)
            task = page.approve_ai_plan_async()
            if task is None and not page.analysis_in_progress:
                self._fail_conversation_operation(
                    page.plan_status_label.text()
                    or "No se pudo ejecutar el plan aprobado."
                )
            return
        if action_id == "generate_report":
            self._prepare_conversation_report(operation)
            return
        if action_id == "open_preview":
            report_page = self.pages["reports"]
            if not report_page.open_preview():
                return
            self.pages["chat"].clear_actions(message_id)
            self._update_chat_assistant_message(
                "La vista previa se abrió. Revísala y luego aprueba explícitamente "
                "su finalización."
            )
            self.pages["chat"].add_action(
                message_id,
                "Aprobar y finalizar informe",
                "approve_report",
            )
            return
        if action_id == "approve_report":
            report_page = self.pages["reports"]
            if not report_page.preview_opened:
                self.pages["chat"].set_status(
                    "Abre primero la vista previa para poder aprobar el informe."
                )
                return
            report_page.approval_check.setChecked(True)
            artifact = report_page.finalize_report()
            if artifact is None:
                self.pages["chat"].set_status(report_page.status_label.text())
                return
            if not self._last_report_history_saved:
                self.pages["chat"].clear_actions(message_id)
                card = self._update_chat_assistant_message(
                    "El informe se generó, pero no se pudo asociar al historial del análisis. "
                    "No lo marcaré como finalizado hasta que la trazabilidad quede guardada.",
                    status="failed",
                )
                if card is not None:
                    self.pages["chat"].add_action(
                        message_id,
                        "Abrir informe generado",
                        "open_final_report",
                    )
                operation["stage"] = "failed"
                return
            self.pages["chat"].clear_actions(message_id)
            card = self._update_chat_assistant_message(
                f"Informe final aprobado y guardado: {artifact.title} · "
                f"{artifact.format.value.upper()}.\n"
                "El archivo se generó desde resultados auditados.",
                analysis_run_id=self.current_analysis_run_id,
                report_artifact_id=artifact.artifact_id,
            )
            if card is not None:
                self.pages["chat"].add_action(
                    message_id,
                    "Abrir informe final",
                    "open_final_report",
                )
            operation["stage"] = "completed"
            return
        if action_id == "open_final_report":
            self.pages["reports"].open_artifact()

    def _prepare_conversation_report(self, operation):
        if not self.current_workflow_result or not self.current_workflow_result.reportable:
            self.pages["chat"].set_status(
                "Solo puedo generar el informe después de una auditoría verificada."
            )
            return
        if self.current_analysis_run_id is None or not operation.get("history_persisted"):
            self.pages["chat"].set_status(
                "No puedo finalizar un informe sin guardar primero la ejecución y su auditoría en el historial."
            )
            return
        reports = self.pages["reports"]
        if reports.business_result is None:
            if reports.build_business_intelligence() is None:
                self._fail_conversation_operation(
                    reports.status_label.text()
                    or "No se pudieron preparar hechos para el informe."
                )
                return
        latest_request = operation["latest_request"].casefold()
        if "pdf" in latest_request:
            reports.format_combo.setCurrentText("PDF")
        else:
            reports.format_combo.setCurrentText("Excel (.xlsx)")
        reports.title_input.setText("Informe de análisis empresarial")
        preview = reports.generate_preview()
        if preview is None:
            self._fail_conversation_operation(
                reports.status_label.text()
                or "No se pudo generar la vista previa del informe."
            )
            return
        operation["stage"] = "review_report"
        card = self._update_chat_assistant_message(
            "✓ Archivo comprendido\n"
            "✓ Indicadores calculados y auditoría verificada\n"
            "Vista previa del informe lista. Ábrela y revísala antes de aprobar "
            "la versión final."
        )
        if card is not None:
            message_id = operation["assistant_message_id"]
            self.pages["chat"].clear_actions(message_id)
            self.pages["chat"].add_action(
                message_id,
                "Abrir vista previa",
                "open_preview",
            )
        self.pages["chat"].set_status(
            "El borrador no es un entregable final hasta que lo apruebes."
        )
        self._set_chat_busy(False)

    def _present_conversation_results(self, workflow_result):
        operation = self._conversation_operation
        if operation is None or operation["stage"] != "analysis":
            return
        if not workflow_result.reportable:
            audit = workflow_result.audit_report
            audit_text = (
                "Auditoría fallida o no verificada."
                if audit is not None
                else "No se realizó una auditoría verificable."
            )
            findings = (
                [finding.message for finding in audit.findings]
                if audit is not None
                else list(workflow_result.warnings)
            )
            content = "No puedo reportar estas cifras como verificadas. " + audit_text
            if findings:
                content += "\n\n" + "\n".join(f"• {item}" for item in findings[:5])
            self._update_chat_assistant_message(content, status="failed")
            operation["stage"] = "failed"
            self._set_chat_busy(False)
            self.pages["chat"].set_status(
                "El resultado no superó la auditoría; no se generará un informe verificado."
            )
            return

        if not operation.get("history_persisted"):
            self._update_chat_assistant_message(
                "El análisis superó la auditoría, pero no pude guardar su ejecución "
                "en el historial. No generaré un informe hasta conservar esa trazabilidad.",
                status="failed",
            )
            operation["stage"] = "failed"
            self._set_chat_busy(False)
            self.pages["chat"].set_status(
                "No se pudo conservar el historial del análisis."
            )
            return

        reports = self.pages["reports"]
        business_result = reports.build_business_intelligence()
        if business_result is None or not business_result.reportable:
            self._fail_conversation_operation(
                reports.status_label.text()
                or "No se pudieron construir hechos de negocio auditados."
            )
            return
        analysis = workflow_result.analysis_result
        lines = [
            "✓ Archivo comprendido",
            "✓ Indicadores calculados y auditoría verificada",
            (
                f"Filas incluidas: {analysis.included_row_count:,} de "
                f"{analysis.total_row_count:,}; excluidas: {analysis.excluded_row_count:,}."
            ),
            "",
            "Hechos verificados:",
        ]
        dimension_labels = {}
        preparation = self.pages["analysis"].preparation
        if preparation is not None and preparation.dataset is not None:
            dimension_labels = {
                column.id: column.display_label
                for column in preparation.dataset.columns
            }
        facts = [
            item
            for item in business_result.facts
            if not item.is_grand_total
        ][:8]
        if not facts:
            facts = list(business_result.facts[:8])
        for fact in facts:
            dimensions = ", ".join(
                f"{dimension_labels.get(column_id, column_id)}: {value}"
                for column_id, value in fact.dimensions
            )
            suffix = f" ({dimensions})" if dimensions else ""
            value = "sin valor" if fact.value is None else str(fact.value)
            if fact.currency:
                value += f" {fact.currency}"
            lines.append(f"• {fact.title}{suffix}: {value}")
        if business_result.limitations:
            lines.append("\nAdvertencias y límites:")
            lines.extend(
                f"• {item.message or item.title}"
                for item in business_result.limitations[:4]
            )
        if any(
            word in operation["request_text"].casefold()
            for word in ("recomend", "decisi", "mejorar")
        ):
            lines.append(
                "\nNo hay reglas de recomendación validadas configuradas. "
                "Estos son hechos auditados, no recomendaciones automáticas."
            )
        card = self._update_chat_assistant_message(
            "\n".join(lines),
            analysis_run_id=self.current_analysis_run_id,
        )
        if card is not None:
            message_id = operation["assistant_message_id"]
            self.pages["chat"].clear_actions(message_id)
            if operation["wants_report"]:
                self._prepare_conversation_report(operation)
            else:
                self.pages["chat"].add_action(
                    message_id,
                    "Generar informe",
                    "generate_report",
                )
                operation["stage"] = "completed"
                self._set_chat_busy(False)
                self.pages["chat"].set_status(
                    "Resultados verificados. Puedes pedir un informe o continuar con otra pregunta."
                )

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
        page.draft_changed.connect(
            self._schedule_conversation_preparation_check
        )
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
        self._chat_mode = False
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
        self.workflow_footer.show()
        self.workflow_status.hide()
        self.back_button.setText("Volver al trabajo")
        self.back_button.setVisible(True)
        self.back_button.setEnabled(True)
        self.continue_button.hide()
        self.new_conversation_button.show()

    def _update_workflow_view(self):
        if self._auxiliary_page is not None:
            return
        if self._chat_mode:
            self.page_stack.setCurrentWidget(self.pages["chat"])
            self.page_title.setText("Conversación")
            self.progress_label.hide()
            self.step_indicator.hide()
            self.step_instruction.hide()
            self.workflow_footer.hide()
            self.new_conversation_button.show()
            self.project_summary.hide()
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
        self.workflow_footer.show()
        self.workflow_status.show()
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
        self.project_summary.hide()
        self.new_conversation_button.show()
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
            message = (
                "No se pudo limpiar el progreso anterior. El historial y los archivos se conservaron."
            )
            self.workflow_status.setText(message)
            self.pages["chat"].set_status(message)
            return False
        self._conversation_generation += 1
        self._conversation_operation = None
        self._chat_preparation_waiting = False
        self._set_chat_busy(False)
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
        return True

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
        operation = self._conversation_operation
        if (
            operation is not None
            and self.current_source_file is not None
            and operation["source_file_id"] == self.current_source_file.id
            and operation["stage"] in {"confirming", "review"}
        ):
            operation["stage"] = "planning"
            self._chat_mode = True
            self._auxiliary_page = None
            self._update_workflow_view()
            generation = operation["generation"]
            QTimer.singleShot(
                0,
                lambda: self._start_conversation_plan(generation),
            )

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
        if workflow_result is not None:
            self._present_conversation_results(workflow_result)
        self._update_workflow_view()
        self._schedule_draft_save()

    def _on_plan_ready(self, plan):
        operation = self._conversation_operation
        if operation is not None and operation["stage"] == "planning":
            page = self.pages["analysis"]
            summary = page.plan_preview.toPlainText().strip()
            if plan.is_executable:
                content = (
                    "Archivo comprendido. Esta es la propuesta de análisis:\n\n"
                    + summary
                    + "\n\nEl motor no ejecutará cálculos hasta que apruebes este plan."
                )
                operation["stage"] = "awaiting_plan_approval"
                card = self._update_chat_assistant_message(content)
                if card is not None:
                    message_id = operation["assistant_message_id"]
                    self.pages["chat"].clear_actions(message_id)
                    self.pages["chat"].add_action(
                        message_id,
                        "Aprobar plan y ejecutar",
                        "approve_plan",
                    )
                self._set_chat_busy(False)
                self.pages["chat"].set_status(
                    "Plan listo para revisar. Los cálculos aún no se han ejecutado."
                )
            else:
                reasons = [
                    *plan.clarification_questions,
                    *plan.blocking_capabilities,
                ]
                content = (
                    "No ejecuté el plan porque requiere aclaraciones o capacidades "
                    "todavía no disponibles."
                )
                if reasons:
                    content += "\n\n" + "\n".join(f"• {item}" for item in reasons)
                content += "\n\nResponde en el chat para ajustar la solicitud."
                operation["stage"] = "awaiting_user"
                self._update_chat_assistant_message(content)
                self._set_chat_busy(False)
                self.pages["chat"].set_status(
                    "No se ejecutó ninguna capacidad no implementada."
                )
        if self.current_step == "analysis":
            self.current_step = "plan"
            self._update_workflow_view()
            self._schedule_draft_save()

    def _on_conversation_analysis_failed(self):
        operation = self._conversation_operation
        if operation is None or operation["stage"] != "analysis":
            return
        self._fail_conversation_operation(
            "No se pudo completar el análisis. No hay resultados para presentar."
        )

    def _on_conversation_plan_failed(self, message):
        operation = self._conversation_operation
        if operation is None or operation["stage"] != "planning":
            return
        self._fail_conversation_operation(
            "No se pudo proponer un plan de análisis: "
            + safe_error_message(
                ValueError(message),
                "Verifica la configuración de IA local e inténtalo nuevamente.",
            ),
            offer_settings=True,
        )

    def _on_analysis_attempted(self, workflow_result, request):
        operation = self._conversation_operation
        if operation is not None and operation["stage"] == "analysis":
            operation["history_persisted"] = False
        if self.current_project is None or self.current_source_file is None:
            self.workflow_status.setText(
                "No se pudo guardar la ejecución: falta trabajo o archivo fuente."
            )
            if self._chat_mode:
                self.pages["chat"].set_status(
                    "No se pudo guardar la ejecución en el historial."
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
            if self._chat_mode:
                self.pages["chat"].set_status(
                    "No se pudo conservar el historial del análisis."
                )
            return
        self.current_analysis_run_id = run.id
        if operation is not None and operation["stage"] == "analysis":
            operation["history_persisted"] = True
        self.pages["history"].refresh()
        self.workflow_status.setText(
            "Ejecución guardada en Historial."
            if run.reportable
            else "Ejecución guardada; el resultado no quedó verificado."
        )
        if self._chat_mode:
            self.pages["chat"].set_status(
                "Ejecución guardada en el historial de esta conversación."
            )
        self._schedule_draft_save()

    def _on_report_finalized(self, artifact):
        self._last_report_history_saved = False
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
        self._last_report_history_saved = True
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

    def _on_configuration_saved(self, config):
        self.pages["chat"].set_provider_status(
            config.ai_provider_id,
            config.ai_model,
            configured=(
                config.ai_provider_id == "ollama"
                and config.local_ai_enabled
                and bool(config.ai_model)
            ),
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
        if self.pages["analysis"].analysis_in_progress:
            QMessageBox.information(
                self,
                "Análisis en curso",
                "Espera a que termine el cálculo y la auditoría antes de cerrar.",
            )
            event.ignore()
            return
        self._draft_timer.stop()
        self._save_workflow_draft()
        super().closeEvent(event)
