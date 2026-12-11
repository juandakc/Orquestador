"""Rutas administradas de la aplicación y de sus proyectos."""

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID


@dataclass(frozen=True)
class AppPaths:
    """Define una única raíz local para datos, proyectos, respaldos y registros."""

    root: Path

    def __post_init__(self) -> None:
        object.__setattr__(self, "root", Path(self.root).expanduser())

    @classmethod
    def default(cls) -> "AppPaths":
        return cls(Path.home() / ".orquestador")

    @property
    def database_path(self) -> Path:
        return self.root / "orquestador.sqlite3"

    @property
    def projects_dir(self) -> Path:
        return self.root / "projects"

    @property
    def backups_dir(self) -> Path:
        return self.root / "backups"

    @property
    def logs_dir(self) -> Path:
        return self.root / "logs"

    @property
    def reports_dir(self) -> Path:
        return self.root / "reports"

    def ensure_base_directories(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        for directory in (self.projects_dir, self.backups_dir, self.logs_dir, self.reports_dir):
            directory.mkdir(parents=True, exist_ok=True)
            if directory.is_symlink():
                raise ValueError(f"Una carpeta administrada no puede ser un enlace simbólico: {directory}")

    @staticmethod
    def _validated_project_id(project_id: str) -> str:
        try:
            return str(UUID(str(project_id)))
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError("El identificador del proyecto no es un UUID válido.") from exc

    def project_root(self, project_id: str) -> Path:
        """Devuelve la carpeta del proyecto sin aceptar segmentos de ruta arbitrarios."""
        return self.projects_dir / self._validated_project_id(project_id)

    def project_originals(self, project_id: str) -> Path:
        return self.project_root(project_id) / "originals"
