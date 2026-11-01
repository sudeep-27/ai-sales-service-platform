"""Remove personal details before text leaves the system (docs/AI_DESIGN.md, shared layer).

Phone numbers, email addresses, long digit runs (account, meter or serial numbers) and the
names we know (the customer's) are replaced with placeholders. This is a best-effort
filter for free text, not a guarantee (SECURITY R33).
"""

from __future__ import annotations

import re
from collections.abc import Iterable

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# +91 98450 12345, 098450-12345, 9845012345, (080) 2345 6789 … (dates have too few digits)
PHONE = re.compile(r"(?<![\w])(?:\+?\d[\d\s().-]{8,}\d)(?![\w])")
LONG_NUMBER = re.compile(r"\b\d{6,}\b")


def _phone(match: re.Match[str]) -> str:
    digits = sum(ch.isdigit() for ch in match.group(0))
    return "[phone]" if digits >= 10 else match.group(0)


def redact(text: str, names: Iterable[str] = ()) -> str:
    out = EMAIL.sub("[email]", text)
    out = PHONE.sub(_phone, out)
    out = LONG_NUMBER.sub("[number]", out)
    known = {n.strip() for n in names if n and len(n.strip()) >= 3}
    for name in sorted(known, key=len, reverse=True):
        # the full name, then each part of it ("Ravi Gowda" → "Ravi", "Gowda")
        for part in [name, *(p for p in name.split() if len(p) >= 3)]:
            out = re.sub(rf"\b{re.escape(part)}\b", "[name]", out, flags=re.IGNORECASE)
    return out
