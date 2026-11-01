"""Opaque random tokens. Only SHA-256 digests are stored, so a database leak does not
reveal usable session or reset tokens."""

from __future__ import annotations

import hashlib
import secrets

TOKEN_BYTES = 32  # 256 bits of entropy


def new_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def looks_like_token(value: str) -> bool:
    """Cheap shape check before touching the database (base64url, ~43 chars)."""
    return 32 <= len(value) <= 64 and all(c.isalnum() or c in "-_" for c in value)
