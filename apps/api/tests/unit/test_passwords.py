from __future__ import annotations

from app.identity.passwords import PasswordService
from tests.conftest import make_settings


def test_hash_verify_and_reject() -> None:
    service = PasswordService(make_settings())
    hashed = service.hash("Correct-Horse-Battery-9")
    assert hashed.startswith("$argon2id$")
    assert "Correct-Horse" not in hashed
    assert service.verify(hashed, "Correct-Horse-Battery-9")
    assert not service.verify(hashed, "correct-horse-battery-9")
    assert not service.verify("not-a-hash", "anything")


def test_unknown_account_never_verifies() -> None:
    service = PasswordService(make_settings())
    assert not service.verify(None, "timing-equaliser-not-a-real-password")


def test_hashes_are_salted() -> None:
    service = PasswordService(make_settings())
    assert service.hash("same-password-123") != service.hash("same-password-123")


def test_detects_outdated_parameters() -> None:
    weak = PasswordService(make_settings(argon2_time_cost=1))
    strong = PasswordService(make_settings(argon2_time_cost=2))
    assert strong.needs_rehash(weak.hash("Correct-Horse-Battery-9"))
