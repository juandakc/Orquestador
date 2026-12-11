"""Errores controlados del límite de inteligencia artificial."""


class AIGatewayError(RuntimeError):
    """Error seguro y esperado durante una operación del AI Gateway."""


class AIProviderError(AIGatewayError):
    """El proveedor no pudo completar una solicitud."""


class AIProviderUnavailableError(AIProviderError):
    """El proveedor no está disponible."""


class AIProviderTimeoutError(AIProviderError):
    """La solicitud excedió el tiempo máximo permitido."""


class AIProviderResponseError(AIProviderError):
    """El proveedor devolvió una respuesta inválida."""


class AIProviderConfigurationError(AIProviderError):
    """Falta o no es válida la configuración requerida por el proveedor."""


class AIProviderNotFoundError(AIGatewayError):
    """El proveedor seleccionado no está registrado."""


class AIProviderDisabledError(AIGatewayError):
    """El proveedor seleccionado está deshabilitado por configuración."""


class AIExternalAuthorizationError(AIGatewayError):
    """La operación externa no cuenta con autorización explícita vigente."""


class AIRequestCancelled(AIGatewayError):
    """La operación fue cancelada."""


class AIInputLimitError(AIGatewayError):
    """La solicitud supera el tamaño máximo de entrada."""


class AIOutputLimitError(AIGatewayError):
    """La respuesta supera el tamaño máximo permitido."""


class AIResponseValidationError(AIGatewayError):
    """La respuesta estructurada no cumple el contrato solicitado."""
