"""Money helpers. All monetary arithmetic uses `Decimal` — never `float`.

DB columns are NUMERIC(12,2); JSON carries amounts as strings.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, PlainSerializer

TWO_PLACES = Decimal("0.01")
MAX_AMOUNT = Decimal("9999999999.99")  # fits NUMERIC(12,2)


def to_decimal(value: object) -> Decimal:
    """Convert str/int/Decimal to Decimal. Floats are rejected to prevent binary rounding errors.

    Raises ValueError (not TypeError) so Pydantic reports a 422 validation error.
    """
    if isinstance(value, bool | float):
        raise ValueError("Monetary values must be strings, integers or Decimal — not float/bool")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int | str):
        try:
            result = Decimal(str(value).strip())
        except InvalidOperation as exc:
            raise ValueError(f"Invalid monetary amount: {value!r}") from exc
    else:
        raise ValueError(f"Unsupported monetary value type: {type(value).__name__}")
    if not result.is_finite():
        raise ValueError("Monetary amount must be finite")
    return result


def quantize_money(value: Decimal) -> Decimal:
    """Round half-up to 2 decimal places (the business rounding rule)."""
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def percent_of(amount: Decimal, percent: Decimal) -> Decimal:
    """`percent`% of `amount`, rounded to paise."""
    return quantize_money(amount * percent / Decimal(100))


def _validate_amount(value: Decimal) -> Decimal:
    value = quantize_money(value)
    if abs(value) > MAX_AMOUNT:
        raise ValueError("Monetary amount out of range")
    return value


Money = Annotated[
    Decimal,
    BeforeValidator(to_decimal),
    AfterValidator(_validate_amount),
    PlainSerializer(lambda v: format(v, "f"), return_type=str, when_used="json"),
]
"""Pydantic type for money fields: accepts strings/ints, rejects floats, serialises as string."""
