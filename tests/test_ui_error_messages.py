import unittest

from ui.error_messages import safe_error_message


class SafeErrorMessageTests(unittest.TestCase):
    def test_validation_errors_keep_actionable_messages(self):
        self.assertEqual(
            safe_error_message(ValueError("Selecciona una hoja."), "Error general."),
            "Selecciona una hoja.",
        )

    def test_operating_system_errors_use_a_safe_fallback(self):
        marker = "PRIVATE_PATH_C_Users_analyst_source_file"
        message = safe_error_message(OSError(f"cannot read {marker}"), "No se pudo leer el archivo.")

        self.assertEqual(message, "No se pudo leer el archivo.")
        self.assertNotIn(marker, message)

    def test_unexpected_internal_errors_use_a_safe_fallback(self):
        marker = "PRIVATE_DATABASE_STACK_TRACE"
        message = safe_error_message(RuntimeError(marker), "Ocurrió un error inesperado.")

        self.assertEqual(message, "Ocurrió un error inesperado.")
        self.assertNotIn(marker, message)


if __name__ == "__main__":
    unittest.main()
