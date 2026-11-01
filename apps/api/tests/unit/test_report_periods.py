"""Report periods and the small helpers behind the report figures (no database)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.core.errors import BusinessRuleError
from app.identity.permissions import ROLE_PERMISSIONS, RoleName
from app.reporting.periods import (
    FORECAST_MIN_MONTHS,
    MAX_MONTHS,
    average_money,
    forecast_message,
    hours,
    month_key,
    month_label,
    rate,
    resolve_period,
)

TODAY = date(2026, 10, 31)


class TestPeriods:
    def test_default_is_six_calendar_months_to_today(self) -> None:
        period = resolve_period(None, None, TODAY)
        assert (period.start, period.end) == (date(2026, 5, 1), TODAY)
        assert [month_key(m) for m in period.months] == [
            "2026-05",
            "2026-06",
            "2026-07",
            "2026-08",
            "2026-09",
            "2026-10",
        ]

    def test_default_start_crosses_the_year(self) -> None:
        period = resolve_period(None, date(2026, 2, 10), TODAY)
        assert period.start == date(2025, 9, 1)
        assert month_label(period.months[0]) == "Sep 2025"

    def test_bounds_are_ist_midnights(self) -> None:
        period = resolve_period(date(2026, 10, 1), date(2026, 10, 31), TODAY)
        # midnight IST is 18:30 UTC the evening before
        assert period.starts_at == datetime(2026, 9, 30, 18, 30, tzinfo=UTC)
        assert period.ends_at == datetime(2026, 10, 31, 18, 30, tzinfo=UTC)

    def test_single_day(self) -> None:
        period = resolve_period(TODAY, TODAY, TODAY)
        assert len(period.months) == 1
        assert (period.ends_at - period.starts_at).days == 1

    def test_start_after_end_is_refused(self) -> None:
        with pytest.raises(BusinessRuleError) as caught:
            resolve_period(date(2026, 10, 2), date(2026, 10, 1), TODAY)
        assert caught.value.code == "INVALID_PERIOD"

    def test_at_most_24_calendar_months(self) -> None:
        ok = resolve_period(date(2024, 11, 1), date(2026, 10, 31), TODAY)
        assert len(ok.months) == MAX_MONTHS
        with pytest.raises(BusinessRuleError) as caught:
            resolve_period(date(2024, 10, 31), date(2026, 10, 1), TODAY)
        assert caught.value.code == "PERIOD_TOO_LONG"


class TestHelpers:
    def test_rate_is_none_without_a_denominator(self) -> None:
        assert rate(0, 0) is None
        assert rate(0, 4) == 0.0
        assert rate(1, 3) == 0.3333

    def test_average_money_is_rounded_to_paise(self) -> None:
        assert average_money(Decimal("100.00"), 3) == Decimal("33.33")
        assert average_money(Decimal("0"), 0) is None

    def test_hours(self) -> None:
        assert hours(None) is None
        assert hours(Decimal("5400")) == 1.5
        assert hours(7200.0) == 2.0

    def test_forecast_needs_two_years_of_history(self) -> None:
        assert "3 of the 24 months" in forecast_message(3)
        assert "tested" in forecast_message(FORECAST_MIN_MONTHS)


class TestPermission:
    def test_only_admins_read_reports(self) -> None:
        holders = {role for role, perms in ROLE_PERMISSIONS.items() if "report:read" in perms}
        assert holders == {RoleName.ADMIN}
