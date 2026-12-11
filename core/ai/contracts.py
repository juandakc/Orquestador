"""Modelos tipados y contratos independientes de proveedores concretos."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from threading import Event
from typing import Generic, Literal, Protocol, TypeVar

from .errors import AIRequestCancelled


T = TypeVar("T")
StructuredOutputParser = Callable[[dict[str, object]], T]


@dataclass(frozen=True)
class AIMessage:
    role: Literal["system", "user", "assistant"]
    content: str

    def __post_init__(self) -> None:
        if not isinstance(self.role, str) or self.role not in {
            "system",
            "user",
            "assistant",
        }:
            raise ValueError("El rol del mensaje no está permitido.")
        if not isinstance(self.content, str) or not self.content:
            raise ValueError("El contenido del mensaje debe ser texto no vacío.")
        try:
            self.content.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ValueError("El contenido del mensaje no es texto UTF-8 válido.") from exc


@dataclass(frozen=True)
class AIRequest(Generic[T]):
    purpose: str
    messages: tuple[AIMessage, ...]
    structured_parser: StructuredOutputParser[T] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.purpose, str) or not self.purpose.strip() or len(self.purpose) > 120:
            raise ValueError("La finalidad debe contener entre 1 y 120 caracteres.")
        try:
            self.purpose.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ValueError("La finalidad no es texto UTF-8 válido.") from exc
        if not isinstance(self.messages, tuple) or not self.messages:
            raise ValueError("La solicitud debe contener al menos un mensaje.")
        if any(not isinstance(message, AIMessage) for message in self.messages):
            raise TypeError("Todos los mensajes deben ser instancias de AIMessage.")
        if self.structured_parser is not None and not callable(self.structured_parser):
            raise TypeError("El validador de respuesta estructurada debe ser invocable.")


class CancellationToken:
    """Cancelación cooperativa compartida entre el Gateway y el proveedor."""

    def __init__(self) -> None:
        self._event = Event()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise AIRequestCancelled("La operación fue cancelada.")


@dataclass(frozen=True)
class GatewayLimits:
    max_input_bytes: int = 128 * 1024
    max_output_bytes: int = 64 * 1024
    timeout_seconds: float = 180.0

    def __post_init__(self) -> None:
        for field_name in ("max_input_bytes", "max_output_bytes"):
            value = getattr(self, field_name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{field_name} debe ser un entero positivo.")
        if (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(self.timeout_seconds, (int, float))
            or not 0 < self.timeout_seconds <= 300
        ):
            raise ValueError("El timeout debe estar entre 0 y 300 segundos.")


@dataclass(frozen=True)
class ProviderCall:
    purpose: str
    messages: tuple[AIMessage, ...]
    model: str
    timeout_seconds: float
    max_input_bytes: int
    max_response_bytes: int
    json_mode: bool
    cancellation: CancellationToken


@dataclass(frozen=True)
class ProviderResponse:
    content: str


@dataclass(frozen=True)
class AIResponse(Generic[T]):
    operation_id: str
    provider_id: str
    model: str
    content: str
    structured_data: T | None = None


@dataclass(frozen=True)
class ExternalTransfer:
    """Descripción exacta que debe revisar la persona antes de autorizar un envío."""

    operation_id: str
    provider_id: str
    purpose: str
    model: str
    data_to_send: tuple[AIMessage, ...]
    payload_sha256: str


class AISettings(Protocol):
    ai_provider_id: str
    ai_model: str
    local_ai_enabled: bool
    external_ai_enabled: bool


class AIProvider(Protocol):
    provider_id: str
    is_local: bool

    def complete(self, call: ProviderCall) -> ProviderResponse:
        """Genera una respuesta usando únicamente los mensajes proporcionados."""


class ExternalAuthorizer(Protocol):
    def authorize(self, transfer: ExternalTransfer) -> bool:
        """Solicita aprobación humana para esta operación específica."""
