"""Servicio central de IA; los resultados del modelo se validan y no se ejecutan."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from collections.abc import Callable, Mapping
from typing import TypeVar

from .contracts import (
    AIProvider,
    AIRequest,
    AIResponse,
    AISettings,
    CancellationToken,
    ExternalAuthorizer,
    ExternalTransfer,
    GatewayLimits,
    ProviderCall,
    ProviderResponse,
)
from .errors import (
    AIExternalAuthorizationError,
    AIGatewayError,
    AIInputLimitError,
    AIOutputLimitError,
    AIProviderConfigurationError,
    AIProviderError,
    AIProviderDisabledError,
    AIProviderNotFoundError,
    AIProviderResponseError,
    AIResponseValidationError,
)


T = TypeVar("T")
_PROVIDER_ID_PATTERN = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")
_LOGGER = logging.getLogger(__name__)


class AIGateway:
    """Resuelve proveedores desde configuración y autoriza cada transferencia externa."""

    def __init__(
        self,
        providers: Mapping[str, AIProvider],
        *,
        settings_provider: Callable[[], AISettings],
        external_authorizer: ExternalAuthorizer | None = None,
        limits: GatewayLimits | None = None,
    ) -> None:
        if not providers:
            raise ValueError("El Gateway requiere al menos un proveedor registrado.")
        registered: dict[str, AIProvider] = {}
        for provider_id, provider in providers.items():
            if not isinstance(provider_id, str) or not _PROVIDER_ID_PATTERN.fullmatch(provider_id):
                raise ValueError("El identificador del proveedor no es válido.")
            if provider.provider_id != provider_id:
                raise ValueError("La clave del registro debe coincidir con el proveedor.")
            if type(provider.is_local) is not bool:
                raise TypeError("El proveedor debe declarar si es local.")
            if not callable(provider.complete):
                raise TypeError("El proveedor debe implementar complete.")
            registered[provider_id] = provider
        if not callable(settings_provider):
            raise TypeError("settings_provider debe ser invocable.")
        if external_authorizer is not None and not callable(external_authorizer.authorize):
            raise TypeError("external_authorizer debe implementar authorize.")
        self._providers = registered
        self._settings_provider = settings_provider
        self._external_authorizer = external_authorizer
        self._limits = limits or GatewayLimits()

    def complete(
        self,
        request: AIRequest[T],
        *,
        cancellation: CancellationToken | None = None,
    ) -> AIResponse[T]:
        if not isinstance(request, AIRequest):
            raise TypeError("complete requiere una instancia de AIRequest.")
        token = cancellation or CancellationToken()
        operation_id = uuid.uuid4().hex
        try:
            settings = self._settings_provider()
            provider_id = settings.ai_provider_id
            local_ai_enabled = settings.local_ai_enabled
            external_ai_enabled = settings.external_ai_enabled
            model = settings.ai_model
        except Exception:
            raise AIProviderConfigurationError(
                "No se pudo cargar la configuración de IA."
            ) from None
        if (
            not isinstance(provider_id, str)
            or type(local_ai_enabled) is not bool
            or type(external_ai_enabled) is not bool
            or not isinstance(model, str)
        ):
            raise AIProviderConfigurationError(
                "La configuración de IA no cumple el formato esperado."
            )
        provider = self._providers.get(provider_id)
        if provider is None:
            raise AIProviderNotFoundError("El proveedor configurado no está disponible.")

        try:
            if provider.is_local:
                if not local_ai_enabled:
                    raise AIProviderDisabledError("La IA local está deshabilitada.")
            elif not external_ai_enabled:
                raise AIExternalAuthorizationError(
                    "La IA externa está deshabilitada en la configuración."
                )

            if not model:
                raise AIProviderConfigurationError(
                    "Selecciona un modelo en la configuración de IA."
                )
            input_payload = self._serialize_input(request, model)
            if len(input_payload) > self._limits.max_input_bytes:
                raise AIInputLimitError("La solicitud supera el límite de entrada.")

            token.raise_if_cancelled()
            if not provider.is_local:
                self._authorize_external(
                    operation_id,
                    provider_id,
                    request,
                    model,
                )
                token.raise_if_cancelled()

            try:
                result = provider.complete(
                    ProviderCall(
                        purpose=request.purpose,
                        messages=request.messages,
                        model=model,
                        timeout_seconds=self._limits.timeout_seconds,
                        max_input_bytes=self._limits.max_input_bytes,
                        max_response_bytes=self._limits.max_output_bytes,
                        json_mode=request.structured_parser is not None,
                        cancellation=token,
                    )
                )
            except AIGatewayError:
                raise
            except Exception:
                raise AIProviderError(
                    "El proveedor no pudo completar la solicitud."
                ) from None
            token.raise_if_cancelled()
            if not isinstance(result, ProviderResponse) or not isinstance(result.content, str):
                raise AIProviderResponseError("El proveedor devolvió una respuesta inválida.")
            try:
                output_size = len(result.content.encode("utf-8"))
            except UnicodeEncodeError:
                raise AIProviderResponseError("El proveedor devolvió texto no válido.") from None
            if output_size > self._limits.max_output_bytes:
                raise AIOutputLimitError("La respuesta supera el límite de salida.")

            structured_data = None
            if request.structured_parser is not None:
                structured_data = self._parse_structured(
                    result.content,
                    request.structured_parser,
                )

            _LOGGER.info(
                "AI operation completed operation_id=%s provider_id=%s",
                operation_id,
                provider_id,
            )
            return AIResponse(
                operation_id=operation_id,
                provider_id=provider_id,
                model=model,
                content=result.content,
                structured_data=structured_data,
            )
        except AIGatewayError as exc:
            _LOGGER.warning(
                "AI operation failed operation_id=%s provider_id=%s error_type=%s",
                operation_id,
                provider_id,
                type(exc).__name__,
            )
            raise

    def _authorize_external(
        self,
        operation_id: str,
        provider_id: str,
        request: AIRequest[T],
        model: str,
    ) -> None:
        if self._external_authorizer is None:
            raise AIExternalAuthorizationError(
                "Esta operación requiere aprobación explícita para la transferencia."
            )
        transfer_payload = self._serialize_messages(request, model)
        transfer = ExternalTransfer(
            operation_id=operation_id,
            provider_id=provider_id,
            purpose=request.purpose,
            model=model,
            data_to_send=request.messages,
            payload_sha256=hashlib.sha256(transfer_payload).hexdigest(),
        )
        try:
            approved = self._external_authorizer.authorize(transfer)
        except Exception:
            raise AIExternalAuthorizationError(
                "No se pudo validar la autorización de esta transferencia."
            ) from None
        if type(approved) is not bool or not approved:
            raise AIExternalAuthorizationError(
                "La transferencia externa no fue autorizada para esta operación."
            )

    @staticmethod
    def _serialize_messages(request: AIRequest[T], model: str) -> bytes:
        payload = {
            "model": model,
            "messages": [
                {"role": message.role, "content": message.content}
                for message in request.messages
            ],
        }
        try:
            return json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        except (TypeError, UnicodeEncodeError):
            raise AIProviderConfigurationError("La solicitud contiene datos no válidos.") from None

    @classmethod
    def _serialize_input(cls, request: AIRequest[T], model: str) -> bytes:
        messages = cls._serialize_messages(request, model)
        purpose = request.purpose.encode("utf-8")
        return purpose + b"\n" + messages

    @staticmethod
    def _parse_structured(content: str, parser: Callable[[dict[str, object]], T]) -> T:
        def object_without_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
            result: dict[str, object] = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("La respuesta repite una clave JSON.")
                result[key] = value
            return result

        def reject_non_finite(value: str) -> None:
            raise ValueError(f"El valor JSON {value} no está permitido.")

        try:
            parsed = json.loads(
                content,
                object_pairs_hook=object_without_duplicate_keys,
                parse_constant=reject_non_finite,
            )
        except (json.JSONDecodeError, ValueError):
            raise AIResponseValidationError(
                "La respuesta estructurada no contiene JSON válido."
            ) from None
        if not isinstance(parsed, dict):
            raise AIResponseValidationError(
                "La respuesta estructurada debe ser un objeto JSON."
            )
        try:
            return parser(parsed)
        except Exception:
            raise AIResponseValidationError(
                "La respuesta estructurada no cumple el esquema solicitado."
            ) from None
