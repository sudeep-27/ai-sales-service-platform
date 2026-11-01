from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, Response, status

from app.api.deps import SessionDep
from app.core.schemas import OffsetPage
from app.identity.dependencies import require
from app.identity.principal import Principal
from app.sales import service
from app.sales.schemas import (
    CancelRequest,
    OrderDetail,
    OrderListItem,
    OrderSort,
    OrderStatusFilter,
    PaymentCreate,
    PaymentFilter,
    PaymentRead,
    QuotationCreate,
    QuotationDetail,
    QuotationListItem,
    QuotationPreview,
    QuotationPreviewRequest,
    QuotationSort,
    QuotationStatusFilter,
    QuotationUpdate,
    RejectRequest,
    VoidRequest,
)

router = APIRouter(tags=["sales"])

QuoteReader = Annotated[Principal, Depends(require("quotation:read"))]
QuoteWriter = Annotated[Principal, Depends(require("quotation:write"))]
QuoteApprover = Annotated[Principal, Depends(require("quotation:approve"))]
QuoteDecider = Annotated[Principal, Depends(require("quotation:decide"))]
OrderReader = Annotated[Principal, Depends(require("order:read"))]
OrderCanceller = Annotated[Principal, Depends(require("order:cancel"))]
OrderWriter = Annotated[Principal, Depends(require("order:write"))]
PaymentVoider = Annotated[Principal, Depends(require("payment:void"))]
PaymentWriter = Annotated[Principal, Depends(require("payment:write"))]
IdempotencyKey = Annotated[
    str | None, Header(alias="Idempotency-Key", min_length=8, max_length=100)
]


@router.get("/quotations", response_model=OffsetPage[QuotationListItem])
async def list_quotations(
    principal: QuoteReader,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    quotation_status: Annotated[QuotationStatusFilter, Query(alias="status")] = "active",
    customer_id: uuid.UUID | None = None,
    lead_id: uuid.UUID | None = None,
    sort: QuotationSort = "created_at",
    direction: Annotated[Literal["asc", "desc"], Query(alias="dir")] = "desc",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> OffsetPage[QuotationListItem]:
    """Admins see every quotation, a sales executive their own, a customer only the
    quotations sent to them. `active` hides revisions that were replaced by a newer one."""
    items, total = await service.list_quotations(
        session,
        principal,
        service.QuotationFilters(
            q=q,
            status=quotation_status,
            customer_id=customer_id,
            lead_id=lead_id,
            sort=sort,
            descending=direction == "desc",
            page=page,
            page_size=page_size,
        ),
    )
    return OffsetPage[QuotationListItem](items=items, total=total, page=page, page_size=page_size)


@router.post("/quotations/preview", response_model=QuotationPreview)
async def preview_quotation(
    payload: QuotationPreviewRequest, principal: QuoteWriter, session: SessionDep
) -> QuotationPreview:
    """Calculate lines and totals on the server without saving anything."""
    return await service.preview_quotation(session, principal, payload.items)


@router.post("/quotations", response_model=QuotationDetail, status_code=status.HTTP_201_CREATED)
async def create_quotation(
    payload: QuotationCreate, principal: QuoteWriter, session: SessionDep
) -> QuotationDetail:
    return await service.create_quotation(session, principal, payload)


@router.get("/quotations/{quotation_id}", response_model=QuotationDetail)
async def get_quotation(
    quotation_id: uuid.UUID, principal: QuoteReader, session: SessionDep
) -> QuotationDetail:
    return await service.get_quotation(session, principal, quotation_id)


@router.patch("/quotations/{quotation_id}", response_model=QuotationDetail)
async def update_quotation(
    quotation_id: uuid.UUID, payload: QuotationUpdate, principal: QuoteWriter, session: SessionDep
) -> QuotationDetail:
    return await service.update_quotation(session, principal, quotation_id, payload)


@router.post("/quotations/{quotation_id}/submit-approval", response_model=QuotationDetail)
async def submit_for_approval(
    quotation_id: uuid.UUID, principal: QuoteWriter, session: SessionDep
) -> QuotationDetail:
    return await service.submit_for_approval(session, principal, quotation_id)


@router.post("/quotations/{quotation_id}/approve", response_model=QuotationDetail)
async def approve(
    quotation_id: uuid.UUID, principal: QuoteApprover, session: SessionDep
) -> QuotationDetail:
    return await service.approve(session, principal, quotation_id)


@router.post("/quotations/{quotation_id}/return-to-draft", response_model=QuotationDetail)
async def return_to_draft(
    quotation_id: uuid.UUID, principal: QuoteWriter, session: SessionDep
) -> QuotationDetail:
    return await service.return_to_draft(session, principal, quotation_id)


@router.post("/quotations/{quotation_id}/send", response_model=QuotationDetail)
async def send(
    quotation_id: uuid.UUID, principal: QuoteWriter, session: SessionDep
) -> QuotationDetail:
    return await service.send(session, principal, quotation_id)


@router.post(
    "/quotations/{quotation_id}/revise",
    response_model=QuotationDetail,
    status_code=status.HTTP_201_CREATED,
)
async def revise(
    quotation_id: uuid.UUID, principal: QuoteWriter, session: SessionDep
) -> QuotationDetail:
    """Start a new draft revision (same number) re-priced from today's catalogue."""
    return await service.revise(session, principal, quotation_id)


@router.post("/quotations/{quotation_id}/reject", response_model=QuotationDetail)
async def reject(
    quotation_id: uuid.UUID, payload: RejectRequest, principal: QuoteDecider, session: SessionDep
) -> QuotationDetail:
    return await service.reject(session, principal, quotation_id, payload.reason)


@router.post(
    "/quotations/{quotation_id}/accept",
    response_model=OrderDetail,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {
            "model": OrderDetail,
            "description": "Already accepted; the existing order is returned",
        }
    },
)
async def accept(
    quotation_id: uuid.UUID, principal: QuoteDecider, session: SessionDep, response: Response
) -> OrderDetail:
    order, created = await service.accept(session, principal, quotation_id)
    if not created:
        response.status_code = status.HTTP_200_OK
    return order


@router.get("/orders", response_model=OffsetPage[OrderListItem])
async def list_orders(
    principal: OrderReader,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    order_status: Annotated[OrderStatusFilter, Query(alias="status")] = "open",
    payment: PaymentFilter = "any",
    customer_id: uuid.UUID | None = None,
    sort: OrderSort = "created_at",
    direction: Annotated[Literal["asc", "desc"], Query(alias="dir")] = "desc",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> OffsetPage[OrderListItem]:
    """Admins see every order, a sales executive the orders from their own quotations, a
    customer only their own. `payment` filters on the status derived from recorded payments."""
    items, total = await service.list_orders(
        session,
        principal,
        service.OrderFilters(
            q=q,
            status=order_status,
            payment=payment,
            customer_id=customer_id,
            sort=sort,
            descending=direction == "desc",
            page=page,
            page_size=page_size,
        ),
    )
    return OffsetPage[OrderListItem](items=items, total=total, page=page, page_size=page_size)


@router.get("/orders/{order_id}", response_model=OrderDetail)
async def get_order(
    order_id: uuid.UUID, principal: OrderReader, session: SessionDep
) -> OrderDetail:
    return await service.get_order(session, principal, order_id)


@router.post("/orders/{order_id}/cancel", response_model=OrderDetail)
async def cancel_order(
    order_id: uuid.UUID, payload: CancelRequest, principal: OrderCanceller, session: SessionDep
) -> OrderDetail:
    return await service.cancel_order(session, principal, order_id, payload.reason)


@router.post("/orders/{order_id}/reserve-stock", response_model=OrderDetail)
async def reserve_stock(
    order_id: uuid.UUID, principal: OrderWriter, session: SessionDep
) -> OrderDetail:
    """Retry the all-or-nothing stock reservation for an order waiting for stock."""
    return await service.reserve_stock(session, principal, order_id)


@router.post("/orders/{order_id}/close", response_model=OrderDetail)
async def close_order(
    order_id: uuid.UUID, principal: OrderWriter, session: SessionDep
) -> OrderDetail:
    """Close an installed order. Only possible once payments cover the full total."""
    return await service.close_order(session, principal, order_id)


@router.post(
    "/orders/{order_id}/payments", response_model=PaymentRead, status_code=status.HTTP_201_CREATED
)
async def record_payment(
    order_id: uuid.UUID,
    payload: PaymentCreate,
    principal: PaymentWriter,
    session: SessionDep,
    response: Response,
    idempotency_key: IdempotencyKey = None,
) -> PaymentRead:
    """Record money already received and checked by staff. There is no online payment here:
    an order is never marked paid because someone clicked a button."""
    payment, created = await service.record_payment(
        session, principal, order_id, payload, idempotency_key
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return PaymentRead.model_validate(payment)


@router.post("/payments/{payment_id}/void", response_model=OrderDetail)
async def void_payment(
    payment_id: uuid.UUID, payload: VoidRequest, principal: PaymentVoider, session: SessionDep
) -> OrderDetail:
    return await service.void_payment(session, principal, payment_id, payload.reason)
