"""Reusable input validators (Pydantic Annotated types)."""

from __future__ import annotations

import re
from typing import Annotated

from pydantic import AfterValidator, StringConstraints

_EMAIL = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)
_INDIAN_MOBILE = re.compile(r"^(?:\+91|91|0)?([6-9]\d{9})$")


def normalize_email(value: str) -> str:
    value = value.strip()
    if len(value) > 254 or not _EMAIL.match(value):
        raise ValueError("Enter a valid email address.")
    local, _, domain = value.rpartition("@")
    return f"{local}@{domain.lower()}"


def normalize_indian_mobile(value: str) -> str:
    digits = re.sub(r"[\s\-()]", "", value)
    match = _INDIAN_MOBILE.match(digits)
    if not match:
        raise ValueError("Enter a 10-digit Indian mobile number.")
    return f"+91{match.group(1)}"


Email = Annotated[str, StringConstraints(max_length=254), AfterValidator(normalize_email)]
IndianMobile = Annotated[
    str, StringConstraints(max_length=20), AfterValidator(normalize_indian_mobile)
]
PersonName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
# Passwords are not stripped (spaces are valid characters); length is bounded to cap hashing cost.
PasswordInput = Annotated[str, StringConstraints(min_length=1, max_length=128)]
