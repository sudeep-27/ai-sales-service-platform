"""The product and service assistant (docs/AI_DESIGN.md §B, ADR-039).

One user message goes through, in order:

1. validation, the per-user rate limit and the per-conversation limit;
2. the safety check: repair-it-yourself requests and hazard reports get a fixed safe reply
   and never reach the model;
3. with an AI provider configured, enabled and within the monthly budget: the tool loop
   (`app.ai.assistant.loop`) with only the tools this user may use, then the grounding and
   safety checks on the answer; otherwise, or when the provider fails, **search mode**:
   the same catalogue and document tools run directly on the message and the reply says
   clearly that AI answers are unavailable.

The model is called outside any database transaction. Every call is recorded (redacted) in
`ai_interactions`; logs carry ids, counts and statuses, never message text.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from itertools import pairwise
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.assistant import loop
from app.ai.assistant.guards import (
    MAX_MESSAGE_CHARS,
    SafetyCheck,
    check_safety,
    clean_message,
    safety_reply,
)
from app.ai.assistant.prompts import PROMPT_VERSION, Audience, system_prompt, wrap_user
from app.ai.llm import usage
from app.ai.llm.client import LLMClient, Message, build_client
from app.ai.llm.redact import redact
from app.assistant import tools
from app.assistant.models import AssistantAction, Conversation
from app.assistant.models import Message as MessageRow
from app.assistant.schemas import (
    ActionRead,
    AssistantStatus,
    ConversationDetail,
    ConversationRead,
    Exchange,
    LinkRef,
    MessageRead,
    ProductCard,
    SourceRef,
)
from app.assistant.tools import ToolContext
from app.audit import service as audit
from app.catalog import service as catalog
from app.core.config import Settings
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError, PermissionDeniedError
from app.core.rate_limit import RateLimiter
from app.core.timeutil import today_ist, utcnow
from app.crm import lead_service
from app.identity.permissions import RoleName
from app.identity.principal import Principal
from app.tenancy.models import Organization

logger = structlog.get_logger(__name__)

HISTORY_PAIRS = 4
TITLE_CHARS = 60
TICKET_NUMBER = re.compile(r"\b[A-Za-z]{2}-\d{4}-\d{5}\b")

BLOCKED_TEXT = (
    "I couldn't verify every detail in my answer against our records, so I haven't shown it. "
    "Here is the verified information I found; for anything else, our sales team can help."
)
NOTICE_OFF = "AI answers are switched off, so I'm showing matching products and documents."
NOTICE_BUDGET = (
    "This month's AI allowance is used up, so I'm showing matching products and documents."
)
NOTICE_FAILED = (
    "The AI service is unavailable right now, so I'm showing matching products and documents "
    "instead. Please try again later for a full answer."
)
NOTICE_BLOCKED = (
    "An AI answer was withheld because it contained details, such as prices or dates, that "
    "could not be checked against our records."
)


# ---------------------------------------------------------------- runtime configuration


@dataclass(frozen=True, slots=True)
class Assistant:
    llm: LLMClient | None
    ai_enabled: bool
    call_timeout_seconds: float
    total_timeout_seconds: float
    max_rounds: int
    max_output_tokens: int
    monthly_token_budget: int
    rate_limit_enabled: bool
    messages_per_window: int
    window_seconds: int
    max_messages_per_conversation: int
    action_ttl_minutes: int


def build_assistant(settings: Settings, llm: LLMClient | None = None) -> Assistant:
    return Assistant(
        llm=llm if llm is not None else build_client(settings),
        ai_enabled=settings.assistant_ai_enabled,
        call_timeout_seconds=settings.assistant_call_timeout_seconds,
        total_timeout_seconds=settings.assistant_total_timeout_seconds,
        max_rounds=settings.assistant_max_tool_rounds,
        max_output_tokens=settings.assistant_max_output_tokens,
        monthly_token_budget=settings.llm_monthly_token_budget,
        rate_limit_enabled=settings.rate_limit_enabled,
        messages_per_window=settings.assistant_messages_per_window,
        window_seconds=settings.assistant_window_seconds,
        max_messages_per_conversation=settings.assistant_max_messages_per_conversation,
        action_ttl_minutes=settings.assistant_action_ttl_minutes,
    )


def _audience(principal: Principal) -> Audience:
    if principal.is_customer:
        return "customer"
    if principal.role is RoleName.TECHNICIAN:
        return "technician"
    return "staff"


async def status(
    session: AsyncSession, assistant: Assistant, principal: Principal
) -> AssistantStatus:
    names = [t.name for t in tools.tools_for(principal)]
    reason: str | None = None
    if assistant.llm is None:
        reason = "No AI provider is configured."
    elif not assistant.ai_enabled:
        reason = "AI answers are switched off."
    else:
        async with session.begin():
            used = await usage.tokens_this_month(session, principal.organization_id, utcnow())
        if used >= assistant.monthly_token_budget:
            reason = "This month's AI allowance is used up."
    return AssistantStatus(
        mode="search" if reason else "ai",
        reason=reason,
        model=assistant.llm.model if assistant.llm is not None and not reason else None,
        max_message_chars=MAX_MESSAGE_CHARS,
        tools=names,
    )


# ---------------------------------------------------------------- reading


def _action_read(action: AssistantAction, now: datetime) -> ActionRead:
    state = action.status
    if state == "pending" and action.expires_at <= now:
        state = "expired"
    reference = (action.result or {}).get("lead_number") if action.status == "confirmed" else None
    return ActionRead(
        id=action.id,
        kind=action.kind,
        summary=action.summary,
        status=state,
        expires_at=action.expires_at,
        reference=reference,
    )


def _message_read(
    message: MessageRow, actions: dict[uuid.UUID, AssistantAction], now: datetime
) -> MessageRead:
    action = actions.get(message.action_id) if message.action_id else None
    return MessageRead(
        id=message.id,
        role=message.role,
        content=message.content,
        mode=message.mode,
        notice=message.notice,
        products=[ProductCard.model_validate(p) for p in message.products],
        sources=[SourceRef.model_validate(s) for s in message.sources],
        follow_ups=list(message.follow_ups),
        links=[LinkRef.model_validate(link) for link in message.links],
        action=_action_read(action, now) if action is not None else None,
        created_at=message.created_at,
    )


async def _conversation(
    session: AsyncSession, principal: Principal, conversation_id: uuid.UUID, *, lock: bool = False
) -> Conversation:
    """The user's own conversation; anyone else's answers 404 (admins included)."""
    query = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.organization_id == principal.organization_id,
        Conversation.user_id == principal.user_id,
    )
    if lock:
        query = query.with_for_update()
    conversation = (await session.execute(query)).scalar_one_or_none()
    if conversation is None:
        raise NotFoundError("Conversation not found.", code="CONVERSATION_NOT_FOUND")
    return conversation


async def _actions(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, AssistantAction]:
    if not ids:
        return {}
    rows = (
        await session.execute(select(AssistantAction).where(AssistantAction.id.in_(ids)))
    ).scalars()
    return {a.id: a for a in rows}


async def list_conversations(session: AsyncSession, principal: Principal) -> list[ConversationRead]:
    async with session.begin():
        rows = (
            await session.execute(
                select(Conversation)
                .where(
                    Conversation.organization_id == principal.organization_id,
                    Conversation.user_id == principal.user_id,
                )
                .order_by(Conversation.updated_at.desc(), Conversation.id)
                .limit(30)
            )
        ).scalars()
        return [ConversationRead.model_validate(c) for c in rows]


async def get_conversation(
    session: AsyncSession, principal: Principal, conversation_id: uuid.UUID
) -> ConversationDetail:
    now = utcnow()
    async with session.begin():
        conversation = await _conversation(session, principal, conversation_id)
        messages = list(
            (
                await session.execute(
                    select(MessageRow)
                    .where(MessageRow.conversation_id == conversation.id)
                    .order_by(MessageRow.created_at, MessageRow.id)
                )
            ).scalars()
        )
        actions = await _actions(session, [m.action_id for m in messages if m.action_id])
        return ConversationDetail(
            **ConversationRead.model_validate(conversation).model_dump(),
            messages=[_message_read(m, actions, now) for m in messages],
        )


async def delete_conversation(
    session: AsyncSession, principal: Principal, conversation_id: uuid.UUID
) -> None:
    """Delete a conversation with its messages (a confirmed enquiry's lead is kept)."""
    async with session.begin():
        conversation = await _conversation(session, principal, conversation_id, lock=True)
        await session.delete(conversation)


# ---------------------------------------------------------------- answering


@dataclass(slots=True)
class _Draft:
    content: str
    mode: str
    notice: str | None = None
    product_ids: list[str] = field(default_factory=list)
    source_ids: list[str] = field(default_factory=list)
    follow_ups: list[str] = field(default_factory=list)
    action_id: uuid.UUID | None = None
    result: loop.LoopResult | None = None


@dataclass(frozen=True, slots=True)
class _Turn:
    """What the reply needs from the conversation, read before the model is called."""

    history: list[Message]
    trusted: list[str]
    user_texts: list[str]
    business: str
    within_budget: bool


def _title(text: str) -> str:
    title = " ".join(text.split())
    return title if len(title) <= TITLE_CHARS else title[: TITLE_CHARS - 1].rstrip() + "…"


def _history(
    rows: list[MessageRow], names: list[str]
) -> tuple[list[Message], list[str], list[str]]:
    """The last answered exchanges (user message followed by an AI answer) for the model,
    plus earlier verified answers and the user's words for the grounding check."""
    pairs: list[tuple[MessageRow, MessageRow]] = []
    for previous, current in pairwise(rows):
        if previous.role == "user" and current.role == "assistant" and current.mode == "ai":
            pairs.append((previous, current))
    pairs = pairs[-HISTORY_PAIRS:]
    history: list[Message] = []
    trusted: list[str] = []
    for user, answer in pairs:
        history.append({"role": "user", "content": wrap_user(redact(user.content, names))})
        history.append({"role": "assistant", "content": answer.content})
        trusted.append(answer.content)
        trusted.extend(str(p) for p in answer.products)
    user_texts = [m.content for m in rows if m.role == "user"]
    return history, trusted, user_texts


def _safety_draft(check: SafetyCheck, principal: Principal, ctx: ToolContext) -> _Draft:
    if principal.can("ticket:create"):
        ctx.link("Raise a service ticket", "/app/tickets/new")
    return _Draft(content=safety_reply(check), mode="safety")


def _found_text(text: str, products: int, sources: int, tickets: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for ticket in tickets[:3]:
        status = str(ticket.get("status", "")).replace("_", " ")
        parts.append(f"Ticket {ticket.get('ticket_number')} is {status}.")
    if products or sources:
        found = []
        if products:
            found.append(f"{products} product{'s' if products != 1 else ''}")
        if sources:
            found.append(f"{sources} passage{'s' if sources != 1 else ''} from approved documents")
        parts.append(f"For “{_title(text)}” I found {' and '.join(found)}.")
    if not parts:
        return (
            "I couldn't find products or approved documents matching that. Try other words, "
            "use the guided recommendation, or contact our sales team."
        )
    return " ".join(parts)


async def _search_mode(ctx: ToolContext, text: str, *, mode: str, notice: str) -> _Draft:
    """Without AI: run the catalogue, document and ticket tools directly on the message."""
    query = text[:200]
    product_ids: list[str] = []
    source_ids: list[str] = []
    tickets: list[dict[str, Any]] = []
    number = TICKET_NUMBER.search(text)
    if number:
        found = await tools.execute(ctx, "my_tickets", {"ticket_number": number.group(0)})
        tickets = list(found.data.get("tickets", [])) if not found.is_error else []
    products = await tools.execute(
        ctx, "search_products", {"query": query, "category": tools.infer_category(text), "limit": 4}
    )
    if not products.is_error:
        product_ids = list(products.product_ids)
    if len(query.strip()) >= 2:
        docs = await tools.execute(ctx, "search_documents", {"query": query})
        if not docs.is_error:
            source_ids = list(docs.source_ids[:3])
    return _Draft(
        content=_found_text(text, len(product_ids), len(source_ids), tickets),
        mode=mode,
        notice=notice,
        product_ids=product_ids,
        source_ids=source_ids,
    )


async def _answer(
    assistant: Assistant, ctx: ToolContext, principal: Principal, text: str, turn: _Turn
) -> _Draft:
    check = check_safety(text)
    if check.triggered:
        return _safety_draft(check, principal, ctx)
    llm = assistant.llm
    if llm is None or not assistant.ai_enabled:
        return await _search_mode(ctx, text, mode="search", notice=NOTICE_OFF)
    if not turn.within_budget:
        return await _search_mode(ctx, text, mode="search", notice=NOTICE_BUDGET)

    async def execute(name: str, payload: dict[str, Any]) -> loop.ToolOutcome:
        return await tools.execute(ctx, name, payload)

    names = [principal.full_name]
    result = await loop.run(
        llm,
        system=system_prompt(_audience(principal), turn.business, today_ist().isoformat()),
        history=turn.history,
        user_text=redact(text, names),
        tools=[t.spec() for t in tools.tools_for(principal)],
        execute=execute,
        evidence_texts=turn.trusted,
        user_texts=turn.user_texts,
        max_rounds=assistant.max_rounds,
        max_tokens=assistant.max_output_tokens,
        call_timeout_seconds=assistant.call_timeout_seconds,
        total_timeout_seconds=assistant.total_timeout_seconds,
    )
    action_id = ctx.actions[-1] if ctx.actions else None
    reply = result.reply
    if result.status == "ok" and reply is not None:
        return _Draft(
            content=reply.message,
            mode="ai",
            product_ids=list(reply.product_ids),
            source_ids=list(reply.source_ids),
            follow_ups=list(reply.follow_ups),
            action_id=action_id,
            result=result,
        )
    if result.status == "blocked":
        return _Draft(
            content=BLOCKED_TEXT,
            mode="blocked",
            notice=NOTICE_BLOCKED,
            product_ids=result.product_ids[:4],
            source_ids=result.source_ids[:3],
            action_id=action_id,
            result=result,
        )
    if result.status == "unsafe":
        draft = _safety_draft(SafetyCheck(hazards=(), diy_request=True), principal, ctx)
        draft.result = result
        return draft
    draft = await _search_mode(ctx, text, mode="fallback", notice=NOTICE_FAILED)
    draft.action_id = action_id
    draft.result = result
    return draft


async def _record(
    session: AsyncSession,
    assistant: Assistant,
    principal: Principal,
    conversation_id: uuid.UUID,
    redacted_text: str,
    draft: _Draft,
) -> uuid.UUID | None:
    result = draft.result
    if result is None or assistant.llm is None:
        return None
    reply = result.reply
    error = result.error
    if result.status == "blocked":
        error = "Untraceable claims: " + "; ".join(result.untraceable)[:400]
    elif result.status == "unsafe":
        error = "The answer looked like repair instructions for electrical equipment."
    interaction = usage.record(
        session,
        organization_id=principal.organization_id,
        feature="assistant",
        provider=assistant.llm.provider,
        model=result.model or assistant.llm.model,
        prompt_version=PROMPT_VERSION,
        status=result.status,
        request_redacted={
            "message": redacted_text,
            "tools_offered": [t.name for t in tools.tools_for(principal)],
        },
        response={
            "message": reply.message if reply else None,
            "product_ids": list(reply.product_ids) if reply else [],
            "source_ids": list(reply.source_ids) if reply else [],
            "tools": [{"name": t.name, "ok": t.ok} for t in result.tools],
            "rounds": result.rounds,
        },
        error=None if result.status == "ok" else (error or result.status),
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        latency_ms=result.latency_ms,
        entity_type="assistant_conversation",
        entity_id=conversation_id,
    )
    await session.flush()  # the id is assigned on flush; the reply message refers to it
    return interaction.id


async def send(
    session: AsyncSession,
    assistant: Assistant,
    limiter: RateLimiter,
    principal: Principal,
    conversation_id: uuid.UUID | None,
    content: str,
) -> Exchange:
    text = clean_message(content)
    if not text:
        raise BusinessRuleError("Type a message first.", code="EMPTY_MESSAGE")
    if assistant.rate_limit_enabled:
        limiter.hit(
            f"assistant:{principal.user_id}",
            assistant.messages_per_window,
            assistant.window_seconds,
        )
    names = [principal.full_name]
    now = utcnow()
    async with session.begin():
        if conversation_id is None:
            conversation = Conversation(
                organization_id=principal.organization_id,
                user_id=principal.user_id,
                title=_title(text),
            )
            session.add(conversation)
            await session.flush()
            rows: list[MessageRow] = []
        else:
            conversation = await _conversation(session, principal, conversation_id, lock=True)
            rows = list(
                (
                    await session.execute(
                        select(MessageRow)
                        .where(MessageRow.conversation_id == conversation.id)
                        .order_by(MessageRow.created_at, MessageRow.id)
                    )
                ).scalars()
            )
            if sum(1 for m in rows if m.role == "user") >= assistant.max_messages_per_conversation:
                raise BusinessRuleError(
                    "This conversation is full. Start a new one to continue.",
                    code="CONVERSATION_FULL",
                )
        user_message = MessageRow(
            organization_id=principal.organization_id,
            conversation_id=conversation.id,
            role="user",
            content=text,
        )
        session.add(user_message)
        conversation.message_count += 1
        conversation.updated_at = now
        business = (
            await session.execute(
                select(Organization.name).where(Organization.id == principal.organization_id)
            )
        ).scalar_one()
        within_budget = assistant.llm is not None and (
            await usage.tokens_this_month(session, principal.organization_id, now)
            < assistant.monthly_token_budget
        )
        await session.flush()
        history, trusted, user_texts = _history(rows[-(HISTORY_PAIRS * 4) :], names)
        user_read = _message_read(user_message, {}, now)
    conversation_id = conversation.id

    ctx = ToolContext(
        session=session,
        principal=principal,
        conversation_id=conversation_id,
        action_ttl_minutes=assistant.action_ttl_minutes,
    )
    turn = _Turn(history, trusted, user_texts, business, within_budget)
    draft = await _answer(assistant, ctx, principal, text, turn)

    finished = utcnow()
    async with session.begin():
        interaction_id = await _record(
            session, assistant, principal, conversation_id, redact(text, names), draft
        )
        reply = MessageRow(
            organization_id=principal.organization_id,
            conversation_id=conversation_id,
            role="assistant",
            content=draft.content[:4000],
            mode=draft.mode,
            notice=draft.notice,
            products=[
                ctx.cards[p].model_dump(mode="json") for p in draft.product_ids if p in ctx.cards
            ],
            sources=[
                ctx.sources[s].model_dump(mode="json") for s in draft.source_ids if s in ctx.sources
            ],
            follow_ups=draft.follow_ups,
            links=[link.model_dump() for link in ctx.links],
            tools=[
                {"name": t.name, "ok": t.ok} for t in (draft.result.tools if draft.result else [])
            ],
            action_id=draft.action_id,
            interaction_id=interaction_id,
        )
        session.add(reply)
        conversation = await _conversation(session, principal, conversation_id, lock=True)
        conversation.message_count += 1
        conversation.updated_at = finished
        await session.flush()
        actions = await _actions(session, [draft.action_id] if draft.action_id else [])
        exchange = Exchange(
            conversation=ConversationRead.model_validate(conversation),
            user_message=user_read,
            reply=_message_read(reply, actions, finished),
        )
    result = draft.result
    logger.info(
        "assistant_reply",
        conversation_id=str(conversation_id),
        mode=draft.mode,
        status=result.status if result else None,
        rounds=result.rounds if result else 0,
        tools=[t.name for t in result.tools] if result else [],
        input_tokens=result.input_tokens if result else 0,
        output_tokens=result.output_tokens if result else 0,
        latency_ms=result.latency_ms if result else 0,
    )
    return exchange


# ---------------------------------------------------------------- confirmable actions


async def _own_action(
    session: AsyncSession, principal: Principal, action_id: uuid.UUID
) -> AssistantAction:
    action = (
        await session.execute(
            select(AssistantAction)
            .where(
                AssistantAction.id == action_id,
                AssistantAction.organization_id == principal.organization_id,
                AssistantAction.user_id == principal.user_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if action is None:
        raise NotFoundError("Action not found.", code="ACTION_NOT_FOUND")
    return action


async def confirm_action(
    session: AsyncSession, principal: Principal, action_id: uuid.UUID
) -> ActionRead:
    """Send a prepared enquiry: it becomes a lead (or a note on the customer's open lead in
    that category) for the sales team. Safe to repeat."""
    now = utcnow()
    async with session.begin():
        action = await _own_action(session, principal, action_id)
        if action.status == "confirmed":
            return _action_read(action, now)
        if action.status == "cancelled":
            raise ConflictError("This enquiry was cancelled.", code="ACTION_CANCELLED")
        if action.expires_at <= now:
            raise BusinessRuleError(
                "This enquiry has expired. Ask the assistant to prepare it again.",
                code="ACTION_EXPIRED",
            )
        if not principal.is_customer or principal.customer_id is None:
            raise PermissionDeniedError("Only customers send enquiries.", code="CUSTOMERS_ONLY")
        payload = action.payload
        products = await catalog.product_facts_in_tx(
            session, principal.organization_id, list(payload.get("product_ids") or [])
        )
        names = ", ".join(p.name for p in products)
        summary = f"Enquiry from the assistant: {' '.join(str(payload['requirement']).split())}"
        if names:
            summary += f" Products discussed: {names}."
        lead = await lead_service.quote_request(
            session,
            principal,
            customer_id=principal.customer_id,
            category_id=uuid.UUID(str(payload["category_id"])),
            estimated_value=sum((p.price for p in products), Decimal("0")) if products else None,
            summary=summary[:900],
            notes=payload.get("contact_preference") or None,
            source="assistant",
        )
        action.status = "confirmed"
        action.decided_at = now
        action.result = {"lead_id": str(lead.id), "lead_number": lead.lead_number}
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="assistant.enquiry_confirmed",
            entity_type="assistant_action",
            entity_id=action.id,
            actor=principal,
            after={"lead_number": lead.lead_number},
        )
        await session.flush()
        return _action_read(action, now)


async def cancel_action(
    session: AsyncSession, principal: Principal, action_id: uuid.UUID
) -> ActionRead:
    now = utcnow()
    async with session.begin():
        action = await _own_action(session, principal, action_id)
        if action.status == "confirmed":
            raise ConflictError("This enquiry was already sent.", code="ACTION_CONFIRMED")
        if action.status == "pending":
            action.status = "cancelled"
            action.decided_at = now
            await session.flush()
        return _action_read(action, now)
