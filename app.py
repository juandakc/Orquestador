"""Punto de entrada de la aplicación de escritorio Orquestador."""

import sqlite3
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from core.platform.application import ApplicationContext
from core.platform.runtime_config import ConfigCorruptionError


def main() -> int:
    """Inicializa el contexto local y abre el workspace moderno."""
    from ui.main_window import MainWindow

    application = QApplication(sys.argv)
    application.setApplicationName("Orquestador")
    application.setOrganizationName("Orquestador")

    try:
        context = ApplicationContext.initialize()
    except (OSError, sqlite3.Error, ValueError, ConfigCorruptionError):
        QMessageBox.critical(
            None,
            "No se pudo iniciar Orquestador",
            "No fue posible preparar el almacenamiento local o cargar la configuración. "
            "Verifica los permisos, el espacio disponible y la integridad de la configuración.",
        )
        return 1

    window = MainWindow(context)
    window.show()
    return application.exec()


if __name__ == "__main__":
    sys.exit(main())
