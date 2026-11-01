"""Quotation line and total calculation. Decimal only; half-up rounding at line level,
then totals are sums of rounded lines (docs/PRD.md §7)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

TWO = Decimal("0.01")
HUNDRED = Decimal(100)


def q2(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class LineAmounts:
    gross: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    line_total: Decimal


def price_line(
    quantity: Decimal, unit_price: Decimal, discount_percent: Decimal, tax_rate: Decimal
) -> LineAmounts:
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    if unit_price < 0 or not (0 <= discount_percent <= 100) or not (0 <= tax_rate <= 100):
        raise ValueError("price, discount or tax out of range")
    gross = q2(quantity * unit_price)
    discount = q2(gross * discount_percent / HUNDRED)
    taxable = gross - discount
    tax = q2(taxable * tax_rate / HUNDRED)
    return LineAmounts(
        gross=gross, discount_amount=discount, tax_amount=tax, line_total=taxable + tax
    )


@dataclass(frozen=True, slots=True)
class Totals:
    subtotal: Decimal
    discount_total: Decimal
    tax_total: Decimal
    grand_total: Decimal


def total(lines: list[LineAmounts]) -> Totals:
    subtotal = sum((line.gross for line in lines), Decimal("0.00"))
    discount = sum((line.discount_amount for line in lines), Decimal("0.00"))
    tax = sum((line.tax_amount for line in lines), Decimal("0.00"))
    return Totals(
        subtotal=subtotal,
        discount_total=discount,
        tax_total=tax,
        grand_total=subtotal - discount + tax,
    )
