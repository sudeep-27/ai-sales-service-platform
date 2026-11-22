"""Assistant API shapes (docs/API_SPECIFICATION.md, Assistant).

Product cards and their prices come from the catalogue (snapshots taken when the answer
was given), never from the model's text.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import Field

from app.ai.assistant.guards import MAX_MESSAGE_CHARS
from app.core.money import Money
from app.core.schemas import InputModel, OutputModel


class MessageCreate(InputModel):
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class ProductCard(OutputModel):
    id: uuid.UUID
    sku: str
    name: str
    brand: str | None
    category: str
    category_name: str
    price: Money
    tax_rate: Money
    installation_required: bool
    installation_charge: Money
    warranty_months: int
    availability: str = Field(description="in_stock, low_stock, out_of_stock or available")
    #: Staff only (customers see the availability label).
    available_units: int | None
    #: Up to four labelled specifications, as stored in the catalogue.
    highlights: list[str]


class SourceRef(OutputModel):
    id: str
    title: str
    heading: str
    version: str
    excerpt: str


class LinkRef(OutputModel):
    label: str
    href: str


class ActionRead(OutputModel):
    id: uuid.UUID
    kind: str
    summary: str
    #: pending | confirmed | cancelled | expired
    status: str
    expires_at: datetime
    #: For a confirmed enquiry: the lead number our team follows up.
    reference: str | None


class MessageRead(OutputModel):
    id: uuid.UUID
    role: str = Field(description="user or assistant")
    content: str
    #: Assistant messages: ai (AI answer), search (AI off: search results), safety (fixed
    #: safety reply), fallback (AI failed: search results), blocked (AI answer withheld).
    mode: str | None
    notice: str | None
    products: list[ProductCard]
    sources: list[SourceRef]
    follow_ups: list[str]
    links: list[LinkRef]
    action: ActionRead | None
    created_at: datetime


class ConversationRead(OutputModel):
    id: uuid.UUID
    title: str
    message_count: int
    created_at: datetime
    updated_at: datetime


class ConversationDetail(ConversationRead):
    messages: list[MessageRead]


class Exchange(OutputModel):
    """The user's message and the assistant's reply, with the updated conversation."""

    conversation: ConversationRead
    user_message: MessageRead
    reply: MessageRead


class AssistantStatus(OutputModel):
    #: ai: answers come from the AI model with tools; search: AI is off or unavailable and
    #: the assistant shows matching products and documents instead.
    mode: str = Field(description="ai or search")
    reason: str | None
    model: str | None
    max_message_chars: int
    tools: list[str]
