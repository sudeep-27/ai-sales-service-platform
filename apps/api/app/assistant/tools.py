"""The only operations the assistant's model may ask for (docs/AI_DESIGN.md §B, ADR-039).

Each tool has a strict input schema, a permission the signed-in user must hold, and a
handler that calls the owning module's service, so the same validation, record-level
policies, current prices and stock apply as everywhere else. There is no free SQL, no
generic API access and no tool that changes an order. The one tool that leads to a change
(`draft_enquiry`) only prepares an action; it happens when the user presses Confirm.

What tools return is what the model may talk about; product cards and sources shown to
the user are built here from the same data, not from the model's text.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from app.ai.assistant.loop import ToolOutcome
from app.ai.llm.client import ToolSpec
from app.ai.llm.redact import redact
from app.assistant.models import AssistantAction
from app.assistant.schemas import LinkRef, ProductCard, SourceRef
from app.catalog import service as catalog
from app.catalog.service import ProductFacts
from app.core.errors import AppError
from app.core.schemas import InputModel
from app.core.timeutil import utcnow
from app.identity.principal import Principal
from app.knowledge import service as knowledge
from app.recommendations import service as recommendations
from app.recommendations.schemas import RunCreate, RunDetail
from app.sales import service as sales
from app.sales.schemas import QuotationLineIn
from app.support import service as support

Category = Literal["solar", "cctv", "purifier"]
DocCategory = Literal["general", "solar", "cctv", "purifier"]
ProductRef = Annotated[str, StringConstraints(min_length=1, max_length=64)]
TicketNumber = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{2}-\d{4}-\d{5}$")]

PRICE_NOTE = (
    "Prices are current catalogue prices excluding GST (tax_rate_percent is added on top). "
    "They are indicative: the final price is in a quotation after a site survey."
)
_CATEGORY_WORDS: dict[str, Category] = {
    "solar": "solar",
    "panel": "solar",
    "panels": "solar",
    "inverter": "solar",
    "rooftop": "solar",
    "cctv": "cctv",
    "camera": "cctv",
    "cameras": "cctv",
    "dvr": "cctv",
    "nvr": "cctv",
    "purifier": "purifier",
    "purifiers": "purifier",
    "ro": "purifier",
    "water": "purifier",
}
_IGNORED = frozenset(
    {
        "a", "an", "and", "the", "for", "with", "my", "me", "i", "is", "are", "to", "of", "in",
        "on", "what", "which", "best", "good", "need", "want", "looking", "show", "find", "any",
        "please", "some", "options", "option", "products", "product", "price", "cost", "under",
        "below", "about", "home", "house", "system", "you", "have", "do", "can", "get",
    }
)  # fmt: skip


@dataclass(slots=True)
class ToolContext:
    session: Any  # AsyncSession; kept loose so the handlers stay simple to fake
    principal: Principal
    conversation_id: uuid.UUID
    action_ttl_minutes: int
    cards: dict[str, ProductCard] = field(default_factory=dict)
    sources: dict[str, SourceRef] = field(default_factory=dict)
    links: list[LinkRef] = field(default_factory=list)
    actions: list[uuid.UUID] = field(default_factory=list)

    @property
    def is_staff(self) -> bool:
        return not self.principal.is_customer

    def link(self, label: str, href: str) -> None:
        if all(existing.href != href for existing in self.links):
            self.links.append(LinkRef(label=label, href=href))


Handler = Callable[[ToolContext, Any], Awaitable[ToolOutcome]]


@dataclass(frozen=True, slots=True)
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    handler: Handler
    permission: str | None = None
    customers_only: bool = False

    def allowed(self, principal: Principal) -> bool:
        if self.customers_only and not principal.is_customer:
            return False
        return self.permission is None or principal.can(self.permission)

    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name, description=self.description, schema=_schema(self.input_model)
        )


def _schema(model: type[BaseModel]) -> dict[str, Any]:
    """The model's JSON schema with `$defs` inlined (simpler for providers)."""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def inline(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return inline(defs[node["$ref"].rsplit("/", 1)[-1]])
            return {k: inline(v) for k, v in node.items() if k != "title"}
        if isinstance(node, list):
            return [inline(v) for v in node]
        return node

    schema: dict[str, Any] = inline(raw)
    return schema


# ---------------------------------------------------------------- shared helpers


def words(text: str) -> list[str]:
    out: list[str] = []
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if len(word) >= 2 and word not in _IGNORED and word not in out:
            out.append(word)
    return out


def infer_category(text: str) -> Category | None:
    found = {
        _CATEGORY_WORDS[w] for w in re.findall(r"[a-z]+", text.lower()) if w in _CATEGORY_WORDS
    }
    return found.pop() if len(found) == 1 else None


def _spec_text(value: Any, unit: str | None) -> str:
    if isinstance(value, bool):
        text = "yes" if value else "no"
    elif isinstance(value, float) and value.is_integer():
        text = str(int(value))
    else:
        text = str(value)
    return f"{text} {unit}" if unit else text


def card(facts: ProductFacts, principal: Principal) -> ProductCard:
    return ProductCard(
        id=facts.id,
        sku=facts.sku,
        name=facts.name,
        brand=facts.brand,
        category=facts.category_slug,
        category_name=facts.category_name,
        price=facts.price,
        tax_rate=facts.tax_rate,
        installation_required=facts.installation_required,
        installation_charge=facts.installation_charge,
        warranty_months=facts.warranty_months,
        availability=facts.availability,
        available_units=None if principal.is_customer else facts.available,
        highlights=[f"{s.label}: {_spec_text(s.value, s.unit)}" for s in facts.specs[:4]],
    )


def product_data(facts: ProductFacts, principal: Principal, *, detail: bool) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": str(facts.id),
        "sku": facts.sku,
        "name": facts.name,
        "brand": facts.brand,
        "category": facts.category_slug,
        "price_excluding_tax": str(facts.price),
        "tax_rate_percent": str(facts.tax_rate),
        "installation_required": facts.installation_required,
        "installation_charge": str(facts.installation_charge),
        "warranty_months": facts.warranty_months,
        "availability": facts.availability,
        "specifications": {
            s.label: _spec_text(s.value, s.unit)
            for s in (facts.specs if detail else facts.specs[:6])
        },
    }
    if not principal.is_customer and facts.available is not None:
        data["available_units"] = facts.available
    if detail:
        data["model"] = facts.model
        data["description"] = (facts.description or "")[:500] or None
        if facts.maintenance_interval_months:
            data["maintenance"] = (
                f"{facts.maintenance_task or 'Service'} every "
                f"{facts.maintenance_interval_months} months"
            )
    return data


def _register(ctx: ToolContext, items: list[ProductFacts]) -> tuple[str, ...]:
    for item in items:
        ctx.cards.setdefault(str(item.id), card(item, ctx.principal))
    return tuple(str(item.id) for item in items)


# ---------------------------------------------------------------- catalogue tools


class SearchProductsIn(InputModel):
    query: str = Field(min_length=1, max_length=200, description="What the user is looking for")
    category: Category | None = None
    max_price: Decimal | None = Field(
        default=None, ge=0, le=100_000_000, description="Highest price excluding tax, in INR"
    )
    in_stock_only: bool = False
    limit: int = Field(default=5, ge=1, le=6)


async def search_products(ctx: ToolContext, args: SearchProductsIn) -> ToolOutcome:
    category = args.category or infer_category(args.query)
    found = await catalog.search_published(
        ctx.session,
        ctx.principal.organization_id,
        words(args.query),
        category_slug=category,
        max_price=args.max_price,
        in_stock_only=args.in_stock_only,
        limit=args.limit,
    )
    if not found:
        return ToolOutcome(
            data={
                "products": [],
                "note": "No published product matches. Say so; never suggest other products.",
            }
        )
    return ToolOutcome(
        data={
            "products": [product_data(f, ctx.principal, detail=False) for f in found],
            "price_note": PRICE_NOTE,
        },
        product_ids=_register(ctx, found),
    )


class GetProductIn(InputModel):
    product: ProductRef = Field(description="Product id or SKU from an earlier tool result")


async def get_product(ctx: ToolContext, args: GetProductIn) -> ToolOutcome:
    found = await catalog.product_facts(ctx.session, ctx.principal.organization_id, [args.product])
    if not found:
        return ToolOutcome(
            data={"error": "No published product with that id or SKU."}, is_error=True
        )
    return ToolOutcome(
        data={
            "product": product_data(found[0], ctx.principal, detail=True),
            "price_note": PRICE_NOTE,
        },
        product_ids=_register(ctx, found),
    )


class CompareProductsIn(InputModel):
    products: list[ProductRef] = Field(min_length=2, max_length=3)


async def compare_products(ctx: ToolContext, args: CompareProductsIn) -> ToolOutcome:
    found = await catalog.product_facts(ctx.session, ctx.principal.organization_id, args.products)
    if len(found) < 2:
        return ToolOutcome(
            data={"error": "Fewer than two of those products are published; compare needs two."},
            is_error=True,
        )
    labels: list[str] = []
    for item in found:
        for spec in item.specs:
            if spec.label not in labels:
                labels.append(spec.label)
    table = {
        label: {
            item.sku: next(
                (_spec_text(s.value, s.unit) for s in item.specs if s.label == label), "not listed"
            )
            for item in found
        }
        for label in labels
    }
    return ToolOutcome(
        data={
            "products": [product_data(f, ctx.principal, detail=False) for f in found],
            "specifications_by_sku": table,
            "price_note": PRICE_NOTE,
        },
        product_ids=_register(ctx, found),
    )


# ---------------------------------------------------------------- recommendations


class QuestionnaireIn(InputModel):
    category: Category


async def get_questionnaire(ctx: ToolContext, args: QuestionnaireIn) -> ToolOutcome:
    forms = await recommendations.questionnaires(ctx.session, ctx.principal)
    form = next((f for f in forms if f.category == args.category), None)
    if form is None:
        return ToolOutcome(
            data={"error": "This business does not sell that category."}, is_error=True
        )
    return ToolOutcome(
        data={
            "category": form.category,
            "questions": [
                {
                    "key": q.key,
                    "label": q.label,
                    "type": q.type,
                    "required": q.required,
                    "unit": q.unit,
                    "options": [o.value for o in q.options] or None,
                    "minimum": q.minimum,
                    "maximum": q.maximum,
                    "help": q.help,
                }
                for q in form.questions
            ],
            "at_least_one_of": form.one_of,
        }
    )


class RecommendIn(InputModel):
    category: Category
    answers: dict[str, Any] = Field(
        description="Answers keyed by the questionnaire's question keys; omit unknown ones"
    )


def _run_data(run: RunDetail) -> dict[str, Any]:
    return {
        "recommendation_id": str(run.id),
        "needs": [d.text for d in run.derived],
        "assumptions": run.assumptions[:5],
        "recommended": [
            {
                "product_id": str(r.product_id),
                "name": r.name,
                "sku": r.sku,
                "rank": r.rank,
                "match_score": r.total_score,
                "price_excluding_tax": str(r.price),
                "installation_charge": str(r.installation_charge),
                "installed_price": str(r.installed_price),
                "availability": r.availability,
                "why": r.headline,
                "reasons": [f.sentence for f in r.factors[:3]],
                "warnings": r.warnings,
            }
            for r in run.recommendations[:3]
        ],
        "excluded_count": len(run.excluded),
        "excluded_examples": [{"name": e.name, "reasons": e.reasons[:2]} for e in run.excluded[:3]],
        "closest_if_none_fit": [
            {"name": n.name, "reasons": n.reasons[:2]} for n in run.nearest[:3]
        ],
        "score_note": run.score_note,
    }


async def _run_outcome(ctx: ToolContext, run: RunDetail) -> ToolOutcome:
    ids = [str(r.product_id) for r in run.recommendations[:3]]
    found = await catalog.product_facts(ctx.session, ctx.principal.organization_id, ids)
    ctx.link("Open the full recommendation", f"/app/recommend/runs/{run.id}")
    return ToolOutcome(data=_run_data(run), product_ids=_register(ctx, found))


async def recommend(ctx: ToolContext, args: RecommendIn) -> ToolOutcome:
    run = await recommendations.create_run(
        ctx.session, ctx.principal, args.category, RunCreate(inputs=args.answers)
    )
    return await _run_outcome(ctx, run)


class ExplainIn(InputModel):
    recommendation_id: uuid.UUID


async def explain_recommendation(ctx: ToolContext, args: ExplainIn) -> ToolOutcome:
    run = await recommendations.get_run(ctx.session, ctx.principal, args.recommendation_id)
    return await _run_outcome(ctx, run)


# ---------------------------------------------------------------- documents


class SearchDocumentsIn(InputModel):
    query: str = Field(min_length=2, max_length=200)
    category: DocCategory | None = None


async def search_documents(ctx: ToolContext, args: SearchDocumentsIn) -> ToolOutcome:
    hits = await knowledge.search(
        ctx.session,
        ctx.principal,
        args.query,
        category=None if args.category in (None, "general") else args.category,
        limit=4,
    )
    if not hits:
        return ToolOutcome(
            data={"sources": [], "note": "No approved document covers this. Say so."}
        )
    for hit in hits:
        ctx.sources.setdefault(
            str(hit.chunk_id),
            SourceRef(
                id=str(hit.chunk_id),
                title=hit.title,
                heading=hit.heading,
                version=hit.version,
                excerpt=hit.excerpt,
            ),
        )
    return ToolOutcome(
        data={
            "sources": [
                {
                    "source_id": str(h.chunk_id),
                    "document": h.title,
                    "section": h.heading,
                    "version": h.version,
                    "text": h.content,
                }
                for h in hits
            ]
        },
        source_ids=tuple(str(h.chunk_id) for h in hits),
    )


# ---------------------------------------------------------------- prices


class PreviewItem(InputModel):
    product: ProductRef
    quantity: int = Field(ge=1, le=100)


class QuotationPreviewIn(InputModel):
    items: list[PreviewItem] = Field(min_length=1, max_length=8)


async def quotation_preview(ctx: ToolContext, args: QuotationPreviewIn) -> ToolOutcome:
    refs = [item.product for item in args.items]
    found = await catalog.product_facts(ctx.session, ctx.principal.organization_id, refs)
    by_ref = {str(f.id): f for f in found} | {f.sku.upper(): f for f in found}
    missing = [r for r in refs if r not in by_ref and r.upper() not in by_ref]
    if missing:
        return ToolOutcome(
            data={"error": f"Not published products: {', '.join(missing)}."}, is_error=True
        )
    lines = [
        QuotationLineIn(
            product_id=(by_ref.get(item.product) or by_ref[item.product.upper()]).id,
            quantity=Decimal(item.quantity),
        )
        for item in args.items
    ]
    preview = await sales.preview_quotation(ctx.session, ctx.principal, lines)
    install = [
        {"sku": f.sku, "installation_charge": str(f.installation_charge)}
        for f in found
        if f.installation_required
    ]
    return ToolOutcome(
        data={
            "currency": preview.currency,
            "lines": [
                {
                    "sku": line.sku,
                    "name": line.description,
                    "quantity": str(line.quantity),
                    "unit_price": str(line.unit_price),
                    "tax_rate_percent": str(line.tax_rate),
                    "tax_amount": str(line.tax_amount),
                    "line_total": str(line.line_total),
                }
                for line in preview.items
            ],
            "subtotal": str(preview.subtotal),
            "tax_total": str(preview.tax_total),
            "grand_total": str(preview.grand_total),
            "installation_charges_not_included": install,
            "note": (
                "Indicative estimate at current catalogue prices, without discounts. "
                "Installation charges are added separately. The final price is in a "
                "quotation prepared by our team after a site survey."
            ),
        },
        product_ids=_register(ctx, found),
    )


# ---------------------------------------------------------------- service tickets


class MyTicketsIn(InputModel):
    ticket_number: TicketNumber | None = Field(
        default=None, description="For example TK-2026-00012; omit for the newest open tickets"
    )
    include_closed: bool = False


async def my_tickets(ctx: ToolContext, args: MyTicketsIn) -> ToolOutcome:
    tickets = await support.find_tickets(
        ctx.session,
        ctx.principal,
        ticket_number=args.ticket_number,
        include_closed=args.include_closed,
    )
    if not tickets:
        note = (
            "No ticket with that number is visible to this user."
            if args.ticket_number
            else "This user has no open tickets."
        )
        return ToolOutcome(data={"tickets": [], "note": note})
    out: list[dict[str, Any]] = []
    for t in tickets:
        names = [t.customer_name, t.customer.full_name]
        updates = [e for e in t.events if not e.is_internal and e.body]
        upcoming = [v for v in t.visits if v.status in ("scheduled", "en_route", "in_progress")]
        ctx.link(f"Ticket {t.ticket_number}", f"/app/tickets/{t.id}")
        out.append(
            {
                "ticket_number": t.ticket_number,
                "subject": redact(t.subject, names),
                "description": redact(t.description, names)[:300],
                "status": t.status,
                "priority": t.priority,
                "category": t.category,
                "product": t.product_name,
                "warranty_status": t.warranty_status,
                "raised_on": t.created_at.date().isoformat(),
                "resolution_target": t.sla_due_at.isoformat(),
                "target_state": t.sla_state,
                "technician_assigned": t.assigned_to is not None,
                "visits": [
                    {"type": v.type, "status": v.status, "starts": v.scheduled_start.isoformat()}
                    for v in upcoming
                ],
                "latest_update": (
                    {
                        "on": updates[-1].created_at.date().isoformat(),
                        "text": redact(updates[-1].body or "", names)[:200],
                    }
                    if updates
                    else None
                ),
            }
        )
    return ToolOutcome(data={"tickets": out})


# ---------------------------------------------------------------- enquiries


class DraftEnquiryIn(InputModel):
    category: Category
    requirement: str = Field(min_length=10, max_length=600)
    products: list[ProductRef] = Field(default_factory=list, max_length=3)
    contact_preference: str | None = Field(default=None, max_length=120)


async def draft_enquiry(ctx: ToolContext, args: DraftEnquiryIn) -> ToolOutcome:
    principal = ctx.principal
    if principal.customer_id is None:
        return ToolOutcome(data={"error": "This account has no customer profile."}, is_error=True)
    categories = await catalog.list_categories(
        ctx.session, principal.organization_id, include_inactive=False
    )
    category = next((c for c, _ in categories if c.slug == args.category), None)
    if category is None:
        return ToolOutcome(
            data={"error": "This business does not sell that category."}, is_error=True
        )
    found = await catalog.product_facts(ctx.session, principal.organization_id, args.products)
    if len(found) != len(set(args.products)) or any(
        f.category_slug != args.category for f in found
    ):
        return ToolOutcome(
            data={"error": "Every product must be a published product in that category."},
            is_error=True,
        )
    names = ", ".join(f.name for f in found)
    summary = f"Quotation enquiry · {category.name}: {' '.join(args.requirement.split())[:200]}"
    if names:
        summary += f" · Products: {names}"
    now = utcnow()
    async with ctx.session.begin():
        action = AssistantAction(
            organization_id=principal.organization_id,
            conversation_id=ctx.conversation_id,
            user_id=principal.user_id,
            kind="quote_request",
            payload={
                "category": args.category,
                "category_id": str(category.id),
                "requirement": args.requirement,
                "product_ids": [str(f.id) for f in found],
                "contact_preference": args.contact_preference,
            },
            summary=summary[:400],
            expires_at=now + timedelta(minutes=ctx.action_ttl_minutes),
        )
        ctx.session.add(action)
        await ctx.session.flush()
        action_id = action.id
    ctx.actions.append(action_id)
    _register(ctx, found)
    return ToolOutcome(
        data={
            "action_id": str(action_id),
            "status": "awaiting_confirmation",
            "summary": summary,
            "note": (
                "Nothing has been sent yet. Ask the user to press Confirm on the enquiry card "
                f"within {ctx.action_ttl_minutes} minutes; our sales team then contacts them."
            ),
        },
        action_id=str(action_id),
    )


# ---------------------------------------------------------------- registry

TOOLS: tuple[Tool, ...] = (
    Tool(
        "search_products",
        "Search the published catalogue. Returns current prices, stock and key specifications.",
        SearchProductsIn,
        search_products,
    ),
    Tool(
        "get_product",
        "All verified details of one published product (by id or SKU).",
        GetProductIn,
        get_product,
    ),
    Tool(
        "compare_products",
        "Compare two or three published products side by side.",
        CompareProductsIn,
        compare_products,
    ),
    Tool(
        "get_questionnaire",
        "The questions the recommendation engine needs for a category.",
        QuestionnaireIn,
        get_questionnaire,
        permission="recommendation:run",
    ),
    Tool(
        "recommend",
        "Run the rule-based recommendation engine with the user's answers and get ranked "
        "products with reasons. Ask for the required answers first.",
        RecommendIn,
        recommend,
        permission="recommendation:run",
    ),
    Tool(
        "explain_recommendation",
        "Explain an existing recommendation result by its id.",
        ExplainIn,
        explain_recommendation,
        permission="recommendation:run",
    ),
    Tool(
        "search_documents",
        "Search approved warranty, installation, safety, care and troubleshooting documents.",
        SearchDocumentsIn,
        search_documents,
    ),
    Tool(
        "quotation_preview",
        "Indicative price for products and quantities, calculated by the server from current "
        "catalogue prices and tax (no discounts).",
        QuotationPreviewIn,
        quotation_preview,
        permission="quotation:read",
    ),
    Tool(
        "my_tickets",
        "Service tickets this user may see: by ticket number, or the newest open ones.",
        MyTicketsIn,
        my_tickets,
        permission="ticket:read",
    ),
    Tool(
        "draft_enquiry",
        "Prepare a quotation enquiry for the customer. Nothing is sent until they press "
        "Confirm; tell them so.",
        DraftEnquiryIn,
        draft_enquiry,
        customers_only=True,
    ),
)
BY_NAME = {tool.name: tool for tool in TOOLS}


def tools_for(principal: Principal) -> list[Tool]:
    return [tool for tool in TOOLS if tool.allowed(principal)]


def _problems(exc: ValidationError) -> list[dict[str, str]]:
    return [
        {"field": ".".join(str(p) for p in e["loc"]) or "input", "message": e["msg"]}
        for e in exc.errors()[:6]
    ]


async def execute(ctx: ToolContext, name: str, payload: dict[str, Any]) -> ToolOutcome:
    """Validate and run one tool call for this user. Permission is checked again here, so a
    tool the user may not use cannot run even if the model names it."""
    tool = BY_NAME.get(name)
    if tool is None or not tool.allowed(ctx.principal):
        return ToolOutcome(data={"error": f"The tool {name} is not available."}, is_error=True)
    try:
        args = tool.input_model.model_validate(payload)
    except ValidationError as exc:
        return ToolOutcome(
            data={"error": "Invalid input; fix it or ask the user.", "problems": _problems(exc)},
            is_error=True,
        )
    try:
        return await tool.handler(ctx, args)
    except AppError as exc:
        data: dict[str, Any] = {"error": exc.detail or exc.title, "code": exc.code}
        if exc.errors:
            data["problems"] = [{"field": e.field, "message": e.message} for e in exc.errors[:6]]
        return ToolOutcome(data=data, is_error=True)
