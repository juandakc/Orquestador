import unittest
from unittest.mock import MagicMock, patch

import app


class AppStartupIdentityTests(unittest.TestCase):
    def test_entrypoint_does_not_expose_the_retired_customer_specific_window(self):
        self.assertFalse(hasattr(app, "Ventana"))
        self.assertFalse(hasattr(app, "TrabajoAgente"))

    def test_startup_errors_do_not_expose_local_storage_paths(self):
        application = MagicMock()
        marker = "PRIVATE_PATH_C_Users_analyst_orquestador_sqlite"

        with (
            patch("app.QApplication", return_value=application),
            patch(
                "app.ApplicationContext.initialize",
                side_effect=OSError(f"cannot open {marker}"),
            ),
            patch("app.QMessageBox.critical") as critical,
        ):
            result = app.main()

        self.assertEqual(result, 1)
        message = critical.call_args.args[2]
        self.assertNotIn(marker, message)
        self.assertIn("permisos", message.casefold())

    def test_startup_uses_product_identity_not_customer_branding(self):
        application = MagicMock()
        context = object()
        window = MagicMock()
        application.exec.return_value = 17

        with (
            patch("app.QApplication", return_value=application),
            patch(
                "app.ApplicationContext.initialize",
                return_value=context,
            ),
            patch("ui.main_window.MainWindow", return_value=window),
        ):
            result = app.main()

        application.setApplicationName.assert_called_once_with("Orquestador")
        application.setOrganizationName.assert_called_once_with("Orquestador")
        window.show.assert_called_once_with()
        self.assertEqual(result, 17)


if __name__ == "__main__":
    unittest.main()
