"""Casos de uso y persistencia de proyectos de análisis."""

import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .database import SQLiteDatabase
from .paths import AppPaths


@dataclass(frozen=True)
class Project:
    id: str
    name: str
    description: str
    status: str
    created_at: str
    updated_at: str


class ProjectNotFoundError(LookupError):
    """Se solicita un proyecto que no existe en la base local."""


class ProjectService:
    """Coordina el registro SQLite y la carpeta administrada de cada proyecto."""

    def __init__(self, paths: AppPaths, database: SQLiteDatabase | None = None):
        self.paths = paths
        self.paths.ensure_base_directories()
        self.database = database or SQLiteDatabase(self.paths.database_path)

    @staticmethod
    def _normalize_name(name: str) -> str:
        if not isinstance(name, str):
            raise ValueError("El nombre del proyecto debe ser texto.")
        normalized = " ".join(name.split())
        if not normalized:
            raise ValueError("El nombre del proyecto es obligatorio.")
        if len(normalized) > 120:
            raise ValueError("El nombre del proyecto no puede superar 120 caracteres.")
        return normalized

    @staticmethod
    def _normalize_description(description: str) -> str:
        if not isinstance(description, str):
            raise ValueError("La descripción del proyecto debe ser texto.")
        return description.strip()

    @staticmethod
    def _from_row(row) -> Project:
        return Project(
            id=row["id"],
            name=row["name"],
            description=row["description"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def create_project(self, name: str, description: str = "") -> Project:
        normalized_name = self._normalize_name(name)
        normalized_description = self._normalize_description(description)
        project_id = str(uuid4())
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        originals_dir = self.paths.project_originals(project_id)
        originals_dir.mkdir(parents=True, exist_ok=False)

        try:
            with self.database.connection() as connection:
                connection.execute(
                    """INSERT INTO projects
                       (id, name, description, status, created_at, updated_at)
                       VALUES (?, ?, ?, 'active', ?, ?)""",
                    (project_id, normalized_name, normalized_description, now, now),
                )
        except Exception:
            shutil.rmtree(originals_dir.parent, ignore_errors=True)
            raise

        return self.get_project(project_id)

    def get_project(self, project_id: str) -> Project:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT * FROM projects WHERE id = ?", (str(project_id),)
            ).fetchone()
        if row is None:
            raise ProjectNotFoundError(f"No existe el proyecto {project_id!r}.")
        return self._from_row(row)

    def list_projects(self, include_archived: bool = False) -> list[Project]:
        query = "SELECT * FROM projects"
        parameters = ()
        if not include_archived:
            query += " WHERE status = 'active'"
        query += " ORDER BY updated_at DESC, name COLLATE NOCASE"
        with self.database.connection() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [self._from_row(row) for row in rows]
