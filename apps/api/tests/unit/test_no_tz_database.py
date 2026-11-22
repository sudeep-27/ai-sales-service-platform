"""Windows has no system time-zone database and `tzdata` is not a dependency, so the app
must not need `zoneinfo` at import time: India time uses the fixed offset in timeutil."""

from __future__ import annotations

from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app"


def test_app_code_does_not_use_zoneinfo() -> None:
    offenders = [
        str(path.relative_to(APP))
        for path in APP.rglob("*.py")
        if "ZoneInfo(" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []
