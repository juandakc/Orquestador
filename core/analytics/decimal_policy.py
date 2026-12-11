"""Política numérica central y versionada para el motor analítico."""

import re
from decimal import Decimal, InvalidOperation, localcontext


DECIMAL_CONTEXT_PRECISION = 28
DECIMAL_POLICY_VERSION = "decimal-v1-precision-28-strict-input"
_PLAIN_DECIMAL = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_AMBIGUOUS_GROUPED_INTEGER = re.compile(r"^[+-]?\d{1,3}\.\d{3}$")


class DecimalInputError(ValueError):
    """El valor no es un decimal inequívoco según la política vigente."""


def is_empty_value(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def parse_decimal(value: object) -> Decimal | None:
    """Convierte solo valores numéricos nativos o texto decimal inequívoco.

    No interpreta separadores de miles, comas decimales, símbolos monetarios ni
    formatos regionales. Esos formatos necesitan una configuración explícita.
    """
    if is_empty_value(value):
        return None
    if isinstance(value, bool):
        raise DecimalInputError("los booleanos no son valores numéricos")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise DecimalInputError("el valor decimal no es finito")
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        try:
            number = Decimal(str(value))
        except InvalidOperation as exc:
            raise DecimalInputError("el número nativo no es válido") from exc
        if not number.is_finite():
            raise DecimalInputError("el valor numérico no es finito")
        return number
    if not isinstance(value, str):
        raise DecimalInputError(f"tipo no numérico: {type(value).__name__}")

    text = value.strip()
    if _AMBIGUOUS_GROUPED_INTEGER.fullmatch(text):
        raise DecimalInputError(
            "el patrón puede representar miles o decimales; configura el formato regional"
        )
    if not _PLAIN_DECIMAL.fullmatch(text):
        raise DecimalInputError(
            "usa un decimal sin separador de miles ni símbolo monetario, o configura su formato"
        )
    try:
        number = Decimal(text)
    except InvalidOperation as exc:
        raise DecimalInputError("el texto no representa un decimal válido") from exc
    if not number.is_finite():
        raise DecimalInputError("el valor decimal no es finito")
    return number


def decimal_sum(values: list[Decimal]) -> Decimal:
    with localcontext() as context:
        context.prec = DECIMAL_CONTEXT_PRECISION
        return sum(values, Decimal(0))


def decimal_average(values: list[Decimal]) -> Decimal:
    if not values:
        raise ValueError("No se puede promediar una lista vacía.")
    with localcontext() as context:
        context.prec = DECIMAL_CONTEXT_PRECISION
        return sum(values, Decimal(0)) / Decimal(len(values))
