from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import StringConstraints, model_validator

from app.core.schemas import InputModel, OutputModel
from app.core.validators import Email, IndianMobile, PersonName


class CustomerCreate(InputModel):
    type: Literal["individual", "business"] = "individual"
    full_name: PersonName
    company_name: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)] | None
    ) = None
    email: Email | None = None
    phone: IndianMobile | None = None
    gstin: Annotated[str, StringConstraints(pattern=r"^[0-9]{2}[A-Z0-9]{13}$")] | None = None
    notes: Annotated[str, StringConstraints(max_length=2000)] | None = None

    @model_validator(mode="after")
    def _contact(self) -> CustomerCreate:
        if self.email is None and self.phone is None:
            raise ValueError("Provide a phone number or an email address.")
        return self


class CustomerRead(OutputModel):
    id: uuid.UUID
    type: str
    full_name: str
    company_name: str | None
    email: str | None
    phone: str | None
    gstin: str | None
    created_at: datetime
