"""Respaldos locales verificables y restauración con aprobación explícita."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

from .database import SQLiteDatabase
from .paths import AppPaths
from .runtime_config import RuntimeConfigStore


BACKUP_PREFIX = "orquestador-backup-"
BACKUP_FORMAT_VERSION = 1
MAX_ARCHIVE_ENTRIES = 100_000
MAX_MANIFEST_BYTES = 10 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024 * 1024
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_BACKUP_NAME_RE = re.compile(
    r"^orquestador-backup-\d{8}T\d{6}Z-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.zip$"
)


class BackupValidationError(ValueError):
    """La solicitud de respaldo/restauración o su ruta no es válida."""


class BackupIntegrityError(RuntimeError):
    """El archivo de respaldo está dañado, incompleto o fue manipulado."""


class BackupApprovalRequiredError(PermissionError):
    """La restauración requiere aprobación explícita."""


class BackupRestoreError(RuntimeError):
    """La restauración falló; el servicio intentó recuperar el estado anterior."""


@dataclass(frozen=True)
class BackupRecord:
    backup_id: str
    path: Path
    created_at: str
    reason: str
    schema_version: int
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class BackupVerification:
    valid: bool
    backup: BackupRecord


@dataclass(frozen=True)
class BackupListing:
    path: Path
    created_at: str | None
    reason: str | None
    size_bytes: int
    valid: bool
    backup: BackupRecord | None = None
    integrity_error: str | None = None


@dataclass(frozen=True)
class BackupRestoreResult:
    restored_backup: BackupRecord
    safety_backup: BackupRecord
    schema_version: int


class BackupService:
    """Crea snapshots locales, verifica su integridad y restaura con rollback."""

    def __init__(
        self,
        paths: AppPaths,
        database: SQLiteDatabase,
        config_store: RuntimeConfigStore,
    ):
        self.paths = paths
        self.database = database
        self.config_store = config_store
        self.paths.ensure_base_directories()

    def create_backup(
        self,
        *,
        reason: str = "manual",
        now: datetime | None = None,
        apply_retention: bool = True,
    ) -> BackupRecord:
        if reason not in {"manual", "automatic", "pre_restore"}:
            raise BackupValidationError("El motivo del respaldo no es válido.")
        config = self.config_store.load()
        if reason == "manual" and not config.backup_manual_enabled:
            raise BackupValidationError("Los respaldos manuales están deshabilitados.")
        if reason == "automatic" and not config.backup_auto_enabled:
            raise BackupValidationError("Los respaldos automáticos están deshabilitados.")
        timestamp = self._utc_now(now)
        self._assert_managed_roots()
        backup_id = str(uuid.uuid4())
        filename = (
            f"{BACKUP_PREFIX}{timestamp.strftime('%Y%m%dT%H%M%SZ')}-{backup_id}.zip"
        )
        archive_path = self.paths.backups_dir / filename
        archive_created = False

        try:
            with tempfile.TemporaryDirectory(
                prefix=".backup-stage-",
                dir=self.paths.backups_dir,
            ) as temporary:
                stage = Path(temporary)
                data_root = stage / "data"
                data_root.mkdir()
                staged_database = data_root / "orquestador.sqlite3"
                self._snapshot_database(staged_database)
                self._copy_managed_tree(self.paths.projects_dir, data_root / "projects")
                self._copy_managed_tree(self.paths.reports_dir, data_root / "reports")
                self._validate_snapshot_references(data_root)

                files = self._manifest_files(data_root)
                schema_version = self._database_schema_version(staged_database)
                manifest = {
                    "format_version": BACKUP_FORMAT_VERSION,
                    "backup_id": backup_id,
                    "created_at": timestamp.isoformat(timespec="seconds"),
                    "reason": reason,
                    "database_schema_version": schema_version,
                    "encryption": "none",
                    "files": files,
                }
                with zipfile.ZipFile(
                    archive_path,
                    mode="x",
                    compression=zipfile.ZIP_DEFLATED,
                    compresslevel=6,
                    allowZip64=True,
                ) as archive:
                    archive_created = True
                    directories = sorted(
                        (path for path in data_root.rglob("*") if path.is_dir()),
                        key=lambda path: path.as_posix(),
                    )
                    for directory in directories:
                        archive.write(
                            directory,
                            (Path("data") / directory.relative_to(data_root)).as_posix() + "/",
                        )
                    for entry in files:
                        relative = entry["path"].removeprefix("data/")
                        archive.write(data_root / relative, entry["path"])
                    archive.writestr(
                        "manifest.json",
                        json.dumps(
                            manifest,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        ),
                    )
            os.chmod(archive_path, 0o600)
            verification = self.verify_backup(archive_path)
            if apply_retention and reason != "pre_restore":
                self.prune_expired_backups(
                    retention_days=config.backup_retention_days,
                    now=timestamp,
                )
            return verification.backup
        except Exception:
            if archive_created and archive_path.exists() and not archive_path.is_symlink():
                archive_path.unlink(missing_ok=True)
            raise

    def verify_backup(self, path: Path) -> BackupVerification:
        archive_path = self._safe_backup_path(path)
        try:
            with zipfile.ZipFile(archive_path, "r") as archive:
                infos = archive.infolist()
                if not infos or len(infos) > MAX_ARCHIVE_ENTRIES:
                    raise BackupIntegrityError("El respaldo está vacío o supera el límite de entradas.")
                names = [info.filename for info in infos]
                if len(names) != len(set(names)):
                    raise BackupIntegrityError("El respaldo contiene rutas duplicadas.")
                manifest_info = next(
                    (info for info in infos if info.filename == "manifest.json"),
                    None,
                )
                if manifest_info is None or manifest_info.file_size > MAX_MANIFEST_BYTES:
                    raise BackupIntegrityError("El manifiesto del respaldo falta o es demasiado grande.")
                try:
                    manifest = json.loads(archive.read(manifest_info))
                except (UnicodeDecodeError, json.JSONDecodeError, OSError) as exc:
                    raise BackupIntegrityError("El manifiesto no contiene JSON válido.") from exc
                self._validate_manifest(manifest, archive_path)

                expected_files = {
                    entry["path"]: entry for entry in manifest["files"]
                }
                actual_files = set()
                total_uncompressed = 0
                for info in infos:
                    if info.filename == "manifest.json":
                        continue
                    self._validate_archive_member(info)
                    if info.is_dir():
                        continue
                    actual_files.add(info.filename)
                    total_uncompressed += info.file_size
                    if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                        raise BackupIntegrityError("El respaldo supera el tamaño máximo permitido.")
                if actual_files != set(expected_files):
                    raise BackupIntegrityError(
                        "El contenido del archivo no coincide con el manifiesto."
                    )

                for member_name, entry in expected_files.items():
                    info = archive.getinfo(member_name)
                    digest = hashlib.sha256()
                    size = 0
                    with archive.open(info, "r") as stream:
                        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                            digest.update(chunk)
                            size += len(chunk)
                    if size != entry["size_bytes"] or digest.hexdigest() != entry["sha256"]:
                        raise BackupIntegrityError(
                            f"El archivo del respaldo no supera la verificación: {member_name}."
                        )

                with tempfile.TemporaryDirectory(
                    prefix=".backup-verify-",
                    dir=self.paths.backups_dir,
                ) as temporary:
                    database_path = Path(temporary) / "orquestador.sqlite3"
                    with archive.open("data/orquestador.sqlite3", "r") as source:
                        with database_path.open("xb") as destination:
                            shutil.copyfileobj(source, destination)
                    schema_version = self._verify_database(database_path)
                    if schema_version > self.database.schema_version:
                        raise BackupIntegrityError(
                            "El respaldo fue creado con una versión de esquema más nueva que esta aplicación."
                        )
                    self._validate_archive_references(database_path, expected_files)

                archive_sha256 = self._hash_file(archive_path)
                created_at = manifest["created_at"]
                record = BackupRecord(
                    backup_id=manifest["backup_id"],
                    path=archive_path,
                    created_at=created_at,
                    reason=manifest["reason"],
                    schema_version=schema_version,
                    sha256=archive_sha256,
                    size_bytes=archive_path.stat().st_size,
                )
                return BackupVerification(valid=True, backup=record)
        except BackupIntegrityError:
            raise
        except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError) as exc:
            raise BackupIntegrityError(f"No se pudo verificar el respaldo: {exc}") from exc

    def list_backups(self) -> list[BackupRecord]:
        records = []
        for candidate in self.paths.backups_dir.glob(f"{BACKUP_PREFIX}*.zip"):
            if candidate.is_symlink() or not candidate.is_file():
                continue
            try:
                records.append(self.verify_backup(candidate).backup)
            except BackupIntegrityError:
                continue
        return sorted(records, key=lambda record: (record.created_at, record.backup_id), reverse=True)

    def list_backup_entries(self) -> list[BackupListing]:
        if self.paths.root.is_symlink() or self.paths.backups_dir.is_symlink():
            raise BackupValidationError("La carpeta administrada de respaldos no puede ser un enlace simbólico.")
        entries = []
        for candidate in self.paths.backups_dir.glob(f"{BACKUP_PREFIX}*.zip"):
            if candidate.is_symlink() or not candidate.is_file():
                continue
            size_bytes = candidate.stat().st_size
            if _BACKUP_NAME_RE.fullmatch(candidate.name) is None:
                entries.append(
                    BackupListing(
                        path=candidate,
                        created_at=None,
                        reason=None,
                        size_bytes=size_bytes,
                        valid=False,
                        integrity_error="El nombre del archivo de respaldo no es válido.",
                    )
                )
                continue
            try:
                backup = self.verify_backup(candidate).backup
            except BackupIntegrityError as exc:
                created_at = self._created_at_from_filename(candidate.name)
                entries.append(
                    BackupListing(
                        path=candidate,
                        created_at=created_at,
                        reason=None,
                        size_bytes=size_bytes,
                        valid=False,
                        integrity_error=str(exc),
                    )
                )
                continue
            entries.append(
                BackupListing(
                    path=candidate,
                    created_at=backup.created_at,
                    reason=backup.reason,
                    size_bytes=backup.size_bytes,
                    valid=True,
                    backup=backup,
                )
            )
        return sorted(
            entries,
            key=lambda entry: (entry.created_at or "", entry.path.name),
            reverse=True,
        )

    def create_automatic_backup_if_due(
        self,
        *,
        now: datetime | None = None,
    ) -> BackupRecord | None:
        config = self.config_store.load()
        if not config.backup_auto_enabled:
            return None
        timestamp = self._utc_now(now)
        automatic = [
            record for record in self.list_backups()
            if record.reason == "automatic"
        ]
        if automatic:
            latest = datetime.fromisoformat(automatic[0].created_at)
            if timestamp - latest < timedelta(hours=config.backup_interval_hours):
                return None
        return self.create_backup(reason="automatic", now=timestamp)

    def prune_expired_backups(
        self,
        *,
        retention_days: int,
        now: datetime | None = None,
    ) -> tuple[Path, ...]:
        if type(retention_days) is not int or not 1 <= retention_days <= 3650:
            raise BackupValidationError("La retención debe estar entre 1 y 3650 días.")
        timestamp = self._utc_now(now)
        cutoff = timestamp - timedelta(days=retention_days)
        removed = []
        for record in self.list_backups():
            created_at = datetime.fromisoformat(record.created_at)
            if created_at >= cutoff or record.reason == "pre_restore":
                continue
            safe_path = self._safe_backup_path(record.path)
            verified = self.verify_backup(safe_path).backup
            if (
                verified.backup_id != record.backup_id
                or verified.sha256 != record.sha256
                or safe_path.name != record.path.name
            ):
                continue
            safe_path.unlink()
            removed.append(safe_path)
        return tuple(removed)

    def restore_backup(
        self,
        path: Path,
        *,
        approved: bool = False,
    ) -> BackupRestoreResult:
        if approved is not True:
            raise BackupApprovalRequiredError(
                "La restauración reemplaza la base de datos y archivos administrados; requiere aprobación explícita."
            )
        verification = self.verify_backup(path)
        self._assert_managed_roots()
        safety_backup = self.create_backup(
            reason="pre_restore",
            apply_retention=False,
        )

        with tempfile.TemporaryDirectory(
            prefix=".restore-stage-",
            dir=self.paths.root,
        ) as temporary:
            stage = Path(temporary)
            data_root = stage / "data"
            data_root.mkdir()
            with zipfile.ZipFile(verification.backup.path, "r") as archive:
                for info in archive.infolist():
                    if info.filename == "manifest.json":
                        continue
                    self._extract_verified_member(archive, info, stage)

            staged_database = data_root / "orquestador.sqlite3"
            staged_projects = data_root / "projects"
            staged_reports = data_root / "reports"
            staged_projects.mkdir(parents=True, exist_ok=True)
            staged_reports.mkdir(parents=True, exist_ok=True)
            try:
                staged_db = SQLiteDatabase(staged_database)
                self._checkpoint_database(staged_database)
                self._verify_database(staged_database)
                self._validate_snapshot_references(data_root)
                self._swap_restored_state(
                    staged_database,
                    staged_projects,
                    staged_reports,
                    stage / "rollback",
                )
                schema_version = self.database.schema_version
            except Exception as exc:
                raise BackupRestoreError(
                    f"No se pudo restaurar el respaldo; se intentó recuperar el estado anterior. {exc}"
                ) from exc

        return BackupRestoreResult(
            restored_backup=verification.backup,
            safety_backup=safety_backup,
            schema_version=schema_version,
        )

    def _swap_restored_state(
        self,
        staged_database: Path,
        staged_projects: Path,
        staged_reports: Path,
        rollback_root: Path,
    ) -> None:
        self._assert_managed_roots()
        self._checkpoint_database(self.paths.database_path)
        rollback_root.mkdir()
        targets = (
            self.paths.database_path,
            Path(str(self.paths.database_path) + "-wal"),
            Path(str(self.paths.database_path) + "-shm"),
            self.paths.projects_dir,
            self.paths.reports_dir,
        )
        moved_old = []
        installed_new = []
        staged_pairs = (
            (staged_database, self.paths.database_path),
            (staged_projects, self.paths.projects_dir),
            (staged_reports, self.paths.reports_dir),
        )
        try:
            for index, target in enumerate(targets):
                if target.is_symlink():
                    raise BackupValidationError(
                        f"No se puede restaurar sobre un enlace simbólico: {target.name}."
                    )
                if target.exists():
                    backup_target = rollback_root / f"old-{index}-{target.name}"
                    os.replace(target, backup_target)
                    moved_old.append((backup_target, target))
            for source, target in staged_pairs:
                os.replace(source, target)
                installed_new.append(target)
            restored_database = SQLiteDatabase(self.paths.database_path)
            self._checkpoint_database(self.paths.database_path)
            self._verify_database(self.paths.database_path)
            if restored_database.schema_version != self.database.schema_version:
                raise BackupRestoreError("La base restaurada no alcanzó el esquema esperado.")
        except Exception:
            for target in reversed(installed_new):
                self._remove_owned_path(target)
            Path(str(self.paths.database_path) + "-wal").unlink(missing_ok=True)
            Path(str(self.paths.database_path) + "-shm").unlink(missing_ok=True)
            for backup_target, target in reversed(moved_old):
                if backup_target.exists():
                    os.replace(backup_target, target)
            raise

    def _assert_managed_roots(self) -> None:
        if self.paths.root.is_symlink():
            raise BackupValidationError("La raíz de la aplicación no puede ser un enlace simbólico.")
        for directory in (
            self.paths.projects_dir,
            self.paths.reports_dir,
            self.paths.backups_dir,
        ):
            if directory.is_symlink():
                raise BackupValidationError(
                    f"Una carpeta administrada no puede ser un enlace simbólico: {directory.name}."
                )
            directory.mkdir(parents=True, exist_ok=True)
        if self.paths.database_path.is_symlink():
            raise BackupValidationError("La base de datos no puede ser un enlace simbólico.")

    @staticmethod
    def _remove_owned_path(path: Path) -> None:
        if path.is_symlink():
            path.unlink(missing_ok=True)
        elif path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)

    def _snapshot_database(self, destination: Path) -> None:
        source_path = self.paths.database_path
        if not source_path.is_file() or source_path.is_symlink():
            raise BackupValidationError("La base de datos local no está disponible o no es segura.")
        source = sqlite3.connect(source_path, timeout=5.0)
        target = sqlite3.connect(destination)
        try:
            source.backup(target)
            integrity = target.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise BackupIntegrityError("La base de datos no superó integrity_check.")
            foreign_key_errors = target.execute("PRAGMA foreign_key_check").fetchall()
            if foreign_key_errors:
                raise BackupIntegrityError("La base de datos contiene referencias foráneas inválidas.")
        finally:
            target.close()
            source.close()

    def _copy_managed_tree(self, source_root: Path, destination_root: Path) -> None:
        if source_root.is_symlink():
            raise BackupValidationError(
                f"La carpeta administrada no puede ser un enlace simbólico: {source_root.name}."
            )
        destination_root.mkdir(parents=True, exist_ok=True)
        for current, directory_names, file_names in os.walk(source_root, followlinks=False):
            current_path = Path(current)
            for name in list(directory_names):
                directory = current_path / name
                if directory.is_symlink():
                    raise BackupValidationError(
                        f"No se respaldan enlaces simbólicos: {directory.name}."
                    )
                relative = directory.relative_to(source_root)
                (destination_root / relative).mkdir(parents=True, exist_ok=True)
            for name in file_names:
                source = current_path / name
                if source.is_symlink() or not source.is_file():
                    raise BackupValidationError(
                        f"Solo se respaldan archivos regulares: {source.name}."
                    )
                relative = source.relative_to(source_root)
                destination = destination_root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                before = self._hash_file(source)
                shutil.copy2(source, destination)
                after_source = self._hash_file(source)
                after_copy = self._hash_file(destination)
                if before != after_source or before != after_copy:
                    raise BackupIntegrityError(
                        f"El archivo cambió durante el respaldo: {source.name}."
                    )

    def _manifest_files(self, data_root: Path) -> list[dict]:
        files = []
        for path in sorted(data_root.rglob("*"), key=lambda item: item.as_posix()):
            if path.is_dir():
                continue
            if path.is_symlink() or not path.is_file():
                raise BackupValidationError("El staging contiene una ruta no permitida.")
            files.append(
                {
                    "path": (Path("data") / path.relative_to(data_root)).as_posix(),
                    "size_bytes": path.stat().st_size,
                    "sha256": self._hash_file(path),
                }
            )
        if "data/orquestador.sqlite3" not in {entry["path"] for entry in files}:
            raise BackupIntegrityError("El snapshot no contiene la base de datos.")
        return files

    def _validate_snapshot_references(self, data_root: Path) -> None:
        database_path = data_root / "orquestador.sqlite3"
        if not database_path.is_file():
            raise BackupIntegrityError("Falta la base de datos en el staging.")
        connection = sqlite3.connect(database_path)
        try:
            references = []
            references.extend(
                ("projects", row[0], row[1])
                for row in connection.execute(
                    "SELECT relative_path, sha256 FROM source_files"
                ).fetchall()
            )
            references.extend(
                ("reports", row[0], row[1])
                for row in connection.execute(
                    "SELECT relative_path, sha256 FROM report_artifacts"
                ).fetchall()
            )
        finally:
            connection.close()
        for expected_root, relative_path, expected_hash in references:
            relative = PurePosixPath(relative_path)
            if (
                relative.is_absolute()
                or ".." in relative.parts
                or "\\" in relative_path
                or not relative.parts
                or relative.parts[0] != expected_root
            ):
                raise BackupIntegrityError(
                    "La base de datos contiene una ruta administrada no válida."
                )
            file_path = data_root.joinpath(*relative.parts)
            if file_path.is_symlink() or not file_path.is_file():
                raise BackupIntegrityError(
                    f"Falta un archivo referenciado por la base de datos: {relative_path}."
                )
            if self._hash_file(file_path) != expected_hash:
                raise BackupIntegrityError(
                    f"El hash de un archivo referenciado no coincide: {relative_path}."
                )

    def _validate_archive_references(
        self,
        database_path: Path,
        expected_files: dict[str, dict],
    ) -> None:
        connection = sqlite3.connect(database_path)
        try:
            references = []
            references.extend(
                ("projects", row[0], row[1])
                for row in connection.execute(
                    "SELECT relative_path, sha256 FROM source_files"
                ).fetchall()
            )
            references.extend(
                ("reports", row[0], row[1])
                for row in connection.execute(
                    "SELECT relative_path, sha256 FROM report_artifacts"
                ).fetchall()
            )
        finally:
            connection.close()
        for expected_root, relative_path, expected_hash in references:
            relative = PurePosixPath(relative_path)
            if (
                relative.is_absolute()
                or ".." in relative.parts
                or "\\" in relative_path
                or not relative.parts
                or relative.parts[0] != expected_root
            ):
                raise BackupIntegrityError(
                    "La base de datos contiene una ruta de archivo no permitida."
                )
            manifest_entry = expected_files.get(f"data/{relative.as_posix()}")
            if manifest_entry is None or manifest_entry["sha256"] != expected_hash:
                raise BackupIntegrityError(
                    f"El manifiesto no conserva el archivo referenciado: {relative_path}."
                )

    def _validate_manifest(self, manifest: object, archive_path: Path) -> None:
        if not isinstance(manifest, dict):
            raise BackupIntegrityError("El manifiesto debe ser un objeto JSON.")
        required = {
            "format_version",
            "backup_id",
            "created_at",
            "reason",
            "database_schema_version",
            "files",
        }
        if not required.issubset(manifest):
            raise BackupIntegrityError("El manifiesto no contiene todos los campos requeridos.")
        if manifest["format_version"] != BACKUP_FORMAT_VERSION:
            raise BackupIntegrityError("La versión del formato de respaldo no es compatible.")
        try:
            backup_id = str(uuid.UUID(manifest["backup_id"]))
            created_at = datetime.fromisoformat(manifest["created_at"])
        except (TypeError, ValueError, AttributeError) as exc:
            raise BackupIntegrityError("El identificador o la fecha del respaldo no son válidos.") from exc
        if created_at.tzinfo is None or created_at.utcoffset() is None:
            raise BackupIntegrityError("La fecha del respaldo debe incluir zona horaria.")
        if manifest["reason"] not in {"manual", "automatic", "pre_restore"}:
            raise BackupIntegrityError("El motivo del respaldo no es válido.")
        if type(manifest["database_schema_version"]) is not int or manifest["database_schema_version"] < 1:
            raise BackupIntegrityError("La versión de esquema del respaldo no es válida.")
        match = _BACKUP_NAME_RE.fullmatch(archive_path.name)
        if match is None or match.group(1) != backup_id:
            raise BackupIntegrityError("El nombre del archivo no coincide con su manifiesto.")
        entries = manifest["files"]
        if not isinstance(entries, list) or not entries or len(entries) > MAX_ARCHIVE_ENTRIES:
            raise BackupIntegrityError("La lista de archivos del manifiesto no es válida.")
        seen = set()
        for entry in entries:
            if not isinstance(entry, dict):
                raise BackupIntegrityError("Una entrada del manifiesto no es válida.")
            member = entry.get("path")
            if not self._is_backup_file_path(member):
                raise BackupIntegrityError(
                    f"El manifiesto contiene una ruta insegura: {member!r}."
                )
            if member in seen:
                raise BackupIntegrityError("El manifiesto contiene rutas duplicadas.")
            seen.add(member)
            if (
                type(entry.get("size_bytes")) is not int
                or entry["size_bytes"] < 0
                or not isinstance(entry.get("sha256"), str)
                or _SHA256_RE.fullmatch(entry["sha256"]) is None
            ):
                raise BackupIntegrityError("El tamaño o SHA-256 de un archivo no es válido.")
        if "data/orquestador.sqlite3" not in seen:
            raise BackupIntegrityError("El manifiesto no contiene el snapshot de SQLite.")

    @staticmethod
    def _is_backup_file_path(value: object) -> bool:
        if not isinstance(value, str) or not BackupService._is_safe_archive_path(value):
            return False
        return (
            value == "data/orquestador.sqlite3"
            or value.startswith("data/projects/")
            or value.startswith("data/reports/")
        )

    @classmethod
    def _validate_archive_member(cls, info: zipfile.ZipInfo) -> None:
        name = info.filename.rstrip("/") if info.is_dir() else info.filename
        if not cls._is_safe_archive_path(name):
            raise BackupIntegrityError(f"El respaldo contiene una ruta insegura: {info.filename}.")
        mode = (info.external_attr >> 16) & 0xFFFF
        file_type = stat.S_IFMT(mode)
        if stat.S_ISLNK(mode):
            raise BackupIntegrityError("No se permiten enlaces simbólicos dentro del respaldo.")
        if info.is_dir():
            if file_type not in {0, stat.S_IFDIR}:
                raise BackupIntegrityError("Una entrada de directorio tiene un tipo inválido.")
        elif file_type not in {0, stat.S_IFREG}:
            raise BackupIntegrityError("Solo se permiten archivos regulares dentro del respaldo.")
        if info.flag_bits & 0x1:
            raise BackupIntegrityError("Los respaldos cifrados no son compatibles con este formato.")

    @staticmethod
    def _is_safe_archive_path(value: object) -> bool:
        if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
            return False
        path = PurePosixPath(value)
        if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
            return False
        normalized = path.as_posix()
        return normalized == value and (
            normalized == "data/orquestador.sqlite3"
            or normalized.startswith("data/projects/")
            or normalized.startswith("data/reports/")
            or normalized in {"data", "data/projects", "data/reports"}
        )

    def _safe_backup_path(self, path: Path) -> Path:
        candidate = Path(path).expanduser()
        if not candidate.is_absolute():
            candidate = self.paths.backups_dir / candidate
        if (
            self.paths.root.is_symlink()
            or self.paths.backups_dir.is_symlink()
            or candidate.is_symlink()
            or not candidate.is_file()
            or candidate.parent.resolve() != self.paths.backups_dir.resolve()
            or _BACKUP_NAME_RE.fullmatch(candidate.name) is None
        ):
            raise BackupValidationError(
                "El respaldo debe ser un archivo regular directamente dentro de la carpeta administrada de respaldos."
            )
        return candidate.resolve(strict=True)

    def _extract_verified_member(
        self,
        archive: zipfile.ZipFile,
        info: zipfile.ZipInfo,
        destination_root: Path,
    ) -> None:
        self._validate_archive_member(info)
        name = info.filename.rstrip("/") if info.is_dir() else info.filename
        relative = PurePosixPath(name)
        target = destination_root.joinpath(*relative.parts)
        if not target.resolve(strict=False).is_relative_to(destination_root.resolve()):
            raise BackupIntegrityError("Una ruta del respaldo intenta salir del staging.")
        if info.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() or target.is_symlink():
            raise BackupIntegrityError("El respaldo contiene rutas duplicadas o colisionadas.")
        with archive.open(info, "r") as source, target.open("xb") as destination:
            shutil.copyfileobj(source, destination)

    def _verify_database(self, path: Path) -> int:
        connection = sqlite3.connect(path)
        try:
            integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise BackupIntegrityError("La base restaurada no superó integrity_check.")
            foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
            if foreign_key_errors:
                raise BackupIntegrityError("La base restaurada contiene referencias foráneas inválidas.")
            row = connection.execute(
                "SELECT COALESCE(MAX(version), 0) FROM schema_migrations"
            ).fetchone()
            schema_version = int(row[0])
        except sqlite3.DatabaseError as exc:
            raise BackupIntegrityError("El snapshot de SQLite está dañado.") from exc
        finally:
            connection.close()
        if schema_version < 1:
            raise BackupIntegrityError("El snapshot no contiene migraciones válidas.")
        return schema_version

    @staticmethod
    def _database_schema_version(path: Path) -> int:
        connection = sqlite3.connect(path)
        try:
            return int(
                connection.execute(
                    "SELECT COALESCE(MAX(version), 0) FROM schema_migrations"
                ).fetchone()[0]
            )
        finally:
            connection.close()

    @staticmethod
    def _created_at_from_filename(filename: str) -> str | None:
        timestamp = filename[len(BACKUP_PREFIX) : len(BACKUP_PREFIX) + 16]
        try:
            parsed = datetime.strptime(timestamp, "%Y%m%dT%H%M%SZ").replace(
                tzinfo=timezone.utc
            )
        except ValueError:
            return None
        return parsed.isoformat(timespec="seconds")

    @staticmethod
    def _checkpoint_database(path: Path) -> None:
        if not path.exists():
            return
        connection = sqlite3.connect(path, timeout=5.0)
        try:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            connection.close()

    @staticmethod
    def _hash_file(path: Path) -> str:
        digest = hashlib.sha256()
        with Path(path).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _utc_now(value: datetime | None) -> datetime:
        timestamp = value or datetime.now(timezone.utc)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise BackupValidationError("Las fechas de respaldo deben incluir zona horaria.")
        return timestamp.astimezone(timezone.utc)
