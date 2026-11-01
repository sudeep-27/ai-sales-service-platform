"""Report periods and small arithmetic helpers (pure: no database).

A period is a range of calendar days in India time (IST), both ends included. Monthly
figures are grouped by IST calendar month, so an order placed at 1 am IST on the 1st
counts in that month even though it is still the previous day in UTC.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Final

from app.core.errors import BusinessRuleError
from app.core.money import quantize_money
from app.core.timeutil import IST

DEFAULT_MONTHS: Final = 6
MAX_MONTHS: Final = 24
#: Months of order history before a sales forecast is even attempted (two full seasons,
#: so a model can see yearly patterns and be checked against a held-out year).
FORECAST_MIN_MONTHS: Final = 24
#: The name PostgreSQL uses for India time when grouping by month.
DB_TIMEZONE: Final = "Asia/Kolkata"


def _month_index(day: date) -> int:
    return day.year * 12 + day.month - 1


def _month_start(index: int) -> date:
    return date(index // 12, index % 12 + 1, 1)


@dataclass(frozen=True, slots=True)
class Period:
    start: date
    end: date

    @property
    def starts_at(self) -> datetime:
        """The first instant of the period (midnight IST on `start`), in UTC."""
        return datetime.combine(self.start, time(0), IST).astimezone(UTC)

    @property
    def ends_at(self) -> datetime:
        """The first instant after the period (midnight IST after `end`), in UTC."""
        return datetime.combine(self.end + timedelta(days=1), time(0), IST).astimezone(UTC)

    @property
    def months(self) -> list[date]:
        """The first day of every calendar month the period touches, oldest first."""
        first, last = _month_index(self.start), _month_index(self.end)
        return [_month_start(i) for i in range(first, last + 1)]


def month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def month_label(day: date) -> str:
    return day.strftime("%b %Y")


def resolve_period(start: date | None, end: date | None, today: date) -> Period:
    """The requested period, or the last six calendar months up to today by default."""
    end = end or today
    if start is None:
        start = _month_start(_month_index(end) - (DEFAULT_MONTHS - 1))
    if start > end:
        raise BusinessRuleError(
            "The start date must be on or before the end date.", code="INVALID_PERIOD"
        )
    if _month_index(end) - _month_index(start) + 1 > MAX_MONTHS:
        raise BusinessRuleError(
            f"Reports cover at most {MAX_MONTHS} calendar months; choose a shorter period.",
            code="PERIOD_TOO_LONG",
        )
    return Period(start=start, end=end)


def rate(part: int, whole: int) -> float | None:
    """`part / whole` rounded to four places; None when there is nothing to divide by
    (shown as "no data", never as 0%)."""
    return round(part / whole, 4) if whole else None


def average_money(total: Decimal, count: int) -> Decimal | None:
    return quantize_money(total / count) if count else None


def hours(seconds: float | Decimal | None) -> float | None:
    return None if seconds is None else round(float(seconds) / 3600, 1)


def forecast_message(months_with_orders: int) -> str:
    if months_with_orders >= FORECAST_MIN_MONTHS:
        return (
            "There is enough order history to try a forecast, but none is shown until a "
            "forecasting method has been tested on past months (docs/AI_DESIGN.md)."
        )
    return (
        f"Not enough sales history for a forecast: {months_with_orders} of the "
        f"{FORECAST_MIN_MONTHS} months needed. A forecast built on less would be a guess."
    )
