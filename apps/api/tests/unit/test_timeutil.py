"""The application clock and the simulated clock used by the demo story."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest

from app.core.timeutil import IST, simulated_clock, today_ist, utcnow


def test_real_clock_by_default() -> None:
    assert abs(utcnow() - datetime.now(UTC)) < timedelta(seconds=5)


def test_simulated_clock_moves_and_restores() -> None:
    at = datetime(2026, 5, 1, 10, 0, tzinfo=IST)
    with simulated_clock(at):
        assert abs(utcnow() - at) < timedelta(seconds=5)
        assert today_ist() == date(2026, 5, 1)
    assert abs(utcnow() - datetime.now(UTC)) < timedelta(seconds=5)


def test_simulated_clock_needs_a_time_zone() -> None:
    naive = datetime(2026, 5, 1, 10, 0, tzinfo=IST).replace(tzinfo=None)
    with pytest.raises(ValueError, match="timezone"), simulated_clock(naive):
        pass


def test_other_tasks_keep_the_real_clock() -> None:
    async def scenario() -> tuple[datetime, datetime]:
        seen: list[datetime] = []
        started = asyncio.Event()
        release = asyncio.Event()

        async def other() -> None:
            started.set()
            await release.wait()
            seen.append(utcnow())

        task = asyncio.create_task(other())  # created before the clock moves
        await started.wait()
        with simulated_clock(datetime(2020, 1, 1, tzinfo=UTC)):
            inside = utcnow()
            release.set()
            await task
        return inside, seen[0]

    inside, other_task = asyncio.run(scenario())
    assert inside.year == 2020
    assert other_task.year >= 2026
