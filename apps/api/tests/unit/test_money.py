from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import BaseModel, ValidationError

from app.core.money import Money, percent_of, quantize_money, to_decimal


class Priced(BaseModel):
    amount: Money


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal("2.345"), Decimal("2.35")),  # half-up, not banker's rounding
        (Decimal("2.344"), Decimal("2.34")),
        (Decimal("-2.345"), Decimal("-2.35")),
        (Decimal("10"), Decimal("10.00")),
    ],
)
def test_quantize_money_rounds_half_up(value: Decimal, expected: Decimal) -> None:
    assert quantize_money(value) == expected


def test_percent_of() -> None:
    assert percent_of(Decimal("185000.00"), Decimal("5")) == Decimal("9250.00")
    assert percent_of(Decimal("99.99"), Decimal("18")) == Decimal("18.00")


@pytest.mark.parametrize("bad", [0.1, True])
def test_to_decimal_rejects_float_and_bool(bad: object) -> None:
    with pytest.raises(ValueError, match="not float/bool"):
        to_decimal(bad)


@pytest.mark.parametrize("bad", ["abc", "NaN", "Infinity"])
def test_to_decimal_rejects_invalid_strings(bad: str) -> None:
    with pytest.raises(ValueError, match="amount"):
        to_decimal(bad)


def test_money_field_accepts_string_and_serialises_as_string() -> None:
    item = Priced.model_validate({"amount": "1999.999"})
    assert item.amount == Decimal("2000.00")
    assert item.model_dump(mode="json") == {"amount": "2000.00"}


def test_money_field_rejects_float() -> None:
    with pytest.raises(ValidationError):
        Priced.model_validate({"amount": 12.5})


def test_money_field_rejects_out_of_range() -> None:
    with pytest.raises(ValidationError):
        Priced.model_validate({"amount": "10000000000.00"})
