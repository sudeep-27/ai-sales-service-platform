"""Recommendation runs: validate the answers, rank the catalogue with the rules engine
(app/ai/recommender), store the run with its explanations, and let a customer turn it into
a quote request (a lead for the sales team).

The engine is pure and deterministic; this service only gathers candidates (published,
not archived products of the category, with stock) and records what it said.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.ai.recommender import config as scoring
from app.ai.recommender import engine, rules
from app.ai.recommender.inputs import QUESTIONNAIRES, parse_inputs
from app.audit import service as audit
from app.catalog.models import Category, Product
from app.core.errors import BusinessRuleError, FieldError, NotFoundError, PermissionDeniedError
from app.core.timeutil import utcnow
from app.crm import lead_service
from app.crm.models import Customer, Lead
from app.identity.models import User
from app.identity.principal import Principal
from app.inventory import service as inventory
from app.recommendations import policies
from app.recommendations.models import RecommendationItem, RecommendationRun
from app.recommendations.schemas import (
    AttributeOut,
    CategorySettings,
    DerivedOut,
    ExcludedProduct,
    FactorOut,
    FactorSetting,
    QuestionnaireOut,
    QuestionOption,
    QuestionOut,
    QuoteRequest,
    RecommendedProduct,
    RecommenderSettings,
    RecommenderSettingsUpdate,
    RunCreate,
    RunDetail,
    RunListItem,
    WeightOut,
)
from app.tenancy import service as tenancy

TopProduct = aliased(Product, name="top_product")
Creator = aliased(User, name="creator")


# ---------------------------------------------------------------- questionnaires


async def questionnaires(session: AsyncSession, principal: Principal) -> list[QuestionnaireOut]:
    """The forms for the supported categories this business actually sells."""
    async with session.begin():
        rows = (
            await session.execute(
                select(Category.slug, Category.name)
                .where(
                    Category.organization_id == principal.organization_id,
                    Category.slug.in_(rules.SUPPORTED_CATEGORIES),
                    Category.is_active.is_(True),
                )
                .order_by(Category.sort_order, Category.name)
            )
        ).all()
    out: list[QuestionnaireOut] = []
    for slug, name in rows:
        form = QUESTIONNAIRES[slug]
        out.append(
            QuestionnaireOut(
                category=slug,
                category_name=name,
                title=form.title,
                intro=form.intro,
                questions=[
                    QuestionOut(
                        key=q.key,
                        label=q.label,
                        type=q.type,
                        required=q.required,
                        unit=q.unit,
                        help=q.help,
                        options=[QuestionOption(value=v, label=label) for v, label in q.options],
                        default=q.default,
                        minimum=q.minimum,
                        maximum=q.maximum,
                        section=q.section,
                    )
                    for q in form.questions
                ],
                one_of=[list(group) for group in form.one_of],
            )
        )
    return out


# ---------------------------------------------------------------- running


async def _category(
    session: AsyncSession, organization_id: uuid.UUID, slug: str
) -> tuple[uuid.UUID, str]:
    row = (
        await session.execute(
            select(Category.id, Category.name).where(
                Category.organization_id == organization_id,
                Category.slug == slug,
                Category.is_active.is_(True),
            )
        )
    ).first()
    if row is None or slug not in rules.SUPPORTED_CATEGORIES:
        raise NotFoundError("This category has no recommendations.", code="CATEGORY_NOT_FOUND")
    return row[0], row[1]


async def _candidates(
    session: AsyncSession, organization_id: uuid.UUID, category_id: uuid.UUID
) -> list[engine.Candidate]:
    products = (
        (
            await session.execute(
                select(Product).where(
                    Product.organization_id == organization_id,
                    Product.category_id == category_id,
                    Product.is_published.is_(True),
                    Product.archived_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    stock = await inventory.stock_totals(session, organization_id, [p.id for p in products])
    return [
        engine.Candidate(
            product_id=p.id,
            sku=p.sku,
            name=p.name,
            brand=p.brand,
            price=p.current_price,
            warranty_months=p.warranty_months,
            specifications=p.specifications or {},
            is_stocked=p.is_stocked,
            available=max(stock[p.id].available, 0) if p.is_stocked and p.id in stock else 0,
            installation_charge=(
                p.installation_charge if p.installation_required else Decimal("0")
            ),
        )
        for p in products
    ]


async def scoring_config(session: AsyncSession, organization_id: uuid.UUID) -> scoring.Config:
    """The organisation's scoring configuration (the default ruleset unless overridden)."""
    stored = await tenancy.organization_setting(session, organization_id, scoring.SETTINGS_KEY)
    return scoring.from_settings({scoring.SETTINGS_KEY: stored})


def _settings_view(config: scoring.Config) -> RecommenderSettings:
    categories = []
    for category in rules.SUPPORTED_CATEGORIES:
        weights = config.weights_for(category)
        defaults = rules.WEIGHTS[category]
        labels = rules.FACTOR_LABELS[category]
        categories.append(
            CategorySettings(
                category=category,
                label=QUESTIONNAIRES[category].title,
                factors=[
                    FactorSetting(
                        key=key,
                        label=labels[key],
                        weight=float(weights[key]),
                        default_weight=defaults[key],
                    )
                    for key in defaults
                ],
                customised=any(abs(weights[k] - defaults[k]) > 1e-9 for k in defaults),
            )
        )
    return RecommenderSettings(
        categories=categories,
        exclude_out_of_stock=config.exclude_out_of_stock,
        default_exclude_out_of_stock=rules.EXCLUDE_OUT_OF_STOCK,
        ruleset_version=rules.RULESET_VERSION,
    )


async def get_settings(session: AsyncSession, principal: Principal) -> RecommenderSettings:
    async with session.begin():
        return _settings_view(await scoring_config(session, principal.organization_id))


async def update_settings(
    session: AsyncSession, principal: Principal, payload: RecommenderSettingsUpdate
) -> RecommenderSettings:
    """Save the organisation's weights and out-of-stock rule (validated; only differences
    from the defaults are stored). Runs made earlier keep the weights they used."""
    problems = scoring.settings_problems(payload.weights)
    if problems:
        raise BusinessRuleError(
            "Some weights cannot be used.",
            code="VALIDATION_ERROR",
            errors=[
                FieldError(field=f"weights.{category}", message="; ".join(found))
                for category, found in problems.items()
            ],
        )
    async with session.begin():
        current = await scoring_config(session, principal.organization_id)
        weights = {
            category: payload.weights.get(category, current.weights_for(category))
            for category in rules.SUPPORTED_CATEGORIES
        }
        stored = scoring.to_settings(weights, payload.exclude_out_of_stock)
        before = await tenancy.set_organization_setting(
            session, principal.organization_id, scoring.SETTINGS_KEY, stored
        )
        audit.record(
            session,
            organization_id=principal.organization_id,
            action="recommender.settings_updated",
            entity_type="organization",
            entity_id=principal.organization_id,
            actor=principal,
            before={"recommender": before},
            after={"recommender": stored},
        )
        return _settings_view(scoring.from_settings({scoring.SETTINGS_KEY: stored}))


@dataclass(frozen=True, slots=True)
class RunRef:
    id: uuid.UUID
    customer_id: uuid.UUID | None
    lead_id: uuid.UUID | None


async def run_ref(session: AsyncSession, principal: Principal, run_id: uuid.UUID) -> RunRef:
    """A run the caller may see (404 otherwise), for linking a quotation to it. Runs in the
    caller's transaction."""
    row = (
        await session.execute(_list_query(principal).where(RecommendationRun.id == run_id))
    ).first()
    if row is None:
        raise NotFoundError("Recommendation not found.", code="RECOMMENDATION_NOT_FOUND")
    run: RecommendationRun = row[0]
    return RunRef(id=run.id, customer_id=run.customer_id, lead_id=run.lead_id)


@dataclass(frozen=True, slots=True)
class _Target:
    customer_id: uuid.UUID | None
    lead_id: uuid.UUID | None


async def _target(session: AsyncSession, principal: Principal, payload: RunCreate) -> _Target:
    """Who the run is for. Customers always run for themselves; staff may name a lead (its
    customer comes with it) or a customer."""
    if principal.is_customer:
        if payload.lead_id is not None or payload.customer_id is not None:
            raise BusinessRuleError(
                "Customers get recommendations for themselves only.", code="FIELD_NOT_ALLOWED"
            )
        if principal.customer_id is None:
            raise PermissionDeniedError("This account has no customer profile.")
        return _Target(customer_id=principal.customer_id, lead_id=None)
    if payload.lead_id is not None:
        lead = await lead_service.lead_ref(session, principal, payload.lead_id)
        if payload.customer_id is not None and payload.customer_id != lead.customer_id:
            raise BusinessRuleError(
                "That lead belongs to a different customer.", code="CUSTOMER_MISMATCH"
            )
        return _Target(customer_id=lead.customer_id, lead_id=lead.id)
    if payload.customer_id is not None:
        found = (
            await session.execute(
                select(Customer.id).where(
                    Customer.id == payload.customer_id,
                    Customer.organization_id == principal.organization_id,
                    Customer.anonymized_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if found is None:
            raise NotFoundError("Customer not found.", code="CUSTOMER_NOT_FOUND")
        return _Target(customer_id=found, lead_id=None)
    return _Target(customer_id=None, lead_id=None)


def _factor_json(factor: engine.Factor) -> dict[str, Any]:
    return {
        "key": factor.key,
        "label": factor.label,
        "weight": factor.weight,
        "raw": factor.raw,
        "normalised": factor.normalised,
        "contribution": factor.contribution,
        "sentence": factor.sentence,
    }


def _derived_json(item: engine.Derived) -> dict[str, Any]:
    return {
        "key": item.key,
        "label": item.label,
        "value": item.value,
        "unit": item.unit,
        "text": item.text,
        "note": item.note,
    }


def _stock_and_attributes(category: str, candidate: engine.Candidate) -> dict[str, Any]:
    return {
        "installation_charge": candidate.installation_charge,
        "availability": candidate.availability,
        "available_units": candidate.available if candidate.is_stocked else None,
        "attributes": [
            {"key": a.key, "label": a.label, "value": a.value}
            for a in engine.describe(category, candidate)
        ],
    }


async def create_run(
    session: AsyncSession, principal: Principal, category_slug: str, payload: RunCreate
) -> RunDetail:
    needs, answers = parse_inputs(category_slug, payload.inputs)
    async with session.begin():
        category_id, _ = await _category(session, principal.organization_id, category_slug)
        target = await _target(session, principal, payload)
        candidates = await _candidates(session, principal.organization_id, category_id)
        config = await scoring_config(session, principal.organization_id)
        result = engine.recommend(category_slug, needs, candidates, config)
        excluded_ids = {e.candidate.product_id for e in result.excluded}
        run = RecommendationRun(
            organization_id=principal.organization_id,
            category_id=category_id,
            category_slug=category_slug,
            customer_id=target.customer_id,
            lead_id=target.lead_id,
            inputs=answers,
            derived=[_derived_json(d) for d in result.derived],
            assumptions=list(result.assumptions),
            engine_version=result.engine_version,
            ruleset_version=result.ruleset_version,
            eligible_count=sum(1 for c in candidates if c.product_id not in excluded_ids),
            top_product_id=(
                result.recommendations[0].candidate.product_id if result.recommendations else None
            ),
            scoring_weights=dict(result.weights),
            config_source=result.config_source,
            created_by=principal.user_id,
        )
        session.add(run)
        await session.flush()
        for rec in result.recommendations:
            session.add(
                RecommendationItem(
                    run_id=run.id,
                    product_id=rec.candidate.product_id,
                    sku_snapshot=rec.candidate.sku,
                    name_snapshot=rec.candidate.name,
                    price_at_run=rec.candidate.price,
                    is_excluded=False,
                    rank=rec.rank,
                    total_score=Decimal(str(rec.total_score)),
                    headline=rec.headline,
                    score_breakdown=[_factor_json(f) for f in rec.factors],
                    warnings=list(rec.warnings),
                    **_stock_and_attributes(category_slug, rec.candidate),
                )
            )
        for exclusion in result.excluded:
            session.add(
                RecommendationItem(
                    run_id=run.id,
                    product_id=exclusion.candidate.product_id,
                    sku_snapshot=exclusion.candidate.sku,
                    name_snapshot=exclusion.candidate.name,
                    price_at_run=exclusion.candidate.price,
                    is_excluded=True,
                    exclusion_reasons=list(exclusion.reasons),
                    **_stock_and_attributes(category_slug, exclusion.candidate),
                )
            )
        await session.flush()
        run_id = run.id
    return await get_run(session, principal, run_id)


# ---------------------------------------------------------------- reading


def _list_query(principal: Principal) -> Select[Any]:
    query = (
        select(
            RecommendationRun,
            Category.name,
            Customer.full_name,
            Lead.lead_number,
            Creator.full_name,
            TopProduct.name,
        )
        .join(Category, Category.id == RecommendationRun.category_id)
        .outerjoin(Customer, Customer.id == RecommendationRun.customer_id)
        .outerjoin(Lead, Lead.id == RecommendationRun.lead_id)
        .outerjoin(Creator, Creator.id == RecommendationRun.created_by)
        .outerjoin(TopProduct, TopProduct.id == RecommendationRun.top_product_id)
    )
    return policies.scope_runs(query, principal)


async def _top_scores(session: AsyncSession, run_ids: list[uuid.UUID]) -> dict[uuid.UUID, float]:
    if not run_ids:
        return {}
    rows = await session.execute(
        select(RecommendationItem.run_id, RecommendationItem.total_score).where(
            RecommendationItem.run_id.in_(run_ids), RecommendationItem.rank == 1
        )
    )
    return {run_id: float(score) for run_id, score in rows if score is not None}


def _list_item(row: Any, top_score: float | None) -> RunListItem:
    run, category_name, customer_name, lead_number, creator_name, top_name = row
    return RunListItem(
        id=run.id,
        category=run.category_slug,
        category_name=category_name,
        created_at=run.created_at,
        created_by_name=creator_name,
        customer_id=run.customer_id,
        customer_name=customer_name,
        lead_id=run.lead_id,
        lead_number=lead_number,
        eligible_count=run.eligible_count,
        top_product_name=top_name,
        top_score=top_score,
        quote_requested_at=run.quote_requested_at,
    )


@dataclass(frozen=True, slots=True)
class RunFilters:
    lead_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    category: str | None = None
    page: int = 1
    page_size: int = 20


async def list_runs(
    session: AsyncSession, principal: Principal, filters: RunFilters
) -> tuple[list[RunListItem], int]:
    query = _list_query(principal)
    if filters.lead_id is not None:
        query = query.where(RecommendationRun.lead_id == filters.lead_id)
    if filters.customer_id is not None:
        query = query.where(RecommendationRun.customer_id == filters.customer_id)
    if filters.category is not None:
        query = query.where(RecommendationRun.category_slug == filters.category)
    async with session.begin():
        total = (
            await session.execute(select(func.count()).select_from(query.order_by(None).subquery()))
        ).scalar_one()
        rows = (
            await session.execute(
                query.order_by(RecommendationRun.created_at.desc(), RecommendationRun.id.desc())
                .limit(filters.page_size)
                .offset((filters.page - 1) * filters.page_size)
            )
        ).all()
        scores = await _top_scores(session, [r[0].id for r in rows])
    return [_list_item(r, scores.get(r[0].id)) for r in rows], int(total)


async def _detail(session: AsyncSession, principal: Principal, row: Any) -> RunDetail:
    run: RecommendationRun = row[0]
    items = (
        (
            await session.execute(
                select(RecommendationItem)
                .where(RecommendationItem.run_id == run.id)
                .order_by(
                    RecommendationItem.is_excluded,
                    RecommendationItem.rank,
                    RecommendationItem.price_at_run,
                    RecommendationItem.sku_snapshot,
                )
            )
        )
        .scalars()
        .all()
    )
    ranked = [
        RecommendedProduct(
            product_id=i.product_id,
            sku=i.sku_snapshot,
            name=i.name_snapshot,
            rank=i.rank or 0,
            total_score=float(i.total_score or 0),
            price=i.price_at_run,
            installation_charge=i.installation_charge,
            installed_price=i.price_at_run + i.installation_charge,
            availability=i.availability,
            available_units=i.available_units,
            headline=i.headline or "",
            factors=[FactorOut.model_validate(f) for f in i.score_breakdown],
            warnings=list(i.warnings),
            attributes=[AttributeOut.model_validate(a) for a in i.attributes],
        )
        for i in items
        if not i.is_excluded
    ]
    excluded = sorted(
        (
            ExcludedProduct(
                product_id=i.product_id,
                sku=i.sku_snapshot,
                name=i.name_snapshot,
                price=i.price_at_run,
                installed_price=i.price_at_run + i.installation_charge,
                availability=i.availability,
                reasons=list(i.exclusion_reasons),
            )
            for i in items
            if i.is_excluded
        ),
        # the engine's order: fewest reasons, then cheapest, then SKU
        key=lambda e: (len(e.reasons), e.price, e.sku),
    )
    base = _list_item(row, ranked[0].total_score if ranked else None)
    return RunDetail(
        **base.model_dump(),
        inputs=run.inputs,
        derived=[DerivedOut.model_validate(d) for d in run.derived],
        assumptions=list(run.assumptions),
        recommendations=ranked,
        excluded=excluded,
        nearest=[] if ranked else excluded[: rules.NEAREST_N],
        engine_version=run.engine_version,
        ruleset_version=run.ruleset_version,
        weights=_weights(run, ranked),
        config_source=run.config_source,
        actions=policies.run_actions(principal, run),
    )


def _weights(run: RecommendationRun, ranked: list[RecommendedProduct]) -> list[WeightOut]:
    """The weights the run used (runs before Prompt 6 did not store them; their first
    recommendation's breakdown still shows them)."""
    labels = rules.FACTOR_LABELS.get(run.category_slug, {})
    if run.scoring_weights:
        pairs = list(run.scoring_weights.items())
    elif ranked:
        pairs = [(f.key, f.weight) for f in ranked[0].factors]
    else:
        pairs = []
    return [WeightOut(key=k, label=labels.get(k, k), weight=float(w)) for k, w in pairs]


async def get_run(session: AsyncSession, principal: Principal, run_id: uuid.UUID) -> RunDetail:
    async with session.begin():
        row = (
            await session.execute(_list_query(principal).where(RecommendationRun.id == run_id))
        ).first()
        if row is None:
            raise NotFoundError("Recommendation not found.")
        return await _detail(session, principal, row)


# ---------------------------------------------------------------- quote requests


def _summary(category_name: str, top_name: str | None, derived: list[dict[str, Any]]) -> str:
    need = next(
        (d["text"] for d in derived if d["key"] in ("target_kw", "cameras", "technology")), None
    )
    parts = [f"{category_name} recommendation"]
    if need:
        parts.append(f"need: {need}")
    parts.append(f"first choice: {top_name}" if top_name else "no exact match in the catalogue")
    return "; ".join(parts) + "."


async def request_quote(
    session: AsyncSession, principal: Principal, run_id: uuid.UUID, payload: QuoteRequest
) -> RunDetail:
    """A customer asks for a quotation from their recommendation. Safe to repeat: a run
    already turned into a request just comes back unchanged."""
    if not principal.is_customer:
        raise PermissionDeniedError(
            "Staff start a quotation from the recommendation instead.", code="CUSTOMERS_ONLY"
        )
    async with session.begin():
        run = (
            await session.execute(
                policies.scope_runs(
                    select(RecommendationRun).where(RecommendationRun.id == run_id), principal
                ).with_for_update()
            )
        ).scalar_one_or_none()
        if run is None:
            raise NotFoundError("Recommendation not found.")
        if run.lead_id is None:
            if run.customer_id is None:  # customers' runs always have one
                raise BusinessRuleError("This recommendation has no customer.")
            top = (
                await session.execute(
                    select(RecommendationItem.name_snapshot, RecommendationItem.price_at_run).where(
                        RecommendationItem.run_id == run.id, RecommendationItem.rank == 1
                    )
                )
            ).first()
            category_name = (
                await session.execute(select(Category.name).where(Category.id == run.category_id))
            ).scalar_one()
            lead = await lead_service.quote_request(
                session,
                principal,
                customer_id=run.customer_id,
                category_id=run.category_id,
                estimated_value=top[1] if top else None,
                summary=_summary(category_name, top[0] if top else None, run.derived),
                notes=payload.notes,
            )
            run.lead_id = lead.id
            run.quote_requested_at = utcnow()
            await session.flush()
    return await get_run(session, principal, run_id)
