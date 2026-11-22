"""Role → permission matrix (docs/PRD.md §5). The source of truth; seeded into the
role_permissions table by the bootstrap so the database and the code agree."""

from __future__ import annotations

from enum import StrEnum


class RoleName(StrEnum):
    ADMIN = "admin"
    SALES_EXECUTIVE = "sales_executive"
    TECHNICIAN = "technician"
    CUSTOMER = "customer"


ALL_PERMISSIONS: frozenset[str] = frozenset(
    {
        "user:manage",
        "audit:read",
        "catalog:manage",
        "inventory:read",
        "inventory:manage",
        "customer:read",
        "customer:write",
        "lead:read",
        "lead:write",
        "lead:assign",
        "quotation:read",
        "quotation:write",
        "quotation:approve",
        "quotation:decide",
        "order:read",
        "order:write",
        "order:cancel",
        "payment:write",
        "payment:void",
        "appointment:read",
        "appointment:write",
        "appointment:work",
        "asset:read",
        "ticket:read",
        "ticket:create",
        "ticket:assign",
        "ticket:work",
        "recommendation:run",
        "report:read",
        "assistant:use",
        "knowledge:manage",
        "feedback:submit",
        "feedback:read",
    }
)

ROLE_PERMISSIONS: dict[RoleName, frozenset[str]] = {
    RoleName.ADMIN: ALL_PERMISSIONS,
    RoleName.SALES_EXECUTIVE: frozenset(
        {
            "inventory:read",
            "customer:read",
            "customer:write",
            "lead:read",
            "lead:write",
            "quotation:read",
            "quotation:write",
            # record a customer's decision on their behalf (own quotations only)
            "quotation:decide",
            "order:read",
            "order:write",
            "payment:write",
            # book installation visits for their own orders; see installed products
            "appointment:read",
            "appointment:write",
            "asset:read",
            # raise tickets for customers and follow them; assignment is an admin decision
            "ticket:read",
            "ticket:create",
            # run recommendations with customers (runs they made or on leads they can see)
            "recommendation:run",
            "assistant:use",
            "feedback:read",
        }
    ),
    # Technicians see stock and the visits they are on (customer name, address and what to
    # install, never prices); no quotation, order or payment access.
    RoleName.TECHNICIAN: frozenset(
        {
            "inventory:read",
            "appointment:read",
            "appointment:work",
            "ticket:read",
            "ticket:work",
            "assistant:use",
        }
    ),
    # Customers act on their own records only (enforced by record-level policies).
    RoleName.CUSTOMER: frozenset(
        {
            "quotation:read",
            "quotation:decide",
            "order:read",
            "appointment:read",
            "asset:read",
            "ticket:read",
            "ticket:create",
            "recommendation:run",
            "assistant:use",
            "feedback:submit",
        }
    ),
}

STAFF_ROLES = frozenset({RoleName.ADMIN, RoleName.SALES_EXECUTIVE, RoleName.TECHNICIAN})

ROLE_DESCRIPTIONS: dict[RoleName, str] = {
    RoleName.ADMIN: "Business owner or manager with full access",
    RoleName.SALES_EXECUTIVE: "Works leads, quotations and orders they own",
    RoleName.TECHNICIAN: "Installs and services equipment",
    RoleName.CUSTOMER: "Customer portal account",
}
