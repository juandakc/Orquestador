"""Adaptador local de Ollama con límites y errores sin datos sensibles."""

from __future__ import annotations

import json
import re
import socket
import urllib.error
import urllib.request
from typing import Protocol

from .contracts import ProviderCall, ProviderResponse
from .errors import (
    AIInputLimitError,
    AIOutputLimitError,
    AIProviderConfigurationError,
    AIProviderError,
    AIProviderResponseError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
)


OLLAMA_CHAT_URL = "http://127.0.0.1:11434/api/chat"
OLLAMA_TAGS_URL = "http://127.0.0.1:11434/api/tags"
_MAX_MODEL_CATALOG_BYTES = 64 * 1024
_MAX_MODEL_CATALOG_ENTRIES = 256
_MODEL_CATALOG_TIMEOUT_SECONDS = 5.0
OLLAMA_MODEL_NAME_PATTERN = r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}"
_MODEL_PATTERN = re.compile(rf"{OLLAMA_MODEL_NAME_PATTERN}\Z")
_MAX_RESPONSE_ENVELOPE_BYTES = 8192


def _objeto_sin_claves_duplicadas(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("La respuesta repite una clave JSON.")
        result[key] = value
    return result


def _rechazar_valor_no_finito(value):
    raise ValueError(f"Valor JSON no permitido: {value}")


class OllamaTransport(Protocol):
    def get(
        self,
        url: str,
        timeout_seconds: float,
        max_response_bytes: int,
    ) -> bytes:
        """Consulta el catálogo local sin enviar contenido del usuario."""

    def post(
        self,
        url: str,
        body: bytes,
        timeout_seconds: float,
        max_response_bytes: int,
    ) -> bytes:
        """Envía una solicitud HTTP con límites estrictos de tiempo y tamaño."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Impide que el endpoint local redirija solicitudes con datos del usuario."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class UrllibOllamaTransport:
    """Transporte HTTP local que ignora proxies del entorno."""

    def get(
        self,
        url: str,
        timeout_seconds: float,
        max_response_bytes: int,
    ) -> bytes:
        request = urllib.request.Request(url, method="GET")
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            _NoRedirectHandler(),
        )
        with opener.open(request, timeout=timeout_seconds) as response:
            payload = response.read(max_response_bytes + 1)
        if len(payload) > max_response_bytes:
            raise AIOutputLimitError("El catálogo de modelos excede el límite permitido.")
        return payload

    def post(
        self,
        url: str,
        body: bytes,
        timeout_seconds: float,
        max_response_bytes: int,
    ) -> bytes:
        request = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            _NoRedirectHandler(),
        )
        with opener.open(request, timeout=timeout_seconds) as response:
            payload = response.read(max_response_bytes + 1)
        if len(payload) > max_response_bytes:
            raise AIOutputLimitError("La respuesta excede el límite de transporte.")
        return payload


class OllamaProvider:
    provider_id = "ollama"
    is_local = True

    def __init__(self, transport: OllamaTransport | None = None) -> None:
        self._transport = transport or UrllibOllamaTransport()

    def list_models(self) -> tuple[str, ...]:
        """Devuelve nombres validados de modelos instalados en Ollama local."""
        try:
            response_body = self._transport.get(
                OLLAMA_TAGS_URL,
                _MODEL_CATALOG_TIMEOUT_SECONDS,
                _MAX_MODEL_CATALOG_BYTES,
            )
        except AIOutputLimitError:
            raise AIOutputLimitError(
                "El catálogo de modelos excede el límite permitido."
            ) from None
        except AIProviderError:
            raise AIProviderUnavailableError(
                "Ollama no está disponible en este equipo."
            ) from None
        except (TimeoutError, socket.timeout):
            raise AIProviderTimeoutError(
                "Ollama no respondió al consultar los modelos locales."
            ) from None
        except urllib.error.HTTPError:
            raise AIProviderError(
                "Ollama rechazó la consulta del catálogo local."
            ) from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise AIProviderTimeoutError(
                    "Ollama no respondió al consultar los modelos locales."
                ) from None
            raise AIProviderUnavailableError(
                "Ollama no está disponible en este equipo."
            ) from None
        except OSError:
            raise AIProviderUnavailableError(
                "Ollama no está disponible en este equipo."
            ) from None
        except Exception:
            raise AIProviderUnavailableError(
                "Ollama no está disponible en este equipo."
            ) from None

        if not isinstance(response_body, bytes):
            raise AIProviderResponseError("Ollama devolvió un catálogo inválido.")
        if len(response_body) > _MAX_MODEL_CATALOG_BYTES:
            raise AIOutputLimitError("El catálogo de modelos excede el límite permitido.")

        try:
            response = json.loads(
                response_body.decode("utf-8"),
                object_pairs_hook=_objeto_sin_claves_duplicadas,
                parse_constant=_rechazar_valor_no_finito,
            )
            models = response["models"]
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
            KeyError,
            TypeError,
            ValueError,
            RecursionError,
        ):
            raise AIProviderResponseError("Ollama devolvió un catálogo inválido.") from None

        if not isinstance(models, list) or len(models) > _MAX_MODEL_CATALOG_ENTRIES:
            raise AIProviderResponseError(
                "El catálogo de modelos no cumple el formato esperado."
            )

        names = []
        seen = set()
        for model in models:
            if not isinstance(model, dict):
                raise AIProviderResponseError(
                    "El catálogo contiene una entrada inválida."
                )
            name = model.get("name")
            if not isinstance(name, str) or not _MODEL_PATTERN.fullmatch(name):
                raise AIProviderResponseError(
                    "El catálogo contiene un identificador de modelo inválido."
                )
            if name not in seen:
                names.append(name)
                seen.add(name)
        return tuple(names)

    def complete(self, call: ProviderCall) -> ProviderResponse:
        call.cancellation.raise_if_cancelled()
        if not _MODEL_PATTERN.fullmatch(call.model):
            raise AIProviderConfigurationError(
                "Selecciona un identificador de modelo local válido."
            )

        payload = {
            "model": call.model,
            "messages": [
                {"role": message.role, "content": message.content}
                for message in call.messages
            ],
            "stream": False,
            "options": {"temperature": 0},
        }
        if call.json_mode:
            payload["format"] = "json"
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(body) > call.max_input_bytes:
            raise AIInputLimitError("La solicitud supera el límite de entrada.")

        try:
            response_body = self._transport.post(
                OLLAMA_CHAT_URL,
                body,
                call.timeout_seconds,
                call.max_response_bytes + _MAX_RESPONSE_ENVELOPE_BYTES,
            )
        except AIProviderError:
            raise
        except (TimeoutError, socket.timeout):
            raise AIProviderTimeoutError("Ollama no respondió dentro del tiempo permitido.") from None
        except urllib.error.HTTPError:
            raise AIProviderError("Ollama rechazó la solicitud.") from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise AIProviderTimeoutError(
                    "Ollama no respondió dentro del tiempo permitido."
                ) from None
            raise AIProviderUnavailableError("Ollama no está disponible en este equipo.") from None
        except OSError:
            raise AIProviderUnavailableError("Ollama no está disponible en este equipo.") from None

        call.cancellation.raise_if_cancelled()
        if not isinstance(response_body, bytes):
            raise AIProviderResponseError("Ollama devolvió una respuesta inválida.")
        if len(response_body) > call.max_response_bytes + _MAX_RESPONSE_ENVELOPE_BYTES:
            raise AIOutputLimitError("La respuesta excede el límite de transporte.")

        try:
            response = json.loads(
                response_body.decode("utf-8"),
                object_pairs_hook=lambda pairs: _objeto_sin_claves_duplicadas(pairs),
                parse_constant=_rechazar_valor_no_finito,
            )
            content = response["message"]["content"]
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError, RecursionError):
            raise AIProviderResponseError("Ollama devolvió una respuesta inválida.") from None
        if not isinstance(content, str):
            raise AIProviderResponseError("Ollama devolvió una respuesta inválida.")
        try:
            output_size = len(content.encode("utf-8"))
        except UnicodeEncodeError:
            raise AIProviderResponseError("Ollama devolvió texto no válido.") from None
        if output_size > call.max_response_bytes:
            raise AIOutputLimitError("La respuesta excede el límite de salida.")
        return ProviderResponse(content)
