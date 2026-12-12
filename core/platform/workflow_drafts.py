"""Persistencia local de borradores del flujo de trabajo."""

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from .database import SQLiteDatabase


WORKFLOW_STEPS = frozenset(
    {"start", "files", "review", "analysis", "plan", "results", "report", "finish"}
)
_MAX_DRAFT_BYTES = 524288


class WorkflowDraftError(ValueError):
    """Un borrador guardado no es válido o no pudo leerse."""


class WorkflowDraftStore:
    """Guarda el único borrador activo dentro de la base local de la aplicación."""

    def __init__(self, database: SQLiteDatabase):
        self.database = database

    @staticmethod
    def _validate(draft: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(draft, Mapping):
            raise ValueError("El borrador debe ser un objeto.")
        if draft.get("schema_version") != 1:
            raise ValueError("La versión del borrador no es compatible.")
        if draft.get("step") not in WORKFLOW_STEPS:
            raise ValueError("La etapa del borrador no es válida.")
        for key in ("project_id", "source_file_id"):
            value = draft.get(key)
            if value is not None and (
                not isinstance(value, str) or not value or len(value) > 128
            ):
                raise ValueError(f"El identificador {key} no es válido.")
        state = draft.get("state")
        if not isinstance(state, Mapping):
            raise ValueError("El estado del borrador no es válido.")
        try:
            encoded = json.dumps(
                dict(draft),
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            )
        except (TypeError, ValueError, RecursionError) as exc:
            raise ValueError("El estado del borrador no se puede guardar.") from exc
        if len(encoded.encode("utf-8")) > _MAX_DRAFT_BYTES:
            raise ValueError("El borrador supera el tamaño permitido.")
        return json.loads(encoded)

    def save(self, draft: Mapping[str, Any]) -> None:
        validated = self._validate(draft)
        encoded = json.dumps(
            validated,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.database.connection(immediate=True) as connection:
            connection.execute(
                """INSERT INTO workflow_drafts(id, draft_json, updated_at)
                   VALUES ('active', ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                       draft_json = excluded.draft_json,
                       updated_at = excluded.updated_at""",
                (encoded, updated_at),
            )

    def load(self) -> dict[str, Any] | None:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT draft_json FROM workflow_drafts WHERE id = 'active'"
            ).fetchone()
        if row is None:
            return None
        try:
            decoded = json.loads(row["draft_json"])
            return self._validate(decoded)
        except (json.JSONDecodeError, TypeError, ValueError, RecursionError) as exc:
            raise WorkflowDraftError(
                "No se pudo recuperar el progreso guardado. Inicia un trabajo nuevo."
            ) from exc

    def clear(self) -> None:
        with self.database.connection(immediate=True) as connection:
            connection.execute("DELETE FROM workflow_drafts WHERE id = 'active'")
