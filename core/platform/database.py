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
    (
        4,
        (
            """CREATE TABLE analysis_runs (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
                source_file_id TEXT NOT NULL REFERENCES source_files(id) ON DELETE RESTRICT,
                source_name TEXT NOT NULL,
                source_sha256 TEXT NOT NULL CHECK(length(source_sha256) = 64),
                workflow_status TEXT NOT NULL,
                audit_status TEXT,
                reportable INTEGER NOT NULL CHECK(reportable IN (0, 1)),
                total_row_count INTEGER CHECK(total_row_count IS NULL OR total_row_count >= 0),
                included_row_count INTEGER CHECK(included_row_count IS NULL OR included_row_count >= 0),
                excluded_row_count INTEGER CHECK(excluded_row_count IS NULL OR excluded_row_count >= 0),
                request_json TEXT NOT NULL,
                result_json TEXT NOT NULL,
                warnings_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""",
            "CREATE INDEX idx_analysis_runs_project_created ON analysis_runs(project_id, created_at DESC, id DESC)",
            """CREATE TABLE report_artifacts (
                id TEXT PRIMARY KEY,
                analysis_run_id TEXT NOT NULL REFERENCES analysis_runs(id) ON DELETE RESTRICT,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
                source_file_id TEXT NOT NULL REFERENCES source_files(id) ON DELETE RESTRICT,
                title TEXT NOT NULL,
                report_type TEXT NOT NULL,
                format TEXT NOT NULL CHECK(format IN ('xlsx', 'pdf', 'png', 'jpg')),
                relative_path TEXT NOT NULL UNIQUE,
                sha256 TEXT NOT NULL CHECK(length(sha256) = 64),
                source_sha256 TEXT NOT NULL CHECK(length(source_sha256) = 64),
                data_fingerprint TEXT NOT NULL CHECK(length(data_fingerprint) = 64),
                brand_profile_id TEXT NOT NULL,
                brand_version TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""",
            "CREATE INDEX idx_report_artifacts_project_created ON report_artifacts(project_id, created_at DESC, id DESC)",
            "CREATE INDEX idx_report_artifacts_analysis_run ON report_artifacts(analysis_run_id)",
        ),
    ),
    (
        5,
        (
            """CREATE TABLE workflow_drafts (
                id TEXT PRIMARY KEY CHECK(id = 'active'),
                draft_json TEXT NOT NULL CHECK(length(draft_json) <= 524288),
                updated_at TEXT NOT NULL
            )""",
        ),
    ),
    (
        6,
        (
            """CREATE TABLE conversations (
                id TEXT PRIMARY KEY,
                project_id TEXT REFERENCES projects(id) ON DELETE RESTRICT,
                title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 1 AND 120),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""",
            "CREATE INDEX idx_conversations_updated ON conversations(updated_at DESC, id DESC)",
            """CREATE TABLE conversation_messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL
                    REFERENCES conversations(id) ON DELETE RESTRICT,
                position INTEGER NOT NULL CHECK(position >= 1),
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL CHECK(length(trim(content)) BETWEEN 1 AND 16384),
                status TEXT NOT NULL CHECK(status IN ('complete', 'processing', 'failed')),
                source_file_id TEXT REFERENCES source_files(id) ON DELETE RESTRICT,
                analysis_run_id TEXT REFERENCES analysis_runs(id) ON DELETE RESTRICT,
                report_artifact_id TEXT REFERENCES report_artifacts(id) ON DELETE RESTRICT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(conversation_id, position)
            )""",
            "CREATE INDEX idx_conversation_messages_order ON conversation_messages(conversation_id, position)",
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
