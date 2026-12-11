"""Mensajes de error seguros para las superficies de la interfaz."""


def safe_error_message(error: Exception, fallback: str) -> str:
    """Conserva errores de validación y normaliza errores operativos o internos."""
    if isinstance(error, ValueError):
        return str(error)
    return fallback
