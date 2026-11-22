"""Evaluate knowledge-base retrieval on the labelled questions.

Usage (from apps/api, after `python -m app.scripts.knowledge_ingest`):
    uv run python -m app.scripts.knowledge_eval

Needs the database (it searches the stored documents) but no AI service.
"""

from __future__ import annotations

import asyncio

from app import models_registry  # noqa: F401  (all models, so foreign keys resolve)
from app.core.config import get_settings
from app.core.db import Database
from app.knowledge import evaluation
from app.tenancy.service import default_organization_id


async def _main() -> str:
    settings = get_settings()
    version, cases = evaluation.load()
    db = Database(settings)
    try:
        async with db.session_factory() as session:
            org_id = await default_organization_id(session, settings)
            results = await evaluation.run(session, org_id, cases)
    finally:
        await db.dispose()
    return evaluation.score(version, results).as_text()


def main() -> None:
    print(asyncio.run(_main()))


if __name__ == "__main__":
    main()
