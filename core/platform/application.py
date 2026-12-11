"""Bootstrap único de los servicios locales de Orquestador."""

from dataclasses import dataclass

from core.ingestion.preparation import DatasetPreparationService

from .database import SQLiteDatabase
from .paths import AppPaths
from .projects import ProjectService
from .runtime_config import RuntimeConfig, RuntimeConfigStore
from .source_files import SourceFileService


@dataclass(frozen=True)
class ApplicationContext:
    """Dependencias compartidas y validadas durante el arranque de la aplicación."""

    paths: AppPaths
    database: SQLiteDatabase
    projects: ProjectService
    source_files: SourceFileService
    dataset_preparation: DatasetPreparationService
    config_store: RuntimeConfigStore
    config: RuntimeConfig

    @classmethod
    def initialize(cls, paths: AppPaths | None = None) -> "ApplicationContext":
        app_paths = paths or AppPaths.default()
        app_paths.ensure_base_directories()
        database = SQLiteDatabase(app_paths.database_path)
        projects = ProjectService(app_paths, database=database)
        source_files = SourceFileService(app_paths, database=database)
        dataset_preparation = DatasetPreparationService()
        config_store = RuntimeConfigStore(app_paths, database=database)
        config = config_store.load()
        return cls(
            paths=app_paths,
            database=database,
            projects=projects,
            source_files=source_files,
            dataset_preparation=dataset_preparation,
            config_store=config_store,
            config=config,
        )
