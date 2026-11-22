"""Knowledge base: ingest approved documents and search them with access control
(docs/AI_DESIGN.md §B, ADR-038).

Search is PostgreSQL full-text search over weighted heading + body, ranked by
`ts_rank_cd` times the number of different query words a passage contains, filtered to
approved documents and to the audiences the reader may see. Customer-specific records are
never in the knowledge base; they are reached only through the tools that apply each
module's record-level policies.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import case, delete, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import service as audit
from app.core.errors import NotFoundError
from app.core.timeutil import today_ist
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.knowledge.chunking import ParsedDocument, query_terms, tsquery
from app.knowledge.models import KnowledgeChunk, KnowledgeDocument
from app.knowledge.schemas import ChunkRead, DocumentDetail, DocumentRead

#: Who may read what: customers the customer sections; sales staff also staff notes;
#: technicians and admins everything (technical procedures included).
ROLE_AUDIENCES: dict[RoleName, tuple[str, ...]] = {
    RoleName.CUSTOMER: ("customer",),
    RoleName.SALES_EXECUTIVE: ("customer", "staff"),
    RoleName.TECHNICIAN: ("customer", "staff", "technician"),
    RoleName.ADMIN: ("customer", "staff", "technician"),
}
EXCERPT_CHARS = 320


def audiences_for(principal: Principal) -> tuple[str, ...]:
    return ROLE_AUDIENCES.get(principal.role, ("customer",))


# ---------------------------------------------------------------- ingestion


@dataclass(slots=True)
class IngestReport:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    kept_withdrawn: list[str] = field(default_factory=list)

    def as_text(self) -> str:
        parts = [
            f"{len(self.created)} new",
            f"{len(self.updated)} updated",
            f"{len(self.unchanged)} unchanged",
        ]
        if self.kept_withdrawn:
            parts.append(f"{len(self.kept_withdrawn)} kept withdrawn")
        return ", ".join(parts)


def _replace_chunks(
    session: AsyncSession,
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
    parsed: ParsedDocument,
) -> None:
    for chunk in parsed.chunks:
        session.add(
            KnowledgeChunk(
                organization_id=organization_id,
                document_id=document_id,
                position=chunk.position,
                heading=chunk.heading,
                audience=chunk.audience,
                content=chunk.content,
                word_count=chunk.word_count,
            )
        )


async def ingest_document(
    session: AsyncSession,
    organization_id: uuid.UUID,
    parsed: ParsedDocument,
    *,
    source_path: str | None,
    actor_id: uuid.UUID | None = None,
) -> str:
    """Store or refresh one document (inside the caller's transaction). Returns created,
    updated, unchanged or kept_withdrawn. A document an admin withdrew stays withdrawn
    until its version changes."""
    meta = parsed.meta
    existing = (
        await session.execute(
            select(KnowledgeDocument)
            .where(
                KnowledgeDocument.organization_id == organization_id,
                KnowledgeDocument.slug == meta.slug,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if existing is not None and existing.content_hash == parsed.content_hash:
        return "kept_withdrawn" if existing.status == "withdrawn" else "unchanged"
    if existing is None:
        document = KnowledgeDocument(
            organization_id=organization_id,
            slug=meta.slug,
            title=meta.title,
            doc_type=meta.doc_type,
            category=meta.category,
            audience=meta.audience,
            version=meta.version,
            status=meta.status,
            approved_by=meta.approved_by,
            approved_on=meta.approved_on,
            content_hash=parsed.content_hash,
            source_path=source_path,
            chunk_count=len(parsed.chunks),
        )
        session.add(document)
        await session.flush()
        outcome = "created"
    else:
        document = existing
        keep_withdrawn = existing.status == "withdrawn" and existing.version == meta.version
        document.title = meta.title
        document.doc_type = meta.doc_type
        document.category = meta.category
        document.audience = meta.audience
        document.version = meta.version
        document.status = "withdrawn" if keep_withdrawn else meta.status
        document.approved_by = meta.approved_by
        document.approved_on = meta.approved_on
        document.content_hash = parsed.content_hash
        document.source_path = source_path
        document.chunk_count = len(parsed.chunks)
        await session.execute(
            delete(KnowledgeChunk).where(KnowledgeChunk.document_id == document.id)
        )
        outcome = "kept_withdrawn" if keep_withdrawn else "updated"
    _replace_chunks(session, organization_id, document.id, parsed)
    audit.record(
        session,
        organization_id=organization_id,
        action="knowledge.document_ingested",
        entity_type="knowledge_document",
        entity_id=document.id,
        actor_id=actor_id,
        after={"slug": meta.slug, "version": meta.version, "status": document.status},
    )
    return outcome


async def ingest_documents(
    session: AsyncSession,
    organization_id: uuid.UUID,
    documents: Sequence[tuple[str, ParsedDocument]],
    *,
    actor_id: uuid.UUID | None = None,
) -> IngestReport:
    """Ingest parsed documents (from `chunking.load_directory`) in one transaction."""
    report = IngestReport()
    async with session.begin():
        for source_path, doc in documents:
            outcome = await ingest_document(
                session, organization_id, doc, source_path=source_path, actor_id=actor_id
            )
            getattr(report, outcome).append(doc.meta.slug)
    return report


# ---------------------------------------------------------------- search


@dataclass(frozen=True, slots=True)
class ChunkHit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    slug: str
    title: str
    version: str
    doc_type: str
    category: str
    heading: str
    audience: str
    content: str
    rank: float

    @property
    def excerpt(self) -> str:
        text = " ".join(self.content.split())
        return text if len(text) <= EXCERPT_CHARS else text[: EXCERPT_CHARS - 1].rstrip() + "…"


async def search_in_tx(
    session: AsyncSession,
    organization_id: uuid.UUID,
    query: str,
    audiences: Sequence[str],
    *,
    category: str | None = None,
    doc_types: Sequence[str] | None = None,
    limit: int = 4,
) -> list[ChunkHit]:
    terms = query_terms(query)
    if not terms or not audiences:
        return []
    ts_query = func.to_tsquery("english", tsquery(terms))
    rank = func.ts_rank_cd(KnowledgeChunk.search, ts_query)
    # how many different query words the passage contains: a passage that mentions both
    # "claim" and "warranty" beats one that only repeats "warranty"
    coverage: Any = literal(0)
    for term in terms:
        matched = KnowledgeChunk.search.op("@@")(func.to_tsquery("english", term))
        coverage = coverage + case((matched, 1), else_=0)
    statement = (
        select(KnowledgeChunk, KnowledgeDocument, rank.label("rank"))
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(
            KnowledgeChunk.organization_id == organization_id,
            KnowledgeDocument.organization_id == organization_id,
            KnowledgeDocument.status == "approved",
            KnowledgeChunk.audience.in_(list(audiences)),
            KnowledgeChunk.search.op("@@")(ts_query),
        )
    )
    order: list[Any] = [
        (coverage * rank).desc(),
        rank.desc(),
        KnowledgeDocument.slug,
        KnowledgeChunk.position,
    ]
    if category is not None:
        statement = statement.where(KnowledgeDocument.category.in_([category, "general"]))
        order.insert(0, case((KnowledgeDocument.category == category, 0), else_=1))
    if doc_types:
        statement = statement.where(KnowledgeDocument.doc_type.in_(list(doc_types)))
    rows = (await session.execute(statement.order_by(*order).limit(limit))).all()
    return [
        ChunkHit(
            chunk_id=chunk.id,
            document_id=document.id,
            slug=document.slug,
            title=document.title,
            version=document.version,
            doc_type=document.doc_type,
            category=document.category,
            heading=chunk.heading,
            audience=chunk.audience,
            content=chunk.content,
            rank=float(score),
        )
        for chunk, document, score in rows
    ]


async def search(
    session: AsyncSession,
    principal: Principal,
    query: str,
    *,
    category: str | None = None,
    doc_types: Sequence[str] | None = None,
    limit: int = 4,
) -> list[ChunkHit]:
    """Approved chunks this user may read that match the query, best first."""
    async with session.begin():
        return await search_in_tx(
            session,
            principal.organization_id,
            query,
            audiences_for(principal),
            category=category,
            doc_types=doc_types,
            limit=limit,
        )


# ---------------------------------------------------------------- administration


def _read(document: KnowledgeDocument) -> DocumentRead:
    return DocumentRead.model_validate(document)


async def list_documents(session: AsyncSession, principal: Principal) -> list[DocumentRead]:
    async with session.begin():
        rows = (
            await session.execute(
                select(KnowledgeDocument)
                .where(KnowledgeDocument.organization_id == principal.organization_id)
                .order_by(KnowledgeDocument.category, KnowledgeDocument.title)
            )
        ).scalars()
        return [_read(d) for d in rows]


async def _document(
    session: AsyncSession, principal: Principal, document_id: uuid.UUID, *, lock: bool = False
) -> KnowledgeDocument:
    query = select(KnowledgeDocument).where(
        KnowledgeDocument.id == document_id,
        KnowledgeDocument.organization_id == principal.organization_id,
    )
    if lock:
        query = query.with_for_update()
    document = (await session.execute(query)).scalar_one_or_none()
    if document is None:
        raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
    return document


async def get_document(
    session: AsyncSession, principal: Principal, document_id: uuid.UUID
) -> DocumentDetail:
    async with session.begin():
        document = await _document(session, principal, document_id)
        chunks = (
            await session.execute(
                select(KnowledgeChunk)
                .where(KnowledgeChunk.document_id == document.id)
                .order_by(KnowledgeChunk.position)
            )
        ).scalars()
        return DocumentDetail(
            **_read(document).model_dump(),
            chunks=[ChunkRead.model_validate(c) for c in chunks],
        )


async def set_status(
    session: AsyncSession, principal: Principal, document_id: uuid.UUID, status: str
) -> DocumentRead:
    """Withdraw a document from search, or approve it again (an admin records the
    approval when the file had none)."""
    async with session.begin():
        document = await _document(session, principal, document_id, lock=True)
        before = document.status
        if before == status:
            return _read(document)
        if status == "approved" and (document.approved_by is None or document.approved_on is None):
            document.approved_by = principal.full_name
            document.approved_on = today_ist()
        document.status = status
        audit.record(
            session,
            organization_id=principal.organization_id,
            action=f"knowledge.document_{'approved' if status == 'approved' else 'withdrawn'}",
            entity_type="knowledge_document",
            entity_id=document.id,
            actor=principal,
            before={"status": before},
            after={"status": status},
        )
        await session.flush()
        return _read(document)
