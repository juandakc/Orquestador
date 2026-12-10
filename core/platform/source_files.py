"""Copia inmutable de archivos fuente y metadatos versionados por proyecto."""

import hashlib
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .database import SQLiteDatabase
from .paths import AppPaths
from .projects import ProjectNotFoundError


@dataclass(frozen=True)
class SourceFile:
    id: str
    project_id: str
    original_name: str
    stored_name: str
    relative_path: str
    sha256: str
    size_bytes: int
    version: int
    created_at: str


class SourceFileService:
    """Almacena copias fuente sin sobrescribir versiones previas."""

    def __init__(self, paths: AppPaths, database: SQLiteDatabase | None = None):
        self.paths = paths
        self.paths.ensure_base_directories()
        self.database = database or SQLiteDatabase(self.paths.database_path)

    @staticmethod
    def _safe_stored_name(original_name: str, file_id: str) -> str:
        # El nombre original se conserva en metadatos; nunca se usa como ruta directa.
        leaf = original_name.replace(chr(92), "/").split("/")[-1]
        safe_leaf = "".join(
            character if character.isalnum() or character in "._()-" else "_"
            for character in leaf
        ).strip(" ._")
        if not safe_leaf or safe_leaf in {".", ".."}:
            safe_leaf = "archivo"
        return f"{file_id[:12]}_{safe_leaf}"

    @staticmethod
    def _from_row(row) -> SourceFile:
        return SourceFile(
            id=row["id"],
            project_id=row["project_id"],
            original_name=row["original_name"],
            stored_name=row["stored_name"],
            relative_path=row["relative_path"],
            sha256=row["sha256"],
            size_bytes=row["size_bytes"],
            version=row["version"],
            created_at=row["created_at"],
        )

    def register_source_file(self, project_id: str, source_path: Path) -> SourceFile:
        originals_dir = self.paths.project_originals(project_id)
        source = Path(source_path).expanduser()
        if not source.is_file():
            raise FileNotFoundError(f"No existe el archivo fuente: {source}")
        with self.database.connection() as connection:
            exists = connection.execute(
                "SELECT 1 FROM projects WHERE id = ?", (str(project_id),)
            ).fetchone()
        if exists is None:
            raise ProjectNotFoundError(f"No existe el proyecto {project_id!r}.")

        project_root = self.paths.project_root(project_id)
        if project_root.is_symlink() or originals_dir.is_symlink():
            raise ValueError("Las carpetas administradas del proyecto no pueden ser enlaces simbólicos.")
        originals_dir.mkdir(parents=True, exist_ok=True)

        file_id = str(uuid4())
        stored_name = self._safe_stored_name(source.name, file_id)
        destination = originals_dir / stored_name
        temporary_path = None
        digest = hashlib.sha256()
        size_bytes = 0
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", prefix=".pending-", dir=originals_dir, delete=False
            ) as temporary, source.open("rb") as original:
                temporary_path = Path(temporary.name)
                while chunk := original.read(1024 * 1024):
                    digest.update(chunk)
                    size_bytes += len(chunk)
                    temporary.write(chunk)
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_path, destination)
            temporary_path = None

            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            name_key = source.name.casefold()
            relative_path = destination.relative_to(self.paths.root).as_posix()
            with self.database.connection(immediate=True) as connection:
                project = connection.execute(
                    "SELECT 1 FROM projects WHERE id = ?", (str(project_id),)
                ).fetchone()
                if project is None:
                    raise ProjectNotFoundError(f"No existe el proyecto {project_id!r}.")
                version = connection.execute(
                    """SELECT COALESCE(MAX(version), 0) + 1
                       FROM source_files WHERE project_id = ? AND name_key = ?""",
                    (str(project_id), name_key),
                ).fetchone()[0]
                connection.execute(
                    """INSERT INTO source_files
                       (id, project_id, original_name, name_key, stored_name,
                        relative_path, sha256, size_bytes, version, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        file_id, str(project_id), source.name, name_key, stored_name,
                        relative_path, digest.hexdigest(), size_bytes, version, now,
                    ),
                )
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

        return self.get_source_file(file_id)

    def get_source_file(self, file_id: str) -> SourceFile:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT * FROM source_files WHERE id = ?", (str(file_id),)
            ).fetchone()
        if row is None:
            raise LookupError(f"No existe el archivo fuente {file_id!r}.")
        return self._from_row(row)

    def list_source_files(self, project_id: str) -> list[SourceFile]:
        with self.database.connection() as connection:
            project = connection.execute(
                "SELECT 1 FROM projects WHERE id = ?", (str(project_id),)
            ).fetchone()
            if project is None:
                raise ProjectNotFoundError(f"No existe el proyecto {project_id!r}.")
            rows = connection.execute(
                """SELECT * FROM source_files WHERE project_id = ?
                   ORDER BY created_at DESC, version DESC""",
                (str(project_id),),
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def path_for(self, source_file: SourceFile) -> Path:
        """Resuelve la ubicación desde el ID validado y el nombre generado por la app."""
        expected = self.paths.project_originals(source_file.project_id) / source_file.stored_name
        project_root = self.paths.project_root(source_file.project_id)
        originals_dir = self.paths.project_originals(source_file.project_id)
        if (
            not source_file.stored_name
            or source_file.stored_name in {".", ".."}
            or "/" in source_file.stored_name
            or chr(92) in source_file.stored_name
            or Path(source_file.stored_name).name != source_file.stored_name
        ):
            raise ValueError("El nombre almacenado del archivo no es válido.")
        if (
            self.paths.projects_dir.is_symlink()
            or project_root.is_symlink()
            or originals_dir.is_symlink()
            or expected.is_symlink()
        ):
            raise ValueError("La ruta del archivo administrado no puede contener enlaces simbólicos.")
        if not expected.resolve(strict=False).is_relative_to(originals_dir.resolve()):
            raise ValueError("La ruta del archivo sale de la carpeta administrada del proyecto.")
        return expected
