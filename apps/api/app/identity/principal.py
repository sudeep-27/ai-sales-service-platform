"""The authenticated caller, resolved server-side from the session on every request."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from app.identity.permissions import RoleName


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: uuid.UUID
    organization_id: uuid.UUID
    session_id: uuid.UUID
    email: str
    full_name: str
    role: RoleName
    permissions: frozenset[str] = field(default_factory=frozenset)
    #: Set for customer accounts: the only customer record they may access.
    customer_id: uuid.UUID | None = None

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    @property
    def is_admin(self) -> bool:
        return self.role is RoleName.ADMIN

    @property
    def is_customer(self) -> bool:
        return self.role is RoleName.CUSTOMER
