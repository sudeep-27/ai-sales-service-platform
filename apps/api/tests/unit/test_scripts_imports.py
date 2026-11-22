"""Command-line scripts run outside the web app, so they must load every model themselves;
otherwise a foreign key (e.g. audit_logs.actor_id → users) cannot be resolved on flush."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parents[2]
CHECK = (
    "import importlib, sys\n"
    "importlib.import_module(sys.argv[1])\n"
    "from app.core.db import Base\n"
    "for table in Base.metadata.tables.values():\n"
    "    for fk in table.foreign_keys:\n"
    "        fk.column\n"
)


@pytest.mark.parametrize("module", ["app.scripts.knowledge_ingest", "app.scripts.seed"])
def test_script_loads_every_model(module: str) -> None:
    result = subprocess.run(  # noqa: S603 - fixed interpreter and arguments
        [sys.executable, "-c", CHECK, module],
        cwd=API_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
