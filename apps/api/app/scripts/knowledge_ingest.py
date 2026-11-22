"""Load the approved knowledge documents into the database (ADR-038).

Usage (from apps/api):
    uv run python -m app.scripts.knowledge_ingest

Reads every `*.md` file in apps/api/knowledge, checks it and stores its chunks for the
default organisation. Safe to repeat: unchanged files are skipped, changed files replace
their chunks, and a document an admin withdrew stays withdrawn until its version changes.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from app import models_registry  # noqa: F401  (all models, so foreign keys resolve)
from app.core.config import Settings, get_settings
from app.core.db import Database
from app.knowledge.chunking import DocumentError, load_directory
from app.knowledge.service import IngestReport, ingest_documents
from app.tenancy.service import default_organization_id

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"


async def ingest_knowledge(settings: Settings, directory: Path = KNOWLEDGE_DIR) -> IngestReport:
    documents = load_directory(directory)
    db = Database(settings)
    try:
        async with db.session_factory() as session:
            org_id = await default_organization_id(session, settings)
            return await ingest_documents(session, org_id, documents)
    finally:
        await db.dispose()


def main() -> None:
    try:
        report = asyncio.run(ingest_knowledge(get_settings()))
    except DocumentError as exc:
        sys.exit(f"Not loaded: {exc}")
    print(f"Knowledge documents: {report.as_text()}.")


if __name__ == "__main__":
    main()
