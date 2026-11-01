from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.core.schemas import InputModel, OutputModel
from app.core.validators import Email, IndianMobile, PasswordInput, PersonName

StaffRole = Literal["admin", "sales_executive", "technician"]


class RegisterRequest(InputModel):
    """Public sign-up creates a customer account only. Unknown fields (e.g. "role") are rejected."""

    email: Email
    full_name: PersonName
    phone: IndianMobile | None = None
    password: PasswordInput
    marketing_consent: bool = False


class LoginRequest(InputModel):
    email: Email
    password: PasswordInput


class ForgotPasswordRequest(InputModel):
    email: Email


class ResetPasswordRequest(InputModel):
    token: str = Field(min_length=20, max_length=100)
    password: PasswordInput


class MeResponse(OutputModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    permissions: list[str]
    customer_id: uuid.UUID | None


class StaffUserCreate(InputModel):
    email: Email
    full_name: PersonName
    role: StaffRole
    password: PasswordInput


class UserRoleUpdate(InputModel):
    role: StaffRole


class UserRead(OutputModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime
