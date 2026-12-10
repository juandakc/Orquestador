"""Configuración central validada y persistida localmente en SQLite."""

import json
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timezone

from .database import SQLiteDatabase
from .paths import AppPaths


CONFIG_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class RuntimeConfig:
    """Opciones de ejecución V1; nunca contiene credenciales ni secretos."""

    local_ai_enabled: bool = True
    external_ai_enabled: bool = False
    require_external_approval_per_operation: bool = True
    logs_local_only: bool = True
    updates_manual: bool = True
    backup_auto_enabled: bool = True
    backup_manual_enabled: bool = True
    backup_interval_hours: int = 24
    backup_retention_days: int = 90
    storage_mode: str = "managed"
    database_mode: str = "single"
    branding_profile: str = "marina_vital"

    def __post_init__(self) -> None:
        boolean_fields = (
            "local_ai_enabled",
            "external_ai_enabled",
            "require_external_approval_per_operation",
            "logs_local_only",
            "updates_manual",
            "backup_auto_enabled",
            "backup_manual_enabled",
        )
        for field_name in boolean_fields:
            if type(getattr(self, field_name)) is not bool:
                raise ValueError(f"{field_name} debe ser un valor booleano.")

        if not self.require_external_approval_per_operation:
            raise ValueError("Cada operación con IA externa requiere aprobación explícita.")
        if not self.logs_local_only:
            raise ValueError("Los registros de V1 deben permanecer locales.")
        if not self.updates_manual:
            raise ValueError("Las actualizaciones de V1 deben ser manuales.")
        if not self.backup_auto_enabled or not self.backup_manual_enabled:
            raise ValueError("V1 mantiene habilitados los respaldos automáticos y manuales.")
        if self.storage_mode != "managed":
            raise ValueError("V1 utiliza almacenamiento administrado por la aplicación.")
        if self.database_mode != "single":
            raise ValueError("V1 utiliza una base de datos SQLite de usuario único.")
        if type(self.backup_interval_hours) is not int or not 1 <= self.backup_interval_hours <= 168:
            raise ValueError("El intervalo de respaldo debe estar entre 1 y 168 horas.")
        if type(self.backup_retention_days) is not int or not 1 <= self.backup_retention_days <= 3650:
            raise ValueError("La retención de respaldos debe estar entre 1 y 3650 días.")
        if (
            not isinstance(self.branding_profile, str)
            or not self.branding_profile.strip()
            or len(self.branding_profile) > 80
        ):
            raise ValueError("El perfil corporativo debe ser texto válido de máximo 80 caracteres.")


class ConfigCorruptionError(RuntimeError):
    """La configuración guardada no puede interpretarse de forma segura."""


class RuntimeConfigStore:
    """Lee y guarda una configuración única con esquema explícitamente versionado."""

    def __init__(self, paths: AppPaths, database: SQLiteDatabase | None = None):
        self.paths = paths
        self.paths.ensure_base_directories()
        self.database = database or SQLiteDatabase(self.paths.database_path)

    def load(self) -> RuntimeConfig:
        with self.database.connection() as connection:
            row = connection.execute(
                "SELECT schema_version, config_json FROM app_config WHERE config_key = 'runtime'"
            ).fetchone()

        if row is None:
            return RuntimeConfig()
        if row["schema_version"] != CONFIG_SCHEMA_VERSION:
            raise ConfigCorruptionError(
                f"Versión de configuración no compatible: {row['schema_version']}."
            )

        try:
            payload = json.loads(row["config_json"])
        except (TypeError, json.JSONDecodeError) as exc:
            raise ConfigCorruptionError("La configuración guardada no contiene JSON válido.") from exc

        if not isinstance(payload, dict):
            raise ConfigCorruptionError("La configuración guardada debe ser un objeto JSON.")

        expected_fields = {field.name for field in fields(RuntimeConfig)}
        actual_fields = set(payload)
        if actual_fields != expected_fields:
            unknown = sorted(actual_fields - expected_fields)
            missing = sorted(expected_fields - actual_fields)
            raise ConfigCorruptionError(
                f"Campos de configuración incompatibles. Desconocidos: {unknown}; faltantes: {missing}."
            )

        try:
            return RuntimeConfig(**payload)
        except (TypeError, ValueError) as exc:
            raise ConfigCorruptionError(f"La configuración guardada no es válida: {exc}") from exc

    def save(self, config: RuntimeConfig) -> RuntimeConfig:
        if not isinstance(config, RuntimeConfig):
            raise TypeError("save requiere una instancia validada de RuntimeConfig.")
        serialized = json.dumps(asdict(config), ensure_ascii=False, sort_keys=True)
        updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.database.connection(immediate=True) as connection:
            connection.execute(
                """INSERT INTO app_config(config_key, schema_version, config_json, updated_at)
                   VALUES ('runtime', ?, ?, ?)
                   ON CONFLICT(config_key) DO UPDATE SET
                     schema_version = excluded.schema_version,
                     config_json = excluded.config_json,
                     updated_at = excluded.updated_at""",
                (CONFIG_SCHEMA_VERSION, serialized, updated_at),
            )
        return config
