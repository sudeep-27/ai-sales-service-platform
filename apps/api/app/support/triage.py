"""Ticket triage: suggest a category, urgency (as a priority) and a short summary for each
ticket, with the AI model when one is configured and the rule-based classifier otherwise
(docs/AI_DESIGN.md §C, ADR-033).

AI never blocks a ticket: the ticket is committed first, the provider is called outside any
database transaction, and every failure falls back to the rules (with the reason stored).
Suggestions are stored separately from the ticket; staff decide whether to apply them.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import usage
from app.ai.llm.client import LLMClient, LLMError, ToolCall, build_client
from app.ai.triage.llm import PROMPT_VERSION, InvalidAnswerError, build_prompt, classify_with_llm
from app.ai.triage.rules import RULES_VERSION, Suggestion, classify_by_rules
from app.core.config import Settings
from app.core.db import Database
from app.core.timeutil import today_ist, utcnow
from app.crm.models import Customer
from app.fieldservice import service as fieldservice
from app.support.models import ServiceTicket, TicketTriage

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Triager:
    llm: LLMClient | None
    timeout_seconds: float
    monthly_token_budget: int

    @property
    def uses_llm(self) -> bool:
        return self.llm is not None


def build_triager(settings: Settings) -> Triager:
    return Triager(
        llm=build_client(settings),
        timeout_seconds=settings.llm_timeout_seconds,
        monthly_token_budget=settings.llm_monthly_token_budget,
    )


@dataclass(frozen=True, slots=True)
class _Complaint:
    subject: str
    description: str
    product: str | None
    customer_name: str


async def run(
    session: AsyncSession,
    triager: Triager,
    organization_id: uuid.UUID,
    ticket_id: uuid.UUID,
    *,
    actor_id: uuid.UUID | None = None,
) -> None:
    """Triage one ticket and store the suggestion. Raises nothing for AI problems."""
    now = utcnow()
    async with session.begin():
        row = (
            await session.execute(
                select(ServiceTicket, Customer.full_name)
                .join(Customer, Customer.id == ServiceTicket.customer_id)
                .where(
                    ServiceTicket.id == ticket_id,
                    ServiceTicket.organization_id == organization_id,
                )
            )
        ).first()
        if row is None:
            return
        ticket, customer_name = row
        brief = (
            await fieldservice.asset_brief(session, organization_id, ticket.asset_id, today_ist())
            if ticket.asset_id is not None
            else None
        )
        complaint = _Complaint(
            subject=ticket.subject,
            description=ticket.description,
            product=brief.product_name if brief else None,
            customer_name=customer_name,
        )
        within_budget = triager.llm is not None and (
            await usage.tokens_this_month(session, organization_id, now)
            < triager.monthly_token_budget
        )

    suggestion: Suggestion | None = None
    call: ToolCall | None = None
    status: str | None = None
    error: str | None = None
    fallback_reason: str | None = None
    prompt = ""
    if triager.llm is not None and within_budget:
        prompt = build_prompt(
            complaint.subject, complaint.description, complaint.product, [complaint.customer_name]
        )
        try:
            suggestion, call, prompt = await classify_with_llm(
                triager.llm,
                subject=complaint.subject,
                description=complaint.description,
                product=complaint.product,
                customer_names=[complaint.customer_name],
                timeout_seconds=triager.timeout_seconds,
            )
            status = "ok"
        except InvalidAnswerError as exc:
            status, error = "invalid", str(exc)
            fallback_reason = "The AI answer was not usable, so the rules were used."
        except LLMError as exc:
            status, error = "error", str(exc)
            fallback_reason = "The AI service did not answer, so the rules were used."
        except Exception as exc:  # never let an AI problem break ticket handling
            logger.exception("triage_llm_failed", ticket_id=str(ticket_id))
            status, error = "error", f"{type(exc).__name__}"
            fallback_reason = "The AI service failed, so the rules were used."
    elif triager.llm is not None:
        fallback_reason = "This month's AI budget is used up, so the rules were used."
    if suggestion is None:
        suggestion = classify_by_rules(complaint.subject, complaint.description)

    async with session.begin():
        interaction_id: uuid.UUID | None = None
        if status is not None and triager.llm is not None:
            interaction = usage.record(
                session,
                organization_id=organization_id,
                feature="triage",
                provider=triager.llm.provider,
                model=call.model if call else triager.llm.model,
                prompt_version=PROMPT_VERSION,
                status=status,
                request_redacted={"prompt": prompt},
                response=call.data if call else None,
                error=error,
                input_tokens=call.input_tokens if call else 0,
                output_tokens=call.output_tokens if call else 0,
                latency_ms=call.latency_ms if call else None,
                entity_type="ticket",
                entity_id=ticket_id,
            )
            await session.flush()
            interaction_id = interaction.id
        used_llm = suggestion.source == "llm" and call is not None
        session.add(
            TicketTriage(
                organization_id=organization_id,
                ticket_id=ticket_id,
                source="llm" if used_llm else "rules",
                category=suggestion.category,
                urgency=suggestion.urgency,
                suggested_priority=suggestion.suggested_priority,
                summary=suggestion.summary[:600],
                confidence=Decimal(str(suggestion.confidence)),
                symptoms=list(suggestion.symptoms),
                safety_terms=list(suggestion.safety_terms),
                needs_review=suggestion.needs_review,
                model=call.model if used_llm and call else None,
                prompt_version=PROMPT_VERSION if used_llm else RULES_VERSION,
                fallback_reason=fallback_reason,
                interaction_id=interaction_id if used_llm else None,
                created_by=actor_id,
            )
        )


async def run_safely(
    session: AsyncSession, triager: Triager, organization_id: uuid.UUID, ticket_id: uuid.UUID
) -> None:
    """Triage right after the ticket was created; a failure is logged, never raised."""
    try:
        await run(session, triager, organization_id, ticket_id)
    except Exception:
        logger.exception("triage_failed", ticket_id=str(ticket_id))


async def run_in_background(
    db: Database, triager: Triager, organization_id: uuid.UUID, ticket_id: uuid.UUID
) -> None:
    """For AI triage after the response has been sent (its own database session)."""
    async with db.session_factory() as session:
        await run_safely(session, triager, organization_id, ticket_id)
