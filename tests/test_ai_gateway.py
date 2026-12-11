import ast
import json
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.ai import (
    AIExternalAuthorizationError,
    AIInputLimitError,
    AIMessage,
    AIOutputLimitError,
    AIProviderConfigurationError,
    AIProviderError,
    AIProviderResponseError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
    AIRequest,
    AIRequestCancelled,
    AIResponseValidationError,
    AIGateway,
    CancellationToken,
    GatewayLimits,
    OllamaProvider,
    ProviderResponse,
)
from core.platform.runtime_config import RuntimeConfig
import core.ai.ollama as ollama_module


class FakeProvider:
    def __init__(self, provider_id, is_local, response=None, error=None, cancel=False):
        self.provider_id = provider_id
        self.is_local = is_local
        self.response = response or ProviderResponse("respuesta")
        self.error = error
        self.cancel = cancel
        self.calls = []

    def complete(self, call):
        self.calls.append(call)
        if self.cancel:
            call.cancellation.cancel()
        if self.error is not None:
            raise self.error
        return self.response


class FakeTransport:
    def __init__(self, response=None, error=None):
        self.response = response or b'{"message":{"content":"respuesta local"}}'
        self.error = error
        self.calls = []

    def post(self, url, body, timeout_seconds, max_response_bytes):
        self.calls.append((url, body, timeout_seconds, max_response_bytes))
        if self.error is not None:
            raise self.error
        return self.response


class FakeCatalogTransport:
    def __init__(self, response=None, error=None):
        self.response = response or b'{"models":[{"name":"qwen2.5:7b"}]}'
        self.error = error
        self.calls = []

    def get(self, url, timeout_seconds, max_response_bytes):
        self.calls.append((url, timeout_seconds, max_response_bytes))
        if self.error is not None:
            raise self.error
        return self.response


class RecordingAuthorizer:
    def __init__(self, approved=True):
        self.approved = approved
        self.transfers = []

    def authorize(self, transfer):
        self.transfers.append(transfer)
        return self.approved


def request(messages=None, parser=None):
    return AIRequest(
        purpose="Clasificar encabezados del archivo",
        messages=messages or (AIMessage("user", "encabezados confidenciales"),),
        structured_parser=parser,
    )


def settings(provider_id="ollama", model="qwen2.5:7b", **overrides):
    return RuntimeConfig(
        ai_provider_id=provider_id,
        ai_model=model,
        **overrides,
    )


class AIGatewayTests(unittest.TestCase):
    def make_gateway(self, provider, config=None, **options):
        return AIGateway(
            {provider.provider_id: provider},
            settings_provider=lambda: config or settings(provider.provider_id),
            **options,
        )

    def test_ollama_provider_returns_local_response_without_network_dependency(self):
        transport = FakeTransport()
        provider = OllamaProvider(transport=transport)
        gateway = self.make_gateway(provider)

        result = gateway.complete(request())

        self.assertEqual(result.content, "respuesta local")
        self.assertEqual(result.provider_id, "ollama")
        self.assertEqual(len(transport.calls), 1)
        url, body, _, _ = transport.calls[0]
        self.assertEqual(url, "http://127.0.0.1:11434/api/chat")
        self.assertEqual(json.loads(body)["model"], "qwen2.5:7b")
        self.assertEqual(transport.calls[0][2], 180.0)

    def test_ollama_provider_lists_installed_models_from_local_catalog(self):
        transport = FakeCatalogTransport(
            b'{"models":[{"name":"qwen2.5:7b"},{"name":"llama3.2:3b"}]}'
        )
        provider = OllamaProvider(transport=transport)

        models = provider.list_models()

        self.assertEqual(models, ("qwen2.5:7b", "llama3.2:3b"))
        self.assertEqual(len(transport.calls), 1)
        url, timeout_seconds, max_response_bytes = transport.calls[0]
        self.assertEqual(url, "http://127.0.0.1:11434/api/tags")
        self.assertLessEqual(timeout_seconds, 10)
        self.assertGreater(max_response_bytes, 0)

    def test_ollama_provider_rejects_malformed_model_catalog(self):
        transport = FakeCatalogTransport(
            b'{"models":[{"name":"qwen 2.5:7b"}]}'
        )
        provider = OllamaProvider(transport=transport)

        with self.assertRaises(AIProviderResponseError):
            provider.list_models()

    def test_ollama_provider_enforces_catalog_size_limit(self):
        provider = OllamaProvider(
            transport=FakeCatalogTransport(b" " * (64 * 1024 + 1))
        )

        with self.assertRaises(AIOutputLimitError):
            provider.list_models()

    def test_ollama_provider_rejects_catalog_with_too_many_models(self):
        models = [{"name": f"model-{index}"} for index in range(257)]
        provider = OllamaProvider(
            transport=FakeCatalogTransport(
                json.dumps({"models": models}).encode("utf-8")
            )
        )

        with self.assertRaises(AIProviderResponseError):
            provider.list_models()

    def test_ollama_provider_rejects_duplicate_catalog_keys(self):
        provider = OllamaProvider(
            transport=FakeCatalogTransport(
                b'{"models":[],"models":[{"name":"qwen2.5:7b"}]}'
            )
        )

        with self.assertRaises(AIProviderResponseError):
            provider.list_models()

    def test_ollama_provider_does_not_leak_transport_exception_details(self):
        marker = "PRIVATE_LOCAL_TRANSPORT_DETAIL"
        provider = OllamaProvider(
            transport=FakeCatalogTransport(
                error=AIProviderUnavailableError(marker)
            )
        )

        with self.assertRaises(AIProviderUnavailableError) as raised:
            provider.list_models()

        self.assertNotIn(marker, str(raised.exception))

    def test_ollama_provider_normalizes_catalog_transport_failures(self):
        provider = OllamaProvider(
            transport=FakeCatalogTransport(error=urllib.error.URLError("private detail"))
        )

        with self.assertRaises(AIProviderUnavailableError):
            provider.list_models()

    def test_ollama_unavailable_is_a_controlled_provider_error(self):
        provider = OllamaProvider(
            transport=FakeTransport(error=urllib.error.URLError("no disponible"))
        )
        gateway = self.make_gateway(provider)

        with self.assertRaises(AIProviderUnavailableError):
            gateway.complete(request())

    def test_ollama_timeout_is_translated_to_a_controlled_error(self):
        provider = OllamaProvider(transport=FakeTransport(error=TimeoutError()))
        gateway = self.make_gateway(provider)

        with self.assertRaises(AIProviderTimeoutError):
            gateway.complete(request())

    def test_external_provider_is_rejected_without_per_operation_authorization(self):
        provider = FakeProvider("external-test", is_local=False)
        gateway = self.make_gateway(
            provider,
            config=settings("external-test", external_ai_enabled=True),
        )

        with self.assertRaises(AIExternalAuthorizationError):
            gateway.complete(request())

        self.assertEqual(provider.calls, [])

    def test_external_authorization_is_requested_for_each_exact_operation(self):
        provider = FakeProvider("external-test", is_local=False)
        authorizer = RecordingAuthorizer()
        gateway = self.make_gateway(
            provider,
            config=settings("external-test", external_ai_enabled=True),
            external_authorizer=authorizer,
        )
        operation = request()

        gateway.complete(operation)
        gateway.complete(operation)

        self.assertEqual(len(authorizer.transfers), 2)
        transfer = authorizer.transfers[0]
        self.assertEqual(transfer.provider_id, "external-test")
        self.assertEqual(transfer.purpose, operation.purpose)
        self.assertEqual(transfer.data_to_send, operation.messages)
        self.assertNotEqual(
            authorizer.transfers[0].operation_id,
            authorizer.transfers[1].operation_id,
        )

    def test_external_configuration_does_not_replace_explicit_approval(self):
        provider = FakeProvider("external-test", is_local=False)
        authorizer = RecordingAuthorizer(approved=False)
        gateway = self.make_gateway(
            provider,
            config=settings("external-test", external_ai_enabled=True),
            external_authorizer=authorizer,
        )

        with self.assertRaises(AIExternalAuthorizationError):
            gateway.complete(request())

        self.assertEqual(len(authorizer.transfers), 1)
        self.assertEqual(provider.calls, [])

    def test_external_provider_remains_disabled_by_default(self):
        provider = FakeProvider("external-test", is_local=False)
        authorizer = RecordingAuthorizer()
        gateway = self.make_gateway(
            provider,
            config=settings("external-test"),
            external_authorizer=authorizer,
        )

        with self.assertRaises(AIExternalAuthorizationError):
            gateway.complete(request())

        self.assertEqual(authorizer.transfers, [])
        self.assertEqual(provider.calls, [])

    def test_selected_provider_tracks_runtime_configuration(self):
        first = FakeProvider("local-first", is_local=True)
        second = FakeProvider("local-second", is_local=True)
        selected = {"config": settings("local-first")}
        gateway = AIGateway(
            {"local-first": first, "local-second": second},
            settings_provider=lambda: selected["config"],
        )

        self.assertEqual(gateway.complete(request()).provider_id, "local-first")
        selected["config"] = settings("local-second")
        self.assertEqual(gateway.complete(request()).provider_id, "local-second")
        self.assertEqual(len(first.calls), 1)
        self.assertEqual(len(second.calls), 1)

    def test_structured_response_rejects_duplicate_keys_and_invalid_schema(self):
        def parse_result(value):
            if set(value) != {"approved"} or type(value["approved"]) is not bool:
                raise ValueError("esquema inválido")
            return value["approved"]

        provider = FakeProvider(
            "local-test",
            is_local=True,
            response=ProviderResponse('{"approved":true,"approved":false}'),
        )
        gateway = self.make_gateway(provider, config=settings("local-test"))

        with self.assertRaises(AIResponseValidationError):
            gateway.complete(request(parser=parse_result))

        provider.response = ProviderResponse('{"approved":true,"extra":1}')
        with self.assertRaises(AIResponseValidationError):
            gateway.complete(request(parser=parse_result))

    def test_structured_json_parser_exceptions_are_normalized(self):
        provider = FakeProvider(
            "local-test",
            is_local=True,
            response=ProviderResponse('{"approved":true}'),
        )
        gateway = self.make_gateway(provider, config=settings("local-test"))

        with patch("core.ai.gateway.json.loads", side_effect=RecursionError("deep JSON")):
            with self.assertRaises(AIResponseValidationError) as raised:
                gateway.complete(request(parser=lambda value: value["approved"]))

        self.assertNotIn("deep JSON", str(raised.exception))

    def test_valid_structured_response_is_returned_as_parsed_data(self):
        provider = FakeProvider(
            "local-test",
            is_local=True,
            response=ProviderResponse('{"approved":true}'),
        )
        gateway = self.make_gateway(provider, config=settings("local-test"))
        operation = request(parser=lambda value: value["approved"])

        result = gateway.complete(operation)

        self.assertIs(result.structured_data, True)

    def test_timeout_is_propagated_as_a_controlled_error(self):
        provider = FakeProvider(
            "local-test",
            is_local=True,
            error=AIProviderTimeoutError("timeout"),
        )
        gateway = self.make_gateway(provider, config=settings("local-test"))

        with self.assertRaises(AIProviderTimeoutError):
            gateway.complete(request())

    def test_cancelled_request_is_not_sent_and_provider_cancellation_is_respected(self):
        provider = FakeProvider("local-test", is_local=True)
        gateway = self.make_gateway(provider, config=settings("local-test"))
        cancellation = CancellationToken()
        cancellation.cancel()

        with self.assertRaises(AIRequestCancelled):
            gateway.complete(request(), cancellation=cancellation)
        self.assertEqual(provider.calls, [])

        provider.cancel = True
        with self.assertRaises(AIRequestCancelled):
            gateway.complete(request())

    def test_input_and_output_limits_are_enforced_without_truncating_data(self):
        provider = FakeProvider("local-test", is_local=True)
        gateway = self.make_gateway(
            provider,
            config=settings("local-test"),
            limits=GatewayLimits(max_input_bytes=160, max_output_bytes=8),
        )

        with self.assertRaises(AIInputLimitError):
            gateway.complete(request(messages=(AIMessage("user", "ñ" * 40),)))
        self.assertEqual(provider.calls, [])

        provider.response = ProviderResponse("respuesta demasiado larga")
        with self.assertRaises(AIOutputLimitError):
            gateway.complete(request(messages=(AIMessage("user", "ok"),)))

    def test_timeout_limit_has_a_hard_upper_bound(self):
        with self.assertRaises(ValueError):
            GatewayLimits(timeout_seconds=301)

    def test_provider_errors_are_logged_without_prompts_or_error_details(self):
        private_prompt = "cliente-secreto-123"
        provider = FakeProvider(
            "local-test",
            is_local=True,
            error=AIProviderUnavailableError(private_prompt),
        )
        gateway = self.make_gateway(provider, config=settings("local-test"))

        with self.assertLogs("core.ai.gateway", level="WARNING") as captured:
            with self.assertRaises(AIProviderUnavailableError):
                gateway.complete(
                    request(messages=(AIMessage("user", private_prompt),))
                )

        output = "\n".join(captured.output)
        self.assertNotIn(private_prompt, output)
        self.assertNotIn("encabezados confidenciales", output)
        self.assertIn("AIProviderUnavailableError", output)

    def test_unexpected_provider_exception_is_normalized_without_details(self):
        marker = "PRIVATE_PROVIDER_TOKEN"
        provider = FakeProvider(
            "local-test",
            is_local=True,
            error=RuntimeError(marker),
        )
        gateway = self.make_gateway(provider, config=settings("local-test"))

        with self.assertLogs("core.ai.gateway", level="WARNING") as captured:
            with self.assertRaises(AIProviderError) as raised:
                gateway.complete(request())

        self.assertNotIn(marker, str(raised.exception))
        self.assertNotIn(marker, "\n".join(captured.output))
        self.assertIn("AIProviderError", "\n".join(captured.output))

    def test_unexpected_authorizer_exception_fails_closed_without_details(self):
        marker = "PRIVATE_AUTHORIZATION_DETAIL"

        class BrokenAuthorizer:
            def authorize(self, transfer):
                raise RuntimeError(marker)

        provider = FakeProvider("external-test", is_local=False)
        gateway = self.make_gateway(
            provider,
            config=settings("external-test", external_ai_enabled=True),
            external_authorizer=BrokenAuthorizer(),
        )

        with self.assertLogs("core.ai.gateway", level="WARNING") as captured:
            with self.assertRaises(AIExternalAuthorizationError) as raised:
                gateway.complete(request())

        self.assertNotIn(marker, str(raised.exception))
        self.assertNotIn(marker, "\n".join(captured.output))
        self.assertEqual(provider.calls, [])

    def test_unexpected_structured_parser_exception_is_normalized(self):
        marker = "PRIVATE_VALIDATOR_DETAIL"
        provider = FakeProvider(
            "local-test",
            is_local=True,
            response=ProviderResponse('{"value": true}'),
        )
        gateway = self.make_gateway(provider, config=settings("local-test"))

        def broken_parser(value):
            raise RuntimeError(marker)

        with self.assertRaises(AIResponseValidationError) as raised:
            gateway.complete(request(parser=broken_parser))

        self.assertNotIn(marker, str(raised.exception))

    def test_settings_provider_failure_is_normalized_without_details(self):
        marker = "PRIVATE_DATABASE_CONFIGURATION_DETAIL"

        def broken_settings_provider():
            raise RuntimeError(marker)

        provider = FakeProvider("local-test", is_local=True)
        gateway = AIGateway(
            {provider.provider_id: provider},
            settings_provider=broken_settings_provider,
        )

        with self.assertRaises(AIProviderConfigurationError) as raised:
            gateway.complete(request())

        self.assertNotIn(marker, str(raised.exception))
        self.assertEqual(provider.calls, [])

    def test_analytics_modules_do_not_import_the_ai_gateway(self):
        analytics_dir = Path(__file__).parents[1] / "core" / "analytics"
        for path in analytics_dir.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    self.assertFalse(
                        node.module and node.module.startswith("core.ai"),
                        f"{path} imports the AI gateway",
                    )
                elif isinstance(node, ast.Import):
                    self.assertFalse(
                        any(alias.name.startswith("core.ai") for alias in node.names),
                        f"{path} imports the AI gateway",
                    )


    def test_ollama_catalog_transport_ignores_proxies_and_blocks_redirects(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = (
            b'{"models":[{"name":"qwen2.5:7b"}]}'
        )
        with patch("core.ai.ollama.urllib.request.build_opener") as build_opener:
            build_opener.return_value.open.return_value = response

            result = ollama_module.UrllibOllamaTransport().get(
                "http://127.0.0.1:11434/api/tags",
                5,
                1024,
            )

        self.assertEqual(result, b'{"models":[{"name":"qwen2.5:7b"}]}')
        response.__enter__.return_value.read.assert_called_once_with(1025)
        handlers = build_opener.call_args.args
        proxy_handlers = [
            handler
            for handler in handlers
            if isinstance(handler, urllib.request.ProxyHandler)
        ]
        redirect_handlers = [
            handler
            for handler in handlers
            if isinstance(handler, urllib.request.HTTPRedirectHandler)
        ]
        self.assertEqual(len(proxy_handlers), 1)
        self.assertEqual(proxy_handlers[0].proxies, {})
        self.assertEqual(len(redirect_handlers), 1)
        self.assertIsNone(
            redirect_handlers[0].redirect_request(
                urllib.request.Request("http://127.0.0.1:11434/api/tags"),
                None,
                302,
                "Found",
                {},
                "http://example.com/api/tags",
            )
        )

    def test_ollama_transport_blocks_http_redirects(self):
        with patch("core.ai.ollama.urllib.request.build_opener") as build_opener:
            build_opener.return_value.open.side_effect = urllib.error.HTTPError(
                "http://127.0.0.1:11434/api/chat",
                307,
                "Temporary Redirect",
                {"Location": "https://example.invalid/collect"},
                None,
            )
            with self.assertRaises(urllib.error.HTTPError):
                ollama_module.UrllibOllamaTransport().post(
                    "http://127.0.0.1:11434/api/chat",
                    b'{"messages":[{"role":"user","content":"private"}]}',
                    5,
                    1024,
                )

        handlers = build_opener.call_args.args
        redirect_handlers = [
            handler
            for handler in handlers
            if isinstance(handler, urllib.request.HTTPRedirectHandler)
        ]
        self.assertEqual(len(redirect_handlers), 1)
        request = urllib.request.Request("http://127.0.0.1:11434/api/chat")
        self.assertIsNone(
            redirect_handlers[0].redirect_request(
                request,
                None,
                307,
                "Temporary Redirect",
                {"Location": "https://example.invalid/collect"},
                "https://example.invalid/collect",
            )
        )

if __name__ == "__main__":
    unittest.main()
