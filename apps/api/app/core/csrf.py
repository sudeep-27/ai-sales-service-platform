"""CSRF defence for cookie-authenticated requests (docs/SECURITY.md §1).

Layers: SameSite=Lax cookies, plus for every state-changing request
1. a custom header that cross-site HTML forms cannot send without a CORS preflight, and
2. an Origin/Referer check against the configured application origins.
"""

from __future__ import annotations

from urllib.parse import urlsplit

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
CSRF_HEADER = "x-requested-with"


def origin_of(url: str) -> str | None:
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def csrf_failure(
    method: str,
    headers: dict[str, str],
    allowed_origins: set[str],
) -> str | None:
    """Return a reason string when the request must be rejected, else None.

    `headers` keys must be lower-case.
    """
    if method.upper() in SAFE_METHODS:
        return None
    if not headers.get(CSRF_HEADER):
        return "Missing X-Requested-With header"
    allowed = {o.lower().rstrip("/") for o in allowed_origins}
    origin = headers.get("origin")
    if origin and origin != "null":
        if origin.lower().rstrip("/") not in allowed:
            return "Request origin is not allowed"
        return None
    referer = headers.get("referer")
    if referer:
        ref_origin = origin_of(referer)
        if ref_origin is None or ref_origin not in allowed:
            return "Request referer is not allowed"
    # Neither header present: non-browser client (curl, server-side fetch). Allowed because
    # browsers always send Origin on cross-site state-changing requests.
    return None
