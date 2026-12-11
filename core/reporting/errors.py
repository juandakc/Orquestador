"""Errores controlados del ciclo de generación y aprobación de informes."""


class ReportGenerationError(RuntimeError):
    """No se pudo generar un entregable válido."""


class ReportApprovalRequiredError(ReportGenerationError):
    """La finalización requiere aprobación explícita de la vista previa."""


class StaleReportPreviewError(ReportGenerationError):
    """La vista previa ya no corresponde a los datos o a la marca actuales."""
