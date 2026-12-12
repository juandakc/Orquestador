"""Persistencia local de conversaciones, mensajes y referencias de trabajo."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from .database import SQLiteDatabase


_MESSAGE_ROLES = frozenset({"user", "assistant"})
_MESSAGE_STATUSES = frozenset({"complete", "processing", "failed"})
_MAX_MESSAGE_LENGTH = 16_384
_MAX_TITLE_LENGTH = 120


class ConversationValidationError(ValueError):
    """La conversación o sus referencias no coinciden con el historial local."""


class ConversationNotFoundError(LookupError):
    """No existe la conversación solicitada."""


@dataclass(frozen=True)
class Conversation:
    id: str
    project_id: str | None
    title: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ConversationMessage:
    id: str
    conversation_id: str
    position: int
    role: str
    content: str
    status: str
    source_file_id: str | None
    analysis_run_id: str | None
    report_artifact_id: str | None
    created_at: str
    updated_at: str


class ConversationService:
    """Guarda el transcript y sus enlaces a proyectos, fuentes, análisis e informes."""

    def __init__(self, database: SQLiteDatabase):
        if not isinstance(database, SQLiteDatabase):
            raise TypeError("ConversationService requiere SQLiteDatabase.")
        self.database = database

    def create_conversation(self, *, project_id: str | None = None, title: str = "Conversación nueva"):
        normalized_title = self._normalize_title(title)
        if project_id is not None:
            self._require_project(project_id)
        conversation_id = str(uuid4())
        now = self._now()
        try:
            with self.database.connection(immediate=True) as connection:
                connection.execute(
                    """INSERT INTO conversations
                       (id, project_id, title, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (conversation_id, project_id, normalized_title, now, now),
                )
        except sqlite3.IntegrityError as exc:
            raise ConversationValidationError(
                "No se pudo asociar la conversación al trabajo indicado."
            ) from exc
        return self.get_conversation(conversation_id)

    def get_conversation(self, conversation_id: str) -> Conversation:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT * FROM conversations WHERE id = ?",
                (str(conversation_id),),
            ).fetchone()
        if row is None:
            raise ConversationNotFoundError("No existe la conversación solicitada.")
        return self._conversation_from_row(row)

    def list_conversations(self, *, limit: int = 100) -> list[Conversation]:
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("El límite de conversaciones debe estar entre 1 y 500.")
        with self.database.connection() as connection:
            rows = connection.execute(
                """SELECT * FROM conversations
                   ORDER BY updated_at DESC, id DESC
                   LIMIT ?""",
                (limit,),
            ).fetchall()
        return [self._conversation_from_row(row) for row in rows]

    def attach_project(self, conversation_id: str, project_id: str) -> Conversation:
        self._require_project(project_id)
        now = self._now()
        with self.database.connection(immediate=True) as connection:
            row = connection.execute(
                "SELECT project_id FROM conversations WHERE id = ?",
                (str(conversation_id),),
            ).fetchone()
            if row is None:
                raise ConversationNotFoundError("No existe la conversación solicitada.")
            if row["project_id"] not in (None, str(project_id)):
                raise ConversationValidationError(
                    "La conversación ya está asociada a otro trabajo."
                )
            connection.execute(
                """UPDATE conversations SET project_id = ?, updated_at = ?
                   WHERE id = ?""",
                (str(project_id), now, str(conversation_id)),
            )
        return self.get_conversation(conversation_id)

    def add_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        *,
        status: str = "complete",
        source_file_id: str | None = None,
        analysis_run_id: str | None = None,
        report_artifact_id: str | None = None,
    ) -> ConversationMessage:
        self._validate_message(role, content, status)
        message_id = str(uuid4())
        now = self._now()
        with self.database.connection(immediate=True) as connection:
            conversation = connection.execute(
                "SELECT project_id, title FROM conversations WHERE id = ?",
                (str(conversation_id),),
            ).fetchone()
            if conversation is None:
                raise ConversationNotFoundError("No existe la conversación solicitada.")
            self._validate_references(
                connection,
                conversation["project_id"],
                source_file_id=source_file_id,
                analysis_run_id=analysis_run_id,
                report_artifact_id=report_artifact_id,
            )
            position = connection.execute(
                """SELECT COALESCE(MAX(position), 0) + 1
                   FROM conversation_messages WHERE conversation_id = ?""",
                (str(conversation_id),),
            ).fetchone()[0]
            connection.execute(
                """INSERT INTO conversation_messages
                   (id, conversation_id, position, role, content, status,
                    source_file_id, analysis_run_id, report_artifact_id,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    message_id,
                    str(conversation_id),
                    position,
                    role,
                    content,
                    status,
                    source_file_id,
                    analysis_run_id,
                    report_artifact_id,
                    now,
                    now,
                ),
            )
            title = conversation["title"]
            if role == "user" and title == "Conversación nueva":
                first_line = content.strip().splitlines()[0]
                title = first_line[:_MAX_TITLE_LENGTH].rstrip()
            connection.execute(
                """UPDATE conversations SET title = ?, updated_at = ?
                   WHERE id = ?""",
                (title, now, str(conversation_id)),
            )
        return self.get_message(message_id)

    def update_message(
        self,
        message_id: str,
        content: str,
        *,
        status: str,
        analysis_run_id: str | None = None,
        report_artifact_id: str | None = None,
    ) -> ConversationMessage:
        self._validate_message("assistant", content, status)
        now = self._now()
        with self.database.connection(immediate=True) as connection:
            row = connection.execute(
                """SELECT m.conversation_id, c.project_id,
                          m.analysis_run_id, m.report_artifact_id
                   FROM conversation_messages AS m
                   JOIN conversations AS c ON c.id = m.conversation_id
                   WHERE m.id = ? AND m.role = 'assistant'""",
                (str(message_id),),
            ).fetchone()
            if row is None:
                raise ConversationNotFoundError(
                    "No existe el mensaje de respuesta solicitado."
                )
            if analysis_run_id is None:
                analysis_run_id = row["analysis_run_id"]
            if report_artifact_id is None:
                report_artifact_id = row["report_artifact_id"]
            self._validate_references(
                connection,
                row["project_id"],
                analysis_run_id=analysis_run_id,
                report_artifact_id=report_artifact_id,
            )
            connection.execute(
                """UPDATE conversation_messages
                   SET content = ?, status = ?, analysis_run_id = ?,
                       report_artifact_id = ?, updated_at = ?
                   WHERE id = ?""",
                (
                    content,
                    status,
                    analysis_run_id,
                    report_artifact_id,
                    now,
                    str(message_id),
                ),
            )
            connection.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, row["conversation_id"]),
            )
        return self.get_message(message_id)

    def get_message(self, message_id: str) -> ConversationMessage:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT * FROM conversation_messages WHERE id = ?",
                (str(message_id),),
            ).fetchone()
        if row is None:
            raise ConversationNotFoundError("No existe el mensaje solicitado.")
        return self._message_from_row(row)

    def list_messages(self, conversation_id: str) -> list[ConversationMessage]:
        self.get_conversation(conversation_id)
        with self.database.connection() as connection:
            rows = connection.execute(
                """SELECT * FROM conversation_messages
                   WHERE conversation_id = ?
                   ORDER BY position""",
                (str(conversation_id),),
            ).fetchall()
        return [self._message_from_row(row) for row in rows]

    @staticmethod
    def _validate_message(role: str, content: str, status: str) -> None:
        if not isinstance(role, str) or role not in _MESSAGE_ROLES:
            raise ConversationValidationError("El rol del mensaje no está permitido.")
        if (
            not isinstance(content, str)
            or not content.strip()
            or len(content) > _MAX_MESSAGE_LENGTH
        ):
            raise ConversationValidationError(
                f"El mensaje debe contener entre 1 y {_MAX_MESSAGE_LENGTH} caracteres."
            )
        try:
            content.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ConversationValidationError(
                "El mensaje no es texto UTF-8 válido."
            ) from exc
        if not isinstance(status, str) or status not in _MESSAGE_STATUSES:
            raise ConversationValidationError("El estado del mensaje no está permitido.")

    @staticmethod
    def _normalize_title(title: str) -> str:
        if not isinstance(title, str):
            raise ConversationValidationError("El título debe ser texto.")
        normalized = " ".join(title.split())
        if not normalized or len(normalized) > _MAX_TITLE_LENGTH:
            raise ConversationValidationError(
                f"El título debe contener entre 1 y {_MAX_TITLE_LENGTH} caracteres."
            )
        return normalized

    @staticmethod
    def _validate_references(
        connection,
        project_id: str | None,
        *,
        source_file_id: str | None = None,
        analysis_run_id: str | None = None,
        report_artifact_id: str | None = None,
    ) -> None:
        if project_id is None and any(
            reference is not None
            for reference in (source_file_id, analysis_run_id, report_artifact_id)
        ):
            raise ConversationValidationError(
                "Asocia la conversación a un trabajo antes de vincular sus datos."
            )
        for reference, table, column in (
            (source_file_id, "source_files", "id"),
            (analysis_run_id, "analysis_runs", "id"),
            (report_artifact_id, "report_artifacts", "id"),
        ):
            if reference is None:
                continue
            row = connection.execute(
                f"SELECT project_id FROM {table} WHERE {column} = ?",
                (str(reference),),
            ).fetchone()
            if row is None or row["project_id"] != project_id:
                raise ConversationValidationError(
                    "Una referencia del mensaje no pertenece al trabajo de la conversación."
                )
        if analysis_run_id and report_artifact_id:
            artifact = connection.execute(
                "SELECT analysis_run_id FROM report_artifacts WHERE id = ?",
                (str(report_artifact_id),),
            ).fetchone()
            if artifact is None or artifact["analysis_run_id"] != analysis_run_id:
                raise ConversationValidationError(
                    "El informe no corresponde a la ejecución indicada."
                )

    def _require_project(self, project_id: str) -> None:
        with self.database.connection() as connection:
            exists = connection.execute(
                "SELECT 1 FROM projects WHERE id = ?",
                (str(project_id),),
            ).fetchone()
        if exists is None:
            raise ConversationValidationError("El trabajo asociado no existe.")

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="microseconds")

    @staticmethod
    def _conversation_from_row(row) -> Conversation:
        return Conversation(
            id=row["id"],
            project_id=row["project_id"],
            title=row["title"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _message_from_row(row) -> ConversationMessage:
        return ConversationMessage(
            id=row["id"],
            conversation_id=row["conversation_id"],
            position=row["position"],
            role=row["role"],
            content=row["content"],
            status=row["status"],
            source_file_id=row["source_file_id"],
            analysis_run_id=row["analysis_run_id"],
            report_artifact_id=row["report_artifact_id"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
