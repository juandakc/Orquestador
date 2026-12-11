import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from core.ai import (
    AIExternalAuthorizationError,
    AIMessage,
    AIRequest,
    AIResponseValidationError,
    AIGateway,
    ProviderResponse,
)
from core.ai.analysis_planner import (
    AIAnalysisPlanner,
    AnalysisPlanNotExecutableError,
)
from core.analytics.capabilities import (
    AnalysisCapabilityStatus,
    get_analysis_capability,
)
from core.ingestion.preparation import DatasetPreparationService
from core.ingestion.semantic_mapping import ColumnMapping
from core.platform.runtime_config import RuntimeConfig


DEFAULT_REPORT_STRUCTURE = [
    "title",
    "analysis_summary",
    "verified_results",
    "limitations",
    "audit_evidence",
    "source_lineage",
]


def plan_payload(**overrides):
    payload = {
        "source_id": "current_dataset",
        "selected_column_ids": ["column_0001", "column_0002"],
        "dimensions": ["column_0001"],
        "indicators": [
            {
                "name": "total_amount",
                "label": "Total importe",
                "operation": "sum",
                "column_id": "column_0002",
            }
        ],
        "filters": [],
        "include_grand_total": True,
        "periods": [],
        "comparisons": [],
        "visualizations": [
            {
                "kind": "table",
                "dimension_ids": ["column_0001"],
                "indicator_names": ["total_amount"],
            }
        ],
        "report_structure": DEFAULT_REPORT_STRUCTURE,
        "assumptions": [],
        "clarification_questions": [],
    }
    payload.update(overrides)
    return payload


class FakeProvider:
    provider_id = "ollama"
    is_local = True

    def __init__(self, response):
        self.response = response
        self.calls = []

    def complete(self, call):
        self.calls.append(call)
        return ProviderResponse(self.response)


class AIAnalysisPlannerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.source = Path(self.temp_dir.name) / "pagos_privados.csv"
        self.source.write_text(
            "Estado de pago,Importe,Fecha\nPagadas,100.50,2026-01-02\nCLIENTE PRIVADO,888.88,2026-02-02\n",
            encoding="utf-8",
        )
        self.preparation = DatasetPreparationService().prepare(
            self.source,
            selected_sheet_name="pagos_privados",
            header_row_number=1,
            column_mappings=(
                ColumnMapping(
                    "column_0001",
                    "payment_status",
                    "payment_status",
                    "dimension",
                    True,
                ),
                ColumnMapping(
                    "column_0002",
                    "amount",
                    "currency",
                    "measure",
                    True,
                    currency="COP",
                ),
                ColumnMapping(
                    "column_0003",
                    "transaction_date",
                    "date",
                    "dimension",
                    True,
                ),
            ),
        )

    def make_planner(self, payload):
        provider = FakeProvider(json.dumps(payload, ensure_ascii=False))
        gateway = AIGateway(
            {"ollama": provider},
            settings_provider=lambda: RuntimeConfig(ai_model="local-test-model"),
        )
        return AIAnalysisPlanner(gateway), provider

    def test_builds_valid_analysis_request_from_confirmed_mappings(self):
        planner, _ = self.make_planner(plan_payload())

        plan = planner.propose(self.preparation, "Total de importe por estado")

        request = plan.to_analysis_request()
        self.assertEqual(request.group_by, ("column_0001",))
        self.assertEqual(request.metrics[0].column_id, "column_0002")
        self.assertEqual(request.metrics[0].operation.value, "sum")
        self.assertTrue(request.include_grand_total)
        self.assertTrue(plan.is_executable)

    def test_table_visualization_must_match_the_executable_analysis_request(self):
        mismatched_dimensions = plan_payload(
            visualizations=[
                {
                    "kind": "table",
                    "dimension_ids": [],
                    "indicator_names": ["total_amount"],
                }
            ]
        )
        mismatched_indicators = plan_payload(
            indicators=[
                {
                    "name": "total_amount",
                    "label": "Total importe",
                    "operation": "sum",
                    "column_id": "column_0002",
                },
                {
                    "name": "average_amount",
                    "label": "Promedio importe",
                    "operation": "average",
                    "column_id": "column_0002",
                },
            ],
            visualizations=[
                {
                    "kind": "table",
                    "dimension_ids": ["column_0001"],
                    "indicator_names": ["total_amount"],
                }
            ],
        )

        for payload in (mismatched_dimensions, mismatched_indicators):
            with self.subTest(payload=payload):
                planner, _ = self.make_planner(payload)
                with self.assertRaises(AIResponseValidationError):
                    planner.propose(
                        self.preparation,
                        "Total importe por estado de pago",
                    )

    def test_only_metadata_and_confirmed_semantics_are_sent_to_gateway(self):
        planner, provider = self.make_planner(plan_payload())

        planner.propose(self.preparation, "Total de importe por estado")

        transferred = "\n".join(
            message.content for message in provider.calls[0].messages
        )
        self.assertIn("column_0001", transferred)
        self.assertIn("payment_status", transferred)
        self.assertNotIn("CLIENTE PRIVADO", transferred)
        self.assertNotIn("888.88", transferred)
        self.assertNotIn("100.50", transferred)
        self.assertNotIn("pagos_privados.csv", transferred)
        self.assertNotIn(self.preparation.dataset.source_sha256, transferred)

    def test_incomplete_column_profile_fails_before_gateway_dispatch(self):
        profile = self.preparation.profile
        self.assertIsNotNone(profile)
        incomplete = replace(
            self.preparation,
            profile=replace(profile, columns=()),
        )
        planner, provider = self.make_planner(plan_payload())

        with self.assertRaisesRegex(ValueError, "perfil preparado"):
            planner.propose(incomplete, "Total de importe por estado")

        self.assertEqual(provider.calls, [])

    def test_rejects_columns_and_operations_outside_confirmed_capabilities(self):
        invalid = plan_payload(
            dimensions=["column_9999"],
            indicators=[
                {
                    "name": "invented",
                    "label": "Inventado",
                    "operation": "execute",
                    "column_id": "column_0002",
                }
            ],
        )
        planner, _ = self.make_planner(invalid)

        with self.assertRaises(AIResponseValidationError):
            planner.propose(self.preparation, "Analiza esto")

    def test_rejects_malformed_structured_response_and_typed_filter_mismatch(self):
        malformed_provider = FakeProvider('{"source_id":')
        malformed_gateway = AIGateway(
            {"ollama": malformed_provider},
            settings_provider=lambda: RuntimeConfig(ai_model="local-test-model"),
        )
        with self.assertRaises(AIResponseValidationError):
            AIAnalysisPlanner(malformed_gateway).propose(
                self.preparation,
                "Analiza esto",
            )

        invalid_filter = {
            "column_id": "column_0002",
            "operator": "contains",
            "value": "100",
        }
        planner, _ = self.make_planner(plan_payload(filters=[invalid_filter]))
        with self.assertRaises(AIResponseValidationError):
            planner.propose(self.preparation, "Filtra importes")

    def test_proposed_future_capabilities_are_never_executable(self):
        payload = plan_payload(
            selected_column_ids=["column_0001", "column_0002", "column_0003"],
            periods=[
                {
                    "column_id": "column_0003",
                    "granularity": "month",
                    "start_date": "2026-01-01",
                    "end_date": "2026-12-31",
                }
            ],
            comparisons=[
                {
                    "kind": "period_over_period",
                    "dimension_id": None,
                    "date_column_id": "column_0003",
                    "baseline_start_date": "2025-01-01",
                    "baseline_end_date": "2025-12-31",
                    "comparison_start_date": "2026-01-01",
                    "comparison_end_date": "2026-12-31",
                }
            ],
            visualizations=[
                {
                    "kind": "line_chart",
                    "dimension_ids": ["column_0001"],
                    "indicator_names": ["total_amount"],
                }
            ],
        )
        planner, _ = self.make_planner(payload)

        plan = planner.propose(self.preparation, "Compara meses con tendencia")

        self.assertFalse(plan.is_executable)
        self.assertIn("periods.grouping", plan.blocking_capabilities)
        self.assertIn("comparisons.temporal", plan.blocking_capabilities)
        self.assertIn("visualizations.charts", plan.blocking_capabilities)
        with self.assertRaises(AnalysisPlanNotExecutableError):
            plan.to_analysis_request()

    def test_temporal_comparisons_require_complete_ordered_date_ranges(self):
        incomplete = {
            "kind": "period_over_period",
            "dimension_id": None,
            "date_column_id": "column_0003",
            "baseline_start_date": "2025-01-01",
            "baseline_end_date": None,
            "comparison_start_date": "2026-01-01",
            "comparison_end_date": "2026-12-31",
        }
        inverted = {
            **incomplete,
            "baseline_end_date": "2024-12-31",
        }

        for comparison in (incomplete, inverted):
            with self.subTest(comparison=comparison):
                planner, _ = self.make_planner(
                    plan_payload(
                        selected_column_ids=[
                            "column_0001",
                            "column_0002",
                            "column_0003",
                        ],
                        comparisons=[comparison],
                    )
                )
                with self.assertRaises(AIResponseValidationError):
                    planner.propose(self.preparation, "Compara períodos")

    def test_clarification_questions_block_plan_approval(self):
        planner, _ = self.make_planner(
            plan_payload(clarification_questions=["¿Qué período deseas analizar?"])
        )

        plan = planner.propose(self.preparation, "Analiza las ventas recientes")

        self.assertFalse(plan.is_executable)
        self.assertEqual(
            plan.clarification_questions,
            ("¿Qué período deseas analizar?",),
        )

    def test_catalog_declares_execution_and_independent_audit_availability(self):
        aggregation = get_analysis_capability("indicators.aggregation")
        period = get_analysis_capability("periods.grouping")
        charts = get_analysis_capability("visualizations.charts")
        report = get_analysis_capability("reports.fixed_structure")

        self.assertEqual(aggregation.status, AnalysisCapabilityStatus.AVAILABLE)
        self.assertTrue(aggregation.independently_audited)
        self.assertEqual(period.status, AnalysisCapabilityStatus.PLANNED)
        self.assertFalse(period.independently_audited)
        self.assertEqual(charts.status, AnalysisCapabilityStatus.PLANNED)
        self.assertEqual(report.status, AnalysisCapabilityStatus.AVAILABLE)
        self.assertFalse(report.independently_audited)

    def test_external_authorization_failure_does_not_dispatch_plan_data(self):
        payload = json.dumps(plan_payload())
        provider = FakeProvider(payload)
        provider.provider_id = "external-test"
        provider.is_local = False
        gateway = AIGateway(
            {"external-test": provider},
            settings_provider=lambda: RuntimeConfig(
                ai_provider_id="external-test",
                ai_model="remote-model",
                external_ai_enabled=True,
            ),
        )
        planner = AIAnalysisPlanner(gateway)

        with self.assertRaises(AIExternalAuthorizationError):
            planner.propose(self.preparation, "Total por estado")

        self.assertEqual(provider.calls, [])


if __name__ == "__main__":
    unittest.main()
