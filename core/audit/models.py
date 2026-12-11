"""Contratos del motor de auditoría independiente."""

from dataclasses import dataclass
from enum import Enum


class AuditStatus(str, Enum):
    PASSED = "passed"
    PASSED_WITH_WARNINGS = "passed_with_warnings"
    FAILED = "failed"
    NOT_AUDITED = "not_audited"


class FindingSeverity(str, Enum):
    BLOCKING = "blocking"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class AuditFinding:
    code: str
    severity: FindingSeverity
    message: str
    affected_row_numbers: tuple[int, ...] = ()
    column_id: str | None = None
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class AuditReport:
    status: AuditStatus
    source_sha256: str | None
    calculation_policy_version: str | None
    checked_row_count: int
    checked_record_count: int
    checked_metric_count: int
    findings: tuple[AuditFinding, ...]

    @property
    def verified(self) -> bool:
        return self.status in {
            AuditStatus.PASSED,
            AuditStatus.PASSED_WITH_WARNINGS,
        }
