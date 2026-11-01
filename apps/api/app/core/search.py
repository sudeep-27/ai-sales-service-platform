"""Helpers for user-entered search text."""

from __future__ import annotations

MAX_QUERY_LENGTH = 100


def like_pattern(query: str) -> str | None:
    """Return an ILIKE `%…%` pattern that matches the text literally, or None when blank.

    LIKE wildcards in the input are escaped (use with `escape="\\\\"`), so a search for
    "50%" finds "50%" instead of everything starting with "50".
    """
    needle = query.strip()[:MAX_QUERY_LENGTH]
    if not needle:
        return None
    needle = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{needle}%"
