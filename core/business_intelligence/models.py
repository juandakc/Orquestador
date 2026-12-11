"""Contratos de inteligencia de negocio ligados a evidencia auditada."""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from core.audit.models import AuditReport, AuditStatus
from core.analytics.models import FilterCondition, MetricOperation


class InsightKind(str, Enum):
    FACT = "fact"
    INTERPRETATION = "interpretation"
    HYPOTHESIS = "hypothesis"
    RECOMMENDATION = "recommendation"
    LIMITATION = "limitation"


@dataclass(frozen=True)
class BusinessInsight:
    kind: InsightKind
    code: str
    title: str
    metric_name: str | None = None
    metric_operation: MetricOperation | None = None
    currency: str | None = None
    value: Decimal | int | None = None
    dimensions: tuple[tuple[str, object], ...] = ()
    source_row_numbers: tuple[int, ...] = ()
    is_grand_total: bool = False
    non_null_count: int = 0
    null_count: int = 0
    message: str | None = None
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class BusinessIntelligenceResult:
    source_sha256: str
    audit_status: AuditStatus
    audit_report: AuditReport
    total_row_count: int
    included_row_count: int
    excluded_row_count: int
    applied_filters: tuple[FilterCondition, ...]
    insights: tuple[BusinessInsight, ...]
    warnings: tuple[str, ...]

    @property
    def facts(self) -> tuple[BusinessInsight, ...]:
        return tuple(item for item in self.insights if item.kind is InsightKind.FACT)

    @property
    def limitations(self) -> tuple[BusinessInsight, ...]:
        return tuple(
            item for item in self.insights if item.kind is InsightKind.LIMITATION
        )

    @property
    def reportable(self) -> bool:
        return (
            self.audit_status in {
                AuditStatus.PASSED,
                AuditStatus.PASSED_WITH_WARNINGS,
            }
            and isinstance(self.audit_report, AuditReport)
            and self.audit_report.verified
            and self.audit_report.status is self.audit_status
            and self.audit_report.source_sha256 == self.source_sha256
            and self.audit_report.checked_row_count == self.total_row_count
            and self.included_row_count + self.excluded_row_count == self.total_row_count
        )
