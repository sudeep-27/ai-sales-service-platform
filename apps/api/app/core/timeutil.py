"""Business-time helpers. India has no daylight saving, so a fixed offset is exact and
avoids depending on the OS time-zone database (missing on Windows without tzdata).

Every business timestamp (record creation times, deadlines, "today") comes from
`utcnow()` / `today_ist()`, never from the database's `now()`, so the clock has one source.
`simulated_clock()` moves that clock for the current task only; it exists for the demo
story (`app.scripts.demo_story`) and tests, and is never used while serving requests.
Sign-in sessions keep their own real clock (`app.identity.sessions`).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), "IST")

_shift: ContextVar[timedelta] = ContextVar("clock_shift", default=timedelta(0))


def utcnow() -> datetime:
    return datetime.now(UTC) + _shift.get()


def today_ist() -> date:
    return utcnow().astimezone(IST).date()


@contextmanager
def simulated_clock(at: datetime) -> Iterator[None]:
    """Run the enclosed code as if the time were `at` (the clock keeps ticking from there).
    Applies to this task and the tasks it starts; other requests are unaffected."""
    if at.tzinfo is None:
        raise ValueError("simulated_clock needs a timezone-aware datetime")
    token = _shift.set(at - datetime.now(UTC))
    try:
        yield
    finally:
        _shift.reset(token)
