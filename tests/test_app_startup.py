import unittest
from unittest.mock import MagicMock, patch

import app


class AppStartupIdentityTests(unittest.TestCase):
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
