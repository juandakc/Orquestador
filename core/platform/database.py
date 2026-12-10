"""SQLite local con migraciones explícitas y transacciones controladas."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


_MIGRATIONS = (
    (
        1,
        (
            """CREATE TABLE projects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 1 AND 120),
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK(status IN ('active', 'archived')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            "CREATE INDEX idx_projects_status_updated ON projects(status, updated_at DESC)",
        ),
    ),
    (
        2,
        (
            """CREATE TABLE source_files (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
                original_name TEXT NOT NULL,
                name_key TEXT NOT NULL,
                stored_name TEXT NOT NULL,
                relative_path TEXT NOT NULL UNIQUE,
                sha256 TEXT NOT NULL CHECK(length(sha256) = 64),
                size_bytes INTEGER NOT NULL CHECK(size_bytes >= 0),
                version INTEGER NOT NULL CHECK(version >= 1),
                created_at TEXT NOT NULL,
                UNIQUE(project_id, name_key, version),
                UNIQUE(project_id, stored_name)
            )""",
            "CREATE INDEX idx_source_files_project_created ON source_files(project_id, created_at DESC, version DESC)",
        ),
    ),
    (
        3,
        (
            """CREATE TABLE app_config (
                config_key TEXT PRIMARY KEY CHECK(config_key = 'runtime'),
                schema_version INTEGER NOT NULL CHECK(schema_version >= 1),
                config_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
        ),
    ),
)


class SQLiteDatabase:
    """Abre conexiones de corta duración y aplica migraciones en orden."""

    def __init__(self, path: Path):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA synchronous = FULL")
        return connection

    @contextmanager
    def connection(self, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        connection = self._connect()
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = FULL")
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            current = connection.execute(
                "SELECT COALESCE(MAX(version), 0) FROM schema_migrations"
            ).fetchone()[0]
            for version, statements in _MIGRATIONS:
                if version <= current:
                    continue
                for statement in statements:
                    connection.execute(statement)
                connection.execute(
                    "INSERT INTO schema_migrations(version) VALUES (?)", (version,)
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @property
    def schema_version(self) -> int:
        with self.connection() as connection:
            return int(
                connection.execute(
                    "SELECT COALESCE(MAX(version), 0) FROM schema_migrations"
                ).fetchone()[0]
            )
