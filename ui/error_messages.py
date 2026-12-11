"""Mensajes de error seguros para las superficies de la interfaz."""


def safe_error_message(error: Exception, fallback: str) -> str:
    """Evita mostrar rutas locales incluidas en errores del sistema operativo."""
    if isinstance(error, OSError):
        return fallback
    return str(error)
