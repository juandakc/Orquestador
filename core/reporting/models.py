"""Contratos de vista previa y artefactos de informes."""

from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class ReportFormat(str, Enum):
    XLSX = "xlsx"
    PDF = "pdf"
    PNG = "png"
    JPG = "jpg"


@dataclass(frozen=True)
class ReportPreview:
    preview_id: str
    title: str
    report_type: str
    format: ReportFormat
    path: Path
    source_sha256: str
    data_fingerprint: str
    preview_sha256: str
    brand_profile_id: str
    brand_version: str
    draft: bool = True


@dataclass(frozen=True)
class ReportArtifact:
    artifact_id: str
    title: str
    report_type: str
    format: ReportFormat
    path: Path
    sha256: str
    source_sha256: str
    data_fingerprint: str
    brand_profile_id: str
    brand_version: str
    draft: bool = False
