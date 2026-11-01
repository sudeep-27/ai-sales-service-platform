"""Record-level access rules for visits and installed products (docs/PRD.md §5).

Admins see every visit; a sales executive the installation visits for orders they can see
plus all service and maintenance visits; a technician only visits they are on the crew of;
a customer only their own. Records outside that scope answer 404.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, exists, false, or_, select

from app.fieldservice.models import Appointment, AppointmentTechnician, InstalledAsset
from app.fieldservice.schemas import VisitAction
from app.fieldservice.states import VisitStatus
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.sales.models import Order
from app.sales.policies import scope_orders


def on_crew_clause(principal: Principal) -> Any:
    return exists().where(
        AppointmentTechnician.appointment_id == Appointment.id,
        AppointmentTechnician.technician_id == principal.user_id,
    )


def scope_visits[S: Select[Any]](query: S, principal: Principal) -> S:
    """Limit any query that selects from `appointments` to the rows `principal` may see."""
    query = query.where(Appointment.organization_id == principal.organization_id)
    if principal.role is RoleName.ADMIN:
        return query
    if principal.role is RoleName.SALES_EXECUTIVE:
        # installation visits of their own orders; service and maintenance visits are
        # shared work (sales see every ticket and installed product)
        visible_orders = scope_orders(select(Order.id), principal)
        return query.where(
            or_(Appointment.order_id.in_(visible_orders), Appointment.order_id.is_(None))
        )
    if principal.role is RoleName.TECHNICIAN:
        return query.where(on_crew_clause(principal))
    if principal.role is RoleName.CUSTOMER and principal.customer_id is not None:
        return query.where(Appointment.customer_id == principal.customer_id)
    return query.where(false())


def scope_assets[S: Select[Any]](query: S, principal: Principal) -> S:
    query = query.where(InstalledAsset.organization_id == principal.organization_id)
    if principal.role in (RoleName.ADMIN, RoleName.SALES_EXECUTIVE):
        return query
    if principal.role is RoleName.CUSTOMER and principal.customer_id is not None:
        return query.where(InstalledAsset.customer_id == principal.customer_id)
    return query.where(false())


def can_work_on(principal: Principal, *, on_crew: bool) -> bool:
    """Progress and completion: a technician on the crew, or an admin covering for them."""
    return principal.can("appointment:work") and (on_crew or principal.is_admin)


def visit_actions(principal: Principal, status: str, *, on_crew: bool) -> list[VisitAction]:
    """What `principal` may do with a (visible) visit right now, for showing buttons only."""
    current = VisitStatus(status)
    actions: list[VisitAction] = []
    if principal.can("appointment:write"):
        if current is VisitStatus.SCHEDULED:
            actions.append("reschedule")
        if current in (VisitStatus.SCHEDULED, VisitStatus.EN_ROUTE):
            actions.append("cancel")
    if can_work_on(principal, on_crew=on_crew):
        if current is VisitStatus.SCHEDULED:
            actions.append("en_route")
        if current in (VisitStatus.SCHEDULED, VisitStatus.EN_ROUTE):
            actions.append("start")
        if current is VisitStatus.IN_PROGRESS:
            actions.extend(("complete", "revisit"))
    return actions
