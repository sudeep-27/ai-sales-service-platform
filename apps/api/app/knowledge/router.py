from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.api.deps import SessionDep
from app.identity.dependencies import require
from app.identity.principal import Principal
from app.knowledge import service
from app.knowledge.schemas import DocumentDetail, DocumentRead, SearchHit, StatusChange

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

KnowledgeManager = Annotated[Principal, Depends(require("knowledge:manage"))]
AssistantUser = Annotated[Principal, Depends(require("assistant:use"))]


@router.get("/documents", response_model=list[DocumentRead])
async def list_documents(principal: KnowledgeManager, session: SessionDep) -> list[DocumentRead]:
    """Every document in the knowledge base with its version, audience and status."""
    return await service.list_documents(session, principal)


@router.get("/documents/{document_id}", response_model=DocumentDetail)
async def get_document(
    document_id: uuid.UUID, principal: KnowledgeManager, session: SessionDep
) -> DocumentDetail:
    """A document and the chunks the assistant searches."""
    return await service.get_document(session, principal, document_id)


@router.post("/documents/{document_id}/status", response_model=DocumentRead)
async def set_status(
    document_id: uuid.UUID, payload: StatusChange, principal: KnowledgeManager, session: SessionDep
) -> DocumentRead:
    """Withdraw a document from search, or approve it again. Audit-logged."""
    return await service.set_status(session, principal, document_id, payload.status)


@router.get("/search", response_model=list[SearchHit])
async def search(
    principal: AssistantUser,
    session: SessionDep,
    q: Annotated[str, Query(min_length=2, max_length=200)],
    category: Literal["general", "solar", "cctv", "purifier"] | None = None,
    limit: Annotated[int, Query(ge=1, le=10)] = 5,
) -> list[SearchHit]:
    """Approved passages this user may read (customers never see staff or technician
    sections), best match first."""
    hits = await service.search(session, principal, q, category=category, limit=limit)
    return [
        SearchHit(
            chunk_id=h.chunk_id,
            document_id=h.document_id,
            title=h.title,
            heading=h.heading,
            version=h.version,
            doc_type=h.doc_type,
            category=h.category,
            excerpt=h.excerpt,
        )
        for h in hits
    ]
