"""Password hashing (argon2id) and password policy."""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings

MIN_LENGTH = 10
MAX_LENGTH = 128  # bounds hashing cost and blocks resource-exhaustion payloads

# A small deny-list of the most common passwords (NIST 800-63B: block known-breached values).
COMMON_PASSWORDS = frozenset(
    {
        "password",
        "password1",
        "password123",
        "123456789",
        "1234567890",
        "12345678910",
        "qwertyuiop",
        "iloveyou123",
        "admin12345",
        "welcome123",
        "letmein123",
        "abc1234567",
        "qwerty1234",
        "1q2w3e4r5t",
        "passw0rd12",
        "india12345",
        "sunshine12",
        "football12",
    }
)


class PasswordService:
    def __init__(self, settings: Settings) -> None:
        self._hasher = PasswordHasher(
            time_cost=settings.argon2_time_cost,
            memory_cost=settings.argon2_memory_cost_kib,
            parallelism=settings.argon2_parallelism,
        )
        # Spend equal time when the account does not exist (no user enumeration by timing).
        self._dummy_hash = self._hasher.hash("timing-equaliser-not-a-real-password")

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password_hash: str | None, password: str) -> bool:
        target = password_hash if password_hash is not None else self._dummy_hash
        try:
            ok = self._hasher.verify(target, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False
        return ok and password_hash is not None

    def needs_rehash(self, password_hash: str) -> bool:
        return self._hasher.check_needs_rehash(password_hash)


def password_problems(password: str, email: str | None = None) -> list[str]:
    """Return human-readable reasons a password is unacceptable (empty = acceptable)."""
    problems: list[str] = []
    if len(password) < MIN_LENGTH:
        problems.append(f"Use at least {MIN_LENGTH} characters.")
    if len(password) > MAX_LENGTH:
        problems.append(f"Use at most {MAX_LENGTH} characters.")
    lowered = password.lower()
    if lowered in COMMON_PASSWORDS:
        problems.append("This password is too common.")
    if email and lowered in {email.lower(), email.split("@")[0].lower()}:
        problems.append("Do not use your email address as your password.")
    if len(set(password)) < 4:
        problems.append("Use a less repetitive password.")
    return problems
