"""Bootstrap único de los servicios locales de Orquestador."""

from dataclasses import dataclass

from core.ai import (
    AIAnalysisPlanner,
    AIDataInterpreter,
    AIGateway,
    OllamaProvider,
)
from core.analytics.engine import AnalysisEngine
from core.analytics.workflow import AnalysisWorkflow
from core.business_intelligence.engine import BusinessIntelligenceEngine
from core.branding.service import BrandingService
from core.reporting.generator import ReportGenerator
from core.audit.engine import AuditEngine
from core.ingestion.preparation import DatasetPreparationService, PreparationResult
from core.ingestion.semantic_mapping import ColumnMapping, ColumnRelationship

from .backups import BackupService
from .conversations import ConversationService
from .database import SQLiteDatabase
from .paths import AppPaths
from .projects import ProjectService
from .runtime_config import RuntimeConfig, RuntimeConfigStore
from .source_files import SourceFileService
from .workflow_drafts import WorkflowDraftStore
from .work_history import WorkHistoryService


@dataclass(frozen=True)
class ApplicationContext:
    """Dependencias compartidas y validadas durante el arranque de la aplicación."""

    paths: AppPaths
    database: SQLiteDatabase
    projects: ProjectService
    source_files: SourceFileService
    workflow_drafts: WorkflowDraftStore
    work_history: WorkHistoryService
    conversations: ConversationService
    backup_service: BackupService
    ai_gateway: AIGateway
    ollama_provider: OllamaProvider
    ai_analysis_planner: AIAnalysisPlanner
    ai_data_interpreter: AIDataInterpreter
    dataset_preparation: DatasetPreparationService
    analytics_engine: AnalysisEngine
    audit_engine: AuditEngine
    analysis_workflow: AnalysisWorkflow
    business_intelligence: BusinessIntelligenceEngine
    branding_service: BrandingService
    report_generator: ReportGenerator
    config_store: RuntimeConfigStore
    config: RuntimeConfig

    @classmethod
    def initialize(cls, paths: AppPaths | None = None) -> "ApplicationContext":
        app_paths = paths or AppPaths.default()
        app_paths.ensure_base_directories()
        database = SQLiteDatabase(app_paths.database_path)
        projects = ProjectService(app_paths, database=database)
        source_files = SourceFileService(app_paths, database=database)
        workflow_drafts = WorkflowDraftStore(database)
        work_history = WorkHistoryService(app_paths, source_files, database=database)
        conversations = ConversationService(database)
        dataset_preparation = DatasetPreparationService()
        analytics_engine = AnalysisEngine()
        audit_engine = AuditEngine()
        analysis_workflow = AnalysisWorkflow(analytics_engine, audit_engine)
        business_intelligence = BusinessIntelligenceEngine()
        config_store = RuntimeConfigStore(app_paths, database=database)
        config = config_store.load()
        backup_service = BackupService(app_paths, database, config_store)
        ollama_provider = OllamaProvider()
        ai_gateway = AIGateway(
            {"ollama": ollama_provider},
            settings_provider=config_store.load,
        )
        ai_analysis_planner = AIAnalysisPlanner(ai_gateway)
        ai_data_interpreter = AIDataInterpreter(
            ai_gateway,
            config_store.load,
        )
        branding_service = BrandingService()
        report_generator = ReportGenerator(
            branding_service,
            app_paths.reports_dir,
            default_profile_id=config.branding_profile,
        )
        return cls(
            paths=app_paths,
            database=database,
            projects=projects,
            source_files=source_files,
            workflow_drafts=workflow_drafts,
            work_history=work_history,
            conversations=conversations,
            backup_service=backup_service,
            ai_gateway=ai_gateway,
            ollama_provider=ollama_provider,
            ai_analysis_planner=ai_analysis_planner,
            ai_data_interpreter=ai_data_interpreter,
            dataset_preparation=dataset_preparation,
            analytics_engine=analytics_engine,
            audit_engine=audit_engine,
            analysis_workflow=analysis_workflow,
            business_intelligence=business_intelligence,
            branding_service=branding_service,
            report_generator=report_generator,
            config_store=config_store,
            config=config,
        )

    def prepare_source_file(
        self,
        source_file_id: str,
        *,
        selected_sheet_name: str | None = None,
        header_row_number: int | None = None,
        column_mappings: tuple[ColumnMapping, ...] | None = None,
        interpretation_summary: str | None = None,
        interpretation_source: str | None = None,
        interpretation_warnings: tuple[str, ...] = (),
        column_relationships: tuple[ColumnRelationship, ...] = (),
    ) -> PreparationResult:
        """Prepara una copia administrada y verifica su SHA-256 registrado."""
        source_file = self.source_files.get_source_file(source_file_id)
        managed_path = self.source_files.path_for(source_file)
        return self.dataset_preparation.prepare(
            managed_path,
            selected_sheet_name=selected_sheet_name,
            header_row_number=header_row_number,
            column_mappings=column_mappings,
            interpretation_summary=interpretation_summary,
            interpretation_source=interpretation_source,
            interpretation_warnings=interpretation_warnings,
            column_relationships=column_relationships,
            expected_sha256=source_file.sha256,
            source_display_name=source_file.original_name,
        )
