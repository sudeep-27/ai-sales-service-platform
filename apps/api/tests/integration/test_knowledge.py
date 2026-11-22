"""Knowledge base against PostgreSQL: ingestion (idempotent, versions, withdrawn documents),
full-text search with audiences, and administration."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.audit.models import AuditLog
from app.knowledge import evaluation
from app.knowledge.chunking import load_directory, parse_document
from app.knowledge.service import IngestReport, ingest_documents
from app.scripts.knowledge_ingest import KNOWLEDGE_DIR
from tests.fixtures import World

pytestmark = pytest.mark.db

DOCS = "/api/v1/knowledge/documents"
SEARCH = "/api/v1/knowledge/search"


async def ingest(world: World, documents: list[Any] | None = None) -> IngestReport:
    async with world.app.state.db.session_factory() as session:
        return await ingest_documents(
            session,
            world.org_id,
            documents if documents is not None else load_directory(KNOWLEDGE_DIR),
        )


async def search(world: World, who: str, q: str, **params: str) -> list[dict[str, Any]]:
    client = await world.login(who)
    response = await client.get(SEARCH, params={"q": q, **params})
    assert response.status_code == 200, response.text
    hits: list[dict[str, Any]] = response.json()
    return hits


class TestIngestion:
    async def test_first_load_then_unchanged(self, world: World) -> None:
        first = await ingest(world)
        assert len(first.created) == len(load_directory(KNOWLEDGE_DIR))
        again = await ingest(world)
        assert again.created == []
        assert len(again.unchanged) == len(first.created)
        admin = await world.login("admin")
        docs = (await admin.get(DOCS)).json()
        warranty = next(d for d in docs if d["slug"] == "warranty-policy")
        assert warranty["status"] == "approved"
        assert warranty["chunk_count"] >= 3
        detail = (await admin.get(f"{DOCS}/{warranty['id']}")).json()
        assert [c["position"] for c in detail["chunks"]] == list(
            range(1, warranty["chunk_count"] + 1)
        )

    async def test_changed_text_replaces_the_chunks(self, world: World) -> None:
        await ingest(world)
        text = (KNOWLEDGE_DIR / "electrical-safety.md").read_text(encoding="utf-8")
        changed = (
            text.replace("version: 2026.11", "version: 2026.12")
            + "\n## Storms\n\nUnplug the router.\n"
        )
        report = await ingest(world, [("electrical-safety.md", parse_document(changed))])
        assert report.updated == ["electrical-safety"]
        hits = await search(world, "cust_a", "storms router")
        assert hits[0]["heading"] == "Electrical safety notice > Storms"
        assert hits[0]["version"] == "2026.12"


class TestSearch:
    async def test_customers_get_approved_customer_passages(self, world: World) -> None:
        await ingest(world)
        hits = await search(world, "cust_a", "How do I claim the warranty?")
        assert hits[0]["title"] == "Warranty policy"
        assert "claim" in hits[0]["heading"].lower()

    async def test_technical_procedures_are_hidden_from_customers_and_sales(
        self, world: World
    ) -> None:
        await ingest(world)
        query = "isolate DC isolator tester string voltage"
        for who in ("cust_a", "sales"):
            hits = await search(world, who, query)
            assert all("technicians" not in h["heading"].lower() for h in hits), who
        tech_hits = await search(world, "tech", query)
        assert tech_hits[0]["heading"].endswith("Checks for technicians")

    async def test_staff_notes_are_hidden_from_customers(self, world: World) -> None:
        await ingest(world)
        assert all(
            h["title"] != "Sales team guide"
            for h in await search(world, "cust_a", "discount approval limit")
        )
        assert (await search(world, "sales", "discount approval limit"))[0][
            "title"
        ] == "Sales team guide"

    async def test_category_prefers_its_own_documents(self, world: World) -> None:
        await ingest(world)
        hits = await search(world, "cust_a", "cleaning", category="solar")
        assert hits[0]["category"] == "solar"
        assert {h["category"] for h in hits} <= {"solar", "general"}

    async def test_nothing_matches(self, world: World) -> None:
        await ingest(world)
        assert await search(world, "cust_a", "zebra xylophone") == []
        assert await search(world, "cust_a", "the and of") == []

    async def test_query_validation(self, world: World) -> None:
        client = await world.login("cust_a")
        assert (await client.get(SEARCH, params={"q": "a"})).status_code == 422


class TestAdministration:
    async def test_withdrawn_documents_leave_search_and_stay_withdrawn(self, world: World) -> None:
        await ingest(world)
        admin = await world.login("admin")
        warranty = next(d for d in (await admin.get(DOCS)).json() if d["slug"] == "warranty-policy")
        response = await admin.post(f"{DOCS}/{warranty['id']}/status", json={"status": "withdrawn"})
        assert response.status_code == 200
        assert response.json()["status"] == "withdrawn"
        assert all(
            h["title"] != "Warranty policy" for h in await search(world, "cust_a", "warranty claim")
        )
        report = await ingest(world)
        assert report.kept_withdrawn == ["warranty-policy"]
        response = await admin.post(f"{DOCS}/{warranty['id']}/status", json={"status": "approved"})
        assert response.json()["status"] == "approved"
        assert (await search(world, "cust_a", "warranty claim"))[0]["title"] == "Warranty policy"
        async with world.app.state.db.session_factory() as session:
            actions = (
                await session.execute(
                    select(AuditLog.action).where(AuditLog.entity_id == uuid.UUID(warranty["id"]))
                )
            ).scalars()
            assert {"knowledge.document_withdrawn", "knowledge.document_approved"} <= set(actions)

    async def test_unknown_document(self, world: World) -> None:
        admin = await world.login("admin")
        response = await admin.get(f"{DOCS}/00000000-0000-0000-0000-000000000000")
        assert response.status_code == 404
        assert response.json()["code"] == "DOCUMENT_NOT_FOUND"


class TestRetrievalEvaluation:
    async def test_labelled_questions(self, world: World) -> None:
        await ingest(world)
        version, cases = evaluation.load()
        async with world.app.state.db.session_factory() as session:
            results = await evaluation.run(session, world.org_id, cases)
        report = evaluation.score(version, results)
        assert report.leaks == 0
        assert report.recall_at_3 >= 0.9
        assert report.hit_at_1 >= 0.85
        # the paraphrases with no words in common with the documents (documented misses)
        assert set(report.misses) <= {"h3", "h4"}
