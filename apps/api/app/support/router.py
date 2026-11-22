from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, status

from app.api.deps import DatabaseDep, SessionDep
from app.core.schemas import OffsetPage
from app.fieldservice.schemas import VisitCreate
from app.identity.dependencies import require
from app.identity.principal import Principal
from app.support import service, triage
from app.support.schemas import (
    AssignRequest,
    CloseRequest,
    CommentRequest,
    PartRequest,
    ReasonRequest,
    ResolveRequest,
    TicketBrief,
    TicketCreate,
    TicketDetail,
    TicketGuidance,
    TicketListItem,
    TicketSort,
    TicketStatusFilter,
    TicketUpdate,
    TriageApply,
)
from app.support.states import Priority

router = APIRouter(tags=["support"])

TicketReader = Annotated[Principal, Depends(require("ticket:read"))]
TicketCreator = Annotated[Principal, Depends(require("ticket:create"))]
TicketManager = Annotated[Principal, Depends(require("ticket:assign"))]
TicketWorker = Annotated[Principal, Depends(require("ticket:work"))]
VisitPlanner = Annotated[Principal, Depends(require("ticket:read", "appointment:write"))]


def get_triager(request: Request) -> triage.Triager:
    triager: triage.Triager = request.app.state.triager
    return triager


TriagerDep = Annotated[triage.Triager, Depends(get_triager)]


@router.get("/tickets", response_model=OffsetPage[TicketListItem])
async def list_tickets(
    principal: TicketReader,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    ticket_status: Annotated[TicketStatusFilter, Query(alias="status")] = "open",
    priority: Priority | None = None,
    assigned_to_me: bool = False,
    breaching: bool = False,
    customer_id: uuid.UUID | None = None,
    asset_id: uuid.UUID | None = None,
    sort: TicketSort = "sla_due_at",
    direction: Annotated[Literal["asc", "desc"], Query(alias="dir")] = "asc",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> OffsetPage[TicketListItem]:
    """Admins and sales see every ticket, a technician the tickets assigned to them (or with
    a visit they are on), a customer their own. `open` (default) = not resolved or closed;
    `breaching` = open and past the SLA deadline. Each row carries its `sla_state`."""
    items, total = await service.list_tickets(
        session,
        principal,
        service.TicketFilters(
            q=q,
            status=ticket_status,
            priority=priority,
            assigned_to_me=assigned_to_me,
            breaching=breaching,
            customer_id=customer_id,
            asset_id=asset_id,
            sort=sort,
            descending=direction == "desc",
            page=page,
            page_size=page_size,
        ),
    )
    return OffsetPage[TicketListItem](items=items, total=total, page=page, page_size=page_size)


@router.post("/tickets", response_model=TicketDetail, status_code=status.HTTP_201_CREATED)
async def create_ticket(
    payload: TicketCreate,
    principal: TicketCreator,
    session: SessionDep,
    db: DatabaseDep,
    triager: TriagerDep,
    background: BackgroundTasks,
) -> TicketDetail:
    """Raise a ticket, optionally about an installed product. The warranty is checked on the
    server (`in_warranty`, `amc`, `out_of_warranty`, or `unknown` without a product), work is
    chargeable when out of warranty, and the SLA deadline follows the priority. Hazard words
    (sparks, smoke, burning smell, shock…) raise an automatic priority to P1.

    The ticket is saved first; then it is triaged — at once with the rule-based classifier,
    or after the response with the AI model when one is configured. Triage never fails the
    request."""
    ticket = await service.create_ticket(session, principal, payload)
    if triager.uses_llm:
        background.add_task(
            triage.run_in_background, db, triager, principal.organization_id, ticket.id
        )
        return ticket
    await triage.run_safely(session, triager, principal.organization_id, ticket.id)
    return await service.get_ticket(session, principal, ticket.id)


@router.get("/tickets/{ticket_id}", response_model=TicketDetail)
async def get_ticket(
    ticket_id: uuid.UUID, principal: TicketReader, session: SessionDep
) -> TicketDetail:
    """Customers never see internal notes; technicians never see prices or charges."""
    return await service.get_ticket(session, principal, ticket_id)


@router.patch("/tickets/{ticket_id}", response_model=TicketDetail)
async def update_ticket(
    ticket_id: uuid.UUID, payload: TicketUpdate, principal: TicketManager, session: SessionDep
) -> TicketDetail:
    return await service.update_ticket(session, principal, ticket_id, payload)


@router.post("/tickets/{ticket_id}/assign", response_model=TicketDetail)
async def assign(
    ticket_id: uuid.UUID, payload: AssignRequest, principal: TicketManager, session: SessionDep
) -> TicketDetail:
    return await service.assign(session, principal, ticket_id, payload.technician_id)


@router.post("/tickets/{ticket_id}/start", response_model=TicketDetail)
async def start(ticket_id: uuid.UUID, principal: TicketWorker, session: SessionDep) -> TicketDetail:
    return await service.start(session, principal, ticket_id)


@router.post("/tickets/{ticket_id}/hold", response_model=TicketDetail)
async def hold(
    ticket_id: uuid.UUID, payload: ReasonRequest, principal: TicketWorker, session: SessionDep
) -> TicketDetail:
    return await service.hold(session, principal, ticket_id, payload.reason)


@router.post("/tickets/{ticket_id}/resume", response_model=TicketDetail)
async def resume(
    ticket_id: uuid.UUID, principal: TicketWorker, session: SessionDep
) -> TicketDetail:
    return await service.resume(session, principal, ticket_id)


@router.post("/tickets/{ticket_id}/resolve", response_model=TicketDetail)
async def resolve(
    ticket_id: uuid.UUID, payload: ResolveRequest, principal: TicketWorker, session: SessionDep
) -> TicketDetail:
    return await service.resolve(session, principal, ticket_id, payload.notes)


@router.post("/tickets/{ticket_id}/close", response_model=TicketDetail)
async def close(
    ticket_id: uuid.UUID, payload: CloseRequest, principal: TicketManager, session: SessionDep
) -> TicketDetail:
    return await service.close(session, principal, ticket_id, payload.notes)


@router.post("/tickets/{ticket_id}/confirm", response_model=TicketDetail)
async def confirm(
    ticket_id: uuid.UUID, principal: TicketReader, session: SessionDep
) -> TicketDetail:
    """The customer confirms the fix (closes their resolved ticket)."""
    return await service.confirm(session, principal, ticket_id)


@router.post("/tickets/{ticket_id}/reopen", response_model=TicketDetail)
async def reopen(
    ticket_id: uuid.UUID, payload: ReasonRequest, principal: TicketReader, session: SessionDep
) -> TicketDetail:
    """The customer (or an admin) reopens a resolved ticket; it returns to its technician."""
    return await service.reopen(session, principal, ticket_id, payload.reason)


@router.post("/tickets/{ticket_id}/comments", response_model=TicketDetail)
async def comment(
    ticket_id: uuid.UUID, payload: CommentRequest, principal: TicketReader, session: SessionDep
) -> TicketDetail:
    """A reply on the timeline. `internal: true` notes are staff-only."""
    return await service.comment(session, principal, ticket_id, payload)


@router.post("/tickets/{ticket_id}/parts", response_model=TicketDetail)
async def record_part(
    ticket_id: uuid.UUID, payload: PartRequest, principal: TicketWorker, session: SessionDep
) -> TicketDetail:
    """A part used on the job, taken from free stock now (`STOCK_UNAVAILABLE` otherwise)."""
    return await service.record_part(session, principal, ticket_id, payload)


@router.post(
    "/tickets/{ticket_id}/visits", response_model=TicketDetail, status_code=status.HTTP_201_CREATED
)
async def book_visit(
    ticket_id: uuid.UUID, payload: VisitCreate, principal: VisitPlanner, session: SessionDep
) -> TicketDetail:
    """Book a service visit for the ticket (at the product's site unless an address is
    given). The usual crew rules apply: no double booking."""
    return await service.book_visit(session, principal, ticket_id, payload)


@router.post("/tickets/{ticket_id}/triage/rerun", response_model=TicketDetail)
async def rerun_triage(
    ticket_id: uuid.UUID, principal: TicketManager, session: SessionDep, triager: TriagerDep
) -> TicketDetail:
    """Admins: triage the ticket again now (with the AI model if configured, otherwise the
    rules). The new suggestion becomes the current one; earlier ones are kept."""
    organization_id = await service.ensure_triage_allowed(session, principal, ticket_id)
    await triage.run(session, triager, organization_id, ticket_id, actor_id=principal.user_id)
    return await service.get_ticket(session, principal, ticket_id)


@router.post("/tickets/{ticket_id}/triage/apply", response_model=TicketDetail)
async def apply_triage(
    ticket_id: uuid.UUID, payload: TriageApply, principal: TicketManager, session: SessionDep
) -> TicketDetail:
    """Admins: take the current suggestion's category and priority (the deadline follows the
    new priority) · `NO_TRIAGE`, `NO_CHANGE`, `VERSION_CONFLICT`, `TICKET_CLOSED`"""
    return await service.apply_triage(session, principal, ticket_id, payload)


@router.get("/tickets/{ticket_id}/guidance", response_model=TicketGuidance)
async def ticket_guidance(
    ticket_id: uuid.UUID, principal: TicketReader, session: SessionDep
) -> TicketGuidance:
    """Approved troubleshooting passages for the ticket. Customers get customer-safe steps
    only (for a possible hazard: the safety notice, never repair steps); technicians and
    admins also the technical checks."""
    return await service.guidance(session, principal, ticket_id)


@router.get("/tickets/{ticket_id}/brief", response_model=TicketBrief)
async def ticket_brief(
    ticket_id: uuid.UUID, principal: TicketReader, session: SessionDep
) -> TicketBrief:
    """Technician-facing summary from the records and approved documents (staff only;
    built without AI)."""
    return await service.technician_brief(session, principal, ticket_id)
