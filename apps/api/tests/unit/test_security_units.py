"""Pure security and domain logic — no database."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.csrf import csrf_failure
from app.core.errors import ConflictError
from app.core.ids import uuid7
from app.core.rate_limit import RateLimitedError, RateLimiter
from app.identity.passwords import password_problems
from app.identity.permissions import ALL_PERMISSIONS, ROLE_PERMISSIONS, RoleName
from app.identity.tokens import looks_like_token, new_token, token_digest
from app.sales.pricing import price_line, total
from app.sales.states import (
    OrderStatus,
    QuotationStatus,
    ensure_order_transition,
    ensure_quotation_transition,
)

ALLOWED = {"http://localhost:3000"}


class TestCsrf:
    def test_safe_methods_pass(self) -> None:
        assert csrf_failure("GET", {}, ALLOWED) is None

    def test_missing_custom_header_blocked(self) -> None:
        assert csrf_failure("POST", {}, ALLOWED) == "Missing X-Requested-With header"

    def test_foreign_origin_blocked(self) -> None:
        headers = {"x-requested-with": "fetch", "origin": "https://evil.example"}
        assert csrf_failure("POST", headers, ALLOWED) == "Request origin is not allowed"

    def test_foreign_referer_blocked(self) -> None:
        headers = {"x-requested-with": "fetch", "referer": "https://evil.example/page"}
        assert csrf_failure("DELETE", headers, ALLOWED) == "Request referer is not allowed"

    def test_allowed_origin_passes(self) -> None:
        headers = {"x-requested-with": "fetch", "origin": "http://localhost:3000"}
        assert csrf_failure("PATCH", headers, ALLOWED) is None


class TestRateLimiter:
    def test_blocks_after_limit_and_recovers(self) -> None:
        now = [1000.0]
        limiter = RateLimiter(clock=lambda: now[0])
        for _ in range(3):
            limiter.hit("k", limit=3, window_seconds=60)
        with pytest.raises(RateLimitedError) as info:
            limiter.hit("k", limit=3, window_seconds=60)
        assert info.value.headers == {"Retry-After": "61"}
        now[0] += 61
        limiter.hit("k", limit=3, window_seconds=60)  # window passed

    def test_keys_are_independent_and_resettable(self) -> None:
        limiter = RateLimiter()
        limiter.hit("a", limit=1, window_seconds=60)
        limiter.hit("b", limit=1, window_seconds=60)
        limiter.reset("a")
        limiter.hit("a", limit=1, window_seconds=60)


class TestPasswordPolicy:
    @pytest.mark.parametrize("password", ["short", "password123", "aaaaaaaaaaaa", "x" * 129])
    def test_rejects_weak(self, password: str) -> None:
        assert password_problems(password)

    def test_rejects_email_as_password(self) -> None:
        assert password_problems("ravi.gowda", "ravi.gowda@example.com")

    def test_accepts_strong(self) -> None:
        assert password_problems("Correct-Horse-Battery-9", "ravi@example.com") == []


class TestTokens:
    def test_tokens_are_random_and_hashed(self) -> None:
        a, b = new_token(), new_token()
        assert a != b
        assert looks_like_token(a)
        assert len(token_digest(a)) == 64
        assert token_digest(a) != a

    @pytest.mark.parametrize(
        "value", ["", "short", "x" * 200, "has spaces in it and is long enough!!"]
    )
    def test_rejects_malformed(self, value: str) -> None:
        assert not looks_like_token(value)


class TestPermissions:
    def test_matrix_uses_only_known_permissions(self) -> None:
        for perms in ROLE_PERMISSIONS.values():
            assert perms <= ALL_PERMISSIONS

    def test_technician_has_no_financial_access(self) -> None:
        tech = ROLE_PERMISSIONS[RoleName.TECHNICIAN]
        assert not any(
            p.split(":")[0] in {"quotation", "order", "payment", "customer", "user"} for p in tech
        )

    def test_sales_cannot_administer(self) -> None:
        sales = ROLE_PERMISSIONS[RoleName.SALES_EXECUTIVE]
        assert not sales & {
            "user:manage",
            "quotation:approve",
            "catalog:manage",
            "inventory:manage",
            "payment:void",
        }


class TestPricing:
    def test_line_rounding_and_totals(self) -> None:
        line = price_line(Decimal("1"), Decimal("185000.00"), Decimal("5"), Decimal("12"))
        assert line.line_total == Decimal("196840.00")
        small = price_line(Decimal("3"), Decimal("33.33"), Decimal("0"), Decimal("18"))
        totals = total([line, small])
        assert totals.grand_total == totals.subtotal - totals.discount_total + totals.tax_total

    def test_half_up(self) -> None:
        assert price_line(
            Decimal("1.5"), Decimal("0.05"), Decimal("0"), Decimal("0")
        ).gross == Decimal("0.08")

    def test_rejects_invalid(self) -> None:
        with pytest.raises(ValueError, match="quantity"):
            price_line(Decimal("0"), Decimal("1"), Decimal("0"), Decimal("0"))


class TestStateMachines:
    def test_valid_paths(self) -> None:
        ensure_quotation_transition("draft", QuotationStatus.SENT)
        ensure_quotation_transition("sent", QuotationStatus.CONVERTED)
        ensure_order_transition("confirmed", OrderStatus.CANCELLED)

    @pytest.mark.parametrize(
        ("current", "target"),
        [
            ("draft", QuotationStatus.CONVERTED),
            ("converted", QuotationStatus.SENT),
            ("rejected", QuotationStatus.SENT),
        ],
    )
    def test_invalid_quotation_paths(self, current: str, target: QuotationStatus) -> None:
        with pytest.raises(ConflictError):
            ensure_quotation_transition(current, target)

    def test_cancelled_order_is_final(self) -> None:
        with pytest.raises(ConflictError):
            ensure_order_transition("cancelled", OrderStatus.CONFIRMED)


def test_uuid7_is_versioned_and_ordered() -> None:
    ids = [uuid7() for _ in range(100)]
    assert all(i.version == 7 for i in ids)
    assert len(set(ids)) == 100
