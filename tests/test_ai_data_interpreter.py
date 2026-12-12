import json
import tempfile
import unittest
from pathlib import Path

from core.ai import (
    AIDataInterpreter,
    AIExternalAuthorizationError,
    AIResponseValidationError,
    AIGateway,
    ProviderResponse,
)
from core.ingestion.preparation import DatasetPreparationService
from core.platform.runtime_config import RuntimeConfig


def column(
    column_id,
    meaning,
    semantic_name,
    semantic_type,
    role,
    evidence,
    **overrides,
):
    result = {
        "column_id": column_id,
        "meaning": meaning,
        "semantic_name": semantic_name,
        "semantic_type": semantic_type,
        "role": role,
        "currency": None,
        "evidence": evidence,
        "confidence": "high",
        "warnings": [],
        "ambiguities": [],
        "related_column_ids": [],
    }
    result.update(overrides)
    return result


class FakeProvider:
    def __init__(self, provider_id, is_local, response):
        self.provider_id = provider_id
        self.is_local = is_local
        self.response = response
        self.calls = []

    def complete(self, call):
        self.calls.append(call)
        return ProviderResponse(self.response)


class AIDataInterpreterTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.source = Path(self.temp_dir.name) / "private_source.csv"
        self.source.write_text(
            "Cliente,Importe\n"
            "Ana,100.50\n"
            "Luis,200.25\n"
            "Marta,300.00\n"
            "Sara,400.75\n"
            "Juan,500.10\n"
            "Rosa,600.20\n"
            "Pedro,700.30\n",
            encoding="utf-8",
        )
        self.preparation = DatasetPreparationService().prepare(
            self.source,
            selected_sheet_name="private_source",
            header_row_number=1,
        )
        self.response = {
            "summary": "Se identificaron clientes y sus importes.",
            "columns": [
                column(
                    "column_0001",
                    "Nombre de cliente",
                    "cliente",
                    "text",
                    "dimension",
                    ["El encabezado Cliente y la muestra Ana"],
                ),
                column(
                    "column_0002",
                    "Importe numérico",
                    "importe",
                    "number",
                    "measure",
                    ["El encabezado Importe y la muestra 100.50"],
                ),
            ],
            "relationships": [],
            "warnings": [],
        }

    def make_interpreter(self, response=None):
        provider = FakeProvider(
            "ollama",
            True,
            json.dumps(self.response if response is None else response),
        )
        gateway = AIGateway(
            {"ollama": provider},
            settings_provider=lambda: RuntimeConfig(ai_model="local-test-model"),
        )
        interpreter = AIDataInterpreter(
            gateway,
            lambda: RuntimeConfig(ai_model="local-test-model"),
        )
        return interpreter, provider

    def test_interpretation_is_grounded_limited_and_returns_approved_suggestions(self):
        interpreter, provider = self.make_interpreter()

        result = interpreter.interpret(
            self.preparation.dataset,
            self.preparation.profile,
        )

        self.assertEqual(result.provider_id, "ollama")
        self.assertEqual(result.model, "local-test-model")
        self.assertEqual(len(result.suggestions), 2)
        self.assertTrue(all(item.mapping.approved_automatically for item in result.suggestions))
        payload = json.loads(provider.calls[0].messages[1].content)
        self.assertNotIn("source_sha256", payload)
        self.assertNotIn(str(self.source), provider.calls[0].messages[1].content)
        self.assertEqual(
            len(payload["columns"][0]["profile"]["examples"]),
            5,
        )

    def test_uncontextualized_iva_remains_unresolved_even_if_model_calls_it_a_tax(self):
        source = Path(self.temp_dir.name) / "iva.csv"
        source.write_text("IVA\n19000\n", encoding="utf-8")
        preparation = DatasetPreparationService().prepare(
            source,
            selected_sheet_name="iva",
            header_row_number=1,
        )
        response = {
            "summary": "Se identificó un importe asociado a IVA.",
            "columns": [
                column(
                    "column_0001",
                    "Impuesto IVA",
                    "iva",
                    "number",
                    "measure",
                    ["El encabezado IVA y la muestra 19000"],
                )
            ],
            "relationships": [],
            "warnings": [],
        }
        interpreter, _ = self.make_interpreter(response)

        result = interpreter.interpret(preparation.dataset, preparation.profile)

        self.assertTrue(result.suggestions[0].requires_confirmation)
        self.assertFalse(result.suggestions[0].mapping.approved_automatically)
        self.assertTrue(
            any("suficiente contexto" in item for item in result.suggestions[0].mapping.ambiguities)
        )

    def test_unknown_payment_status_is_checked_against_the_existing_catalog(self):
        source = Path(self.temp_dir.name) / "payment_status.csv"
        source.write_text("Estado de pago\nPendiente\n", encoding="utf-8")
        preparation = DatasetPreparationService().prepare(
            source,
            selected_sheet_name="payment_status",
            header_row_number=1,
        )
        response = {
            "summary": "Se identificó un estado de pago.",
            "columns": [
                column(
                    "column_0001",
                    "Estado de pago",
                    "payment_status",
                    "payment_status",
                    "dimension",
                    ["El encabezado Estado de pago y la muestra Pendiente"],
                )
            ],
            "relationships": [],
            "warnings": [],
        }
        interpreter, _ = self.make_interpreter(response)

        result = interpreter.interpret(preparation.dataset, preparation.profile)

        self.assertTrue(result.suggestions[0].requires_confirmation)
        self.assertTrue(
            any("catálogo de estados de pago" in item
                for item in result.suggestions[0].mapping.ambiguities)
        )

    def test_rejects_evidence_not_found_in_header_or_sample(self):
        response = json.loads(json.dumps(self.response))
        response["columns"][0]["evidence"] = ["La equivalencia semántica está confirmada"]
        interpreter, _ = self.make_interpreter(response)

        with self.assertRaises(AIResponseValidationError):
            interpreter.interpret(self.preparation.dataset, self.preparation.profile)

    def test_phone_column_proposed_as_measure_is_kept_as_an_identifier(self):
        source = Path(self.temp_dir.name) / "contactos.csv"
        source.write_text("Celular\n+56 9 8765 4321\n", encoding="utf-8")
        preparation = DatasetPreparationService().prepare(
            source,
            selected_sheet_name="contactos",
            header_row_number=1,
        )
        response = {
            "summary": "Se detectó una columna numérica.",
            "columns": [
                column(
                    "column_0001",
                    "Importe",
                    "importe",
                    "number",
                    "measure",
                    ["El encabezado Celular y la muestra 56 9 8765 4321"],
                )
            ],
            "relationships": [],
            "warnings": [],
        }
        interpreter, _ = self.make_interpreter(response)

        result = interpreter.interpret(preparation.dataset, preparation.profile)

        self.assertFalse(result.suggestions[0].requires_confirmation)
        self.assertEqual(result.suggestions[0].mapping.semantic_type, "identifier")
        self.assertEqual(result.suggestions[0].mapping.role, "identifier")

    def test_explicit_celular_header_overrides_an_ambiguous_ai_proposal(self):
        source = Path(self.temp_dir.name) / "celular.csv"
        source.write_text("Celular\nSin dato\n9.876.543\n", encoding="utf-8")
        preparation = DatasetPreparationService().prepare(
            source,
            selected_sheet_name="celular",
            header_row_number=1,
        )
        response = {
            "summary": "Se encontró un valor de texto.",
            "columns": [
                column(
                    "column_0001",
                    "Importe posiblemente textual",
                    "importe",
                    "text",
                    "dimension",
                    ["El encabezado Celular y la muestra Sin dato"],
                    ambiguities=["Confirma el significado de este campo."],
                )
            ],
            "relationships": [],
            "warnings": [],
        }
        interpreter, _ = self.make_interpreter(response)

        result = interpreter.interpret(preparation.dataset, preparation.profile)
        suggestion = result.suggestions[0]

        self.assertFalse(suggestion.requires_confirmation)
        self.assertTrue(suggestion.mapping.approved_automatically)
        self.assertEqual(suggestion.mapping.semantic_name, "celular")
        self.assertEqual(suggestion.mapping.semantic_type, "identifier")
        self.assertEqual(suggestion.mapping.role, "identifier")
        self.assertFalse(suggestion.mapping.ambiguities)

    def test_neto_total_and_paid_due_are_not_silently_interchanged(self):
        source = Path(self.temp_dir.name) / "financial_columns.csv"
        source.write_text(
            "Neto,Total,Pagado,Por Pagar\n100,119,50,69\n",
            encoding="utf-8",
        )
        preparation = DatasetPreparationService().prepare(
            source,
            selected_sheet_name="financial_columns",
            header_row_number=1,
        )
        labels = ("Neto", "Total", "Pagado", "Por Pagar")
        conflicting_names = ("total", "neto", "por_pagar", "pagado")
        sample_values = ("100", "119", "50", "69")
        response = {
            "summary": "Se interpretaron importes financieros.",
            "columns": [
                column(
                    f"column_{index:04d}",
                    f"Valor de {label}",
                    semantic_name,
                    "number",
                    "measure",
                    [f"El encabezado {label} y la muestra {sample}"],
                )
                for index, (label, semantic_name, sample) in enumerate(
                    zip(labels, conflicting_names, sample_values),
                    start=1,
                )
            ],
            "relationships": [],
            "warnings": [],
        }
        interpreter, _ = self.make_interpreter(response)

        result = interpreter.interpret(preparation.dataset, preparation.profile)

        self.assertTrue(all(item.requires_confirmation for item in result.suggestions))
        self.assertTrue(
            all(
                any("mantenerse separados" in item for item in suggestion.mapping.ambiguities)
                for suggestion in result.suggestions
            )
        )

    def test_rejects_duplicate_relationships_even_when_direction_is_reversed(self):
        response = json.loads(json.dumps(self.response))
        response["columns"][0]["related_column_ids"] = ["column_0002"]
        response["columns"][1]["related_column_ids"] = ["column_0001"]
        response["relationships"] = [
            {
                "source_column_id": "column_0001",
                "target_column_id": "column_0002",
                "meaning": "Cliente asociado al importe",
                "evidence": ["Los encabezados Cliente e Importe"],
                "confidence": "medium",
            },
            {
                "source_column_id": "column_0002",
                "target_column_id": "column_0001",
                "meaning": "Importe asociado al cliente",
                "evidence": ["Los encabezados Importe y Cliente"],
                "confidence": "medium",
            },
        ]
        interpreter, _ = self.make_interpreter(response)

        with self.assertRaises(AIResponseValidationError):
            interpreter.interpret(self.preparation.dataset, self.preparation.profile)

    def test_external_provider_is_not_called_without_operation_authorization(self):
        provider = FakeProvider(
            "external_test",
            False,
            json.dumps(self.response),
        )
        settings = RuntimeConfig(
            ai_provider_id="external_test",
            ai_model="external-model",
            external_ai_enabled=True,
        )
        gateway = AIGateway(
            {"external_test": provider},
            settings_provider=lambda: settings,
        )
        interpreter = AIDataInterpreter(gateway, lambda: settings)

        with self.assertRaises(AIExternalAuthorizationError):
            interpreter.interpret(self.preparation.dataset, self.preparation.profile)

        self.assertEqual(provider.calls, [])


if __name__ == "__main__":
    unittest.main()
