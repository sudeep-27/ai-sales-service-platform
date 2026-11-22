"""Play five months of business history into a demo database, through the real API.

Usage (from apps/api, after the seed):
    SEED_DEMO_PASSWORD='<the seed password>' uv run python -m app.scripts.demo_story

Every step is an ordinary API call made as the right person (admin, salesperson,
technician, customer), so every business rule, permission check, stock movement, document
number and timeline entry is real. Only the clock is moved (`simulated_clock`) so that the
steps happen on past dates. Nothing is written straight into the database.

Refuses to run in production. Runs once: if the story's first customer exists, it stops.
Ticket triage uses the keyword rules here (no AI calls, whatever the settings say).
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.timeutil import IST, simulated_clock, utcnow
from app.crm.models import Customer
from app.main import create_app
from app.support.triage import Triager

API = "/api/v1"
#: The first story customer; if this phone exists the story has already been played.
MARKER_PHONE = "+919886010001"
SITE = "{city}, Karnataka"

STAFF_EMAILS = {
    "admin": "admin@voltline.test",
    "sales": "sales@voltline.test",
    "tech": "tech@voltline.test",
    "tech2": "tech2@voltline.test",
    "ravi": "customer@voltline.test",
}

#: Stocked products that get a supplier delivery at the start of the story.
STOCKED_SKUS = (
    "SOL-KIT-2KW",
    "SOL-KIT-3KW",
    "SOL-KIT-3KW-HY",
    "SOL-KIT-4KW",
    "SOL-KIT-5KW",
    "SOL-KIT-5KW-3P",
    "SOL-KIT-10KW",
    "CCTV-KIT-2",
    "CCTV-KIT-4",
    "CCTV-KIT-4-AUD",
    "CCTV-KIT-8",
    "RO-7L",
    "RO-UV-8L",
    "RO-UV-UF-10L",
    "UV-7L",
    "UF-6L",
)


class StoryError(RuntimeError):
    """A step was refused; the message names the call and the server's answer."""


# ------------------------------------------------------------------------------- plumbing


@dataclass
class Cast:
    clients: dict[str, AsyncClient]
    ids: dict[str, uuid.UUID]
    location_id: str
    products: dict[str, str]  # sku -> id

    def __getitem__(self, who: str) -> AsyncClient:
        return self.clients[who]


async def call(client: AsyncClient, method: str, path: str, body: Any = None) -> Any:
    response = await client.request(method, f"{API}{path}", json=body)
    if response.status_code >= 300:
        raise StoryError(f"{method} {path} -> {response.status_code}: {response.text[:600]}")
    return response.json() if response.content else None


@dataclass
class Timeline:
    """Story dates are counted back from the real today (IST); nothing is ever placed in
    the future except visits that are booked ahead."""

    now: datetime
    steps: list[tuple[datetime, int, Callable[[], Awaitable[None]]]] = field(default_factory=list)

    @property
    def today(self) -> date:
        return self.now.astimezone(IST).date()

    def day(self, days_ago: int, hour: int, minute: int = 0) -> datetime:
        when = datetime.combine(self.today - timedelta(days=days_ago), time(hour, minute), IST)
        return min(when, self.now - timedelta(minutes=5))

    def slot(self, days_ago: int, hour: int, minute: int = 0) -> datetime:
        """A visit time (may be in the future)."""
        return datetime.combine(self.today - timedelta(days=days_ago), time(hour, minute), IST)

    def at(self, when: datetime, step: Callable[[], Awaitable[None]]) -> None:
        self.steps.append((when, len(self.steps), step))

    async def play(self) -> None:
        for when, _, step in sorted(self.steps, key=lambda s: (s[0], s[1])):
            with simulated_clock(when):
                await step()


def money(value: str | Decimal, share: str = "1") -> str:
    amount = (Decimal(value) * Decimal(share)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return format(amount, "f")


def soon(days: float) -> str:
    return (utcnow() + timedelta(days=days)).isoformat()


# ----------------------------------------------------------------------------------- deals


@dataclass
class Deal:
    """One customer's journey. Day numbers count back from today."""

    name: str
    phone: str
    city: str
    category: str
    source: str
    value: str
    inputs: dict[str, Any]
    fallback_sku: str
    lead_day: int
    discount: str = "0"
    quote_day: int | None = None  # quotation sent
    decision_day: int | None = None  # accepted (or rejected when `rejected`)
    rejected: str | None = None
    lost: tuple[int, str] | None = None  # (day, reason) without a quotation
    contacted_day: int | None = None
    payments: list[tuple[int, str, str]] = field(default_factory=list)  # (day, share, method)
    install: tuple[str, int, int, int] | None = None  # (tech, booked_day, visit_day, hours)
    # state filled in while playing
    lead: dict[str, Any] = field(default_factory=dict)
    quote: dict[str, Any] = field(default_factory=dict)
    order: dict[str, Any] = field(default_factory=dict)
    visit: dict[str, Any] = field(default_factory=dict)
    product_id: str | None = None
    run_id: str | None = None


def plan_deal(t: Timeline, cast: Cast, deal: Deal) -> None:
    sales = cast["sales"]

    async def create_lead() -> None:
        deal.lead = await call(
            sales,
            "POST",
            "/leads",
            {
                "customer_name": deal.name,
                "phone": deal.phone,
                "city": deal.city,
                "category_slug": deal.category,
                "source": deal.source,
                "estimated_value": deal.value,
                "next_follow_up_at": soon(2),
                "assigned_to": str(cast.ids["sales"]),
                "requirements_complete": deal.quote_day is not None,
            },
        )

    t.at(t.day(deal.lead_day, 10, 30), create_lead)

    if deal.contacted_day is not None:

        async def contacted() -> None:
            lead_id = deal.lead["id"]
            await call(
                sales,
                "POST",
                f"/leads/{lead_id}/activities",
                {"type": "call", "summary": "Called to understand the requirement and budget"},
            )
            await call(
                sales,
                "POST",
                f"/leads/{lead_id}/status",
                {"status": "contacted", "next_follow_up_at": soon(3)},
            )

        t.at(t.day(deal.contacted_day, 11), contacted)

    if deal.lost is not None:
        lost_day, reason = deal.lost

        async def mark_lost() -> None:
            await call(
                sales,
                "POST",
                f"/leads/{deal.lead['id']}/status",
                {"status": "lost", "lost_reason": reason},
            )

        t.at(t.day(lost_day, 15), mark_lost)

    if deal.quote_day is None:
        return

    async def recommend() -> None:
        run = await call(
            sales,
            "POST",
            f"/recommendations/{deal.category}/runs",
            {"inputs": deal.inputs, "lead_id": deal.lead["id"]},
        )
        deal.run_id = run["id"]
        top = next(
            (r for r in run["recommendations"] if r["sku"] in cast.products),
            None,
        )
        deal.product_id = top["product_id"] if top else cast.products[deal.fallback_sku]

    t.at(t.day(deal.lead_day, 11, 15), recommend)

    async def quote() -> None:
        product_id = deal.product_id or cast.products[deal.fallback_sku]
        deal.quote = await call(
            sales,
            "POST",
            "/quotations",
            {
                "customer_id": deal.lead["customer_id"],
                "lead_id": deal.lead["id"],
                "recommendation_run_id": deal.run_id,
                "items": [
                    {
                        "product_id": product_id,
                        "quantity": "1",
                        "discount_percent": deal.discount,
                    }
                ],
            },
        )
        deal.quote = await call(sales, "POST", f"/quotations/{deal.quote['id']}/send")

    t.at(t.day(deal.quote_day, 12), quote)

    if deal.decision_day is None:
        return

    if deal.rejected is not None:
        reason = deal.rejected

        async def reject() -> None:
            await call(sales, "POST", f"/quotations/{deal.quote['id']}/reject", {"reason": reason})
            lead = await call(sales, "GET", f"/leads/{deal.lead['id']}")
            if lead["status"] != "lost":
                await call(
                    sales,
                    "POST",
                    f"/leads/{deal.lead['id']}/status",
                    {"status": "lost", "lost_reason": reason},
                )

        t.at(t.day(deal.decision_day, 16), reject)
        return

    async def accept() -> None:
        deal.order = await call(sales, "POST", f"/quotations/{deal.quote['id']}/accept")

    t.at(t.day(deal.decision_day, 16), accept)
    plan_fulfilment(t, cast, deal, deal.decision_day)


def plan_fulfilment(t: Timeline, cast: Cast, deal: Deal, decision_day: int) -> None:
    admin = cast["admin"]
    for index, (day, share, method) in enumerate(deal.payments):

        async def pay(share: str = share, method: str = method) -> None:
            order = await call(admin, "GET", f"/orders/{deal.order['id']}")
            amount = order["balance_due"] if share == "rest" else money(order["grand_total"], share)
            # the answer is the payment, not the order: keep deal.order as it is
            await call(
                admin,
                "POST",
                f"/orders/{deal.order['id']}/payments",
                {"amount": amount, "method": method, "reference": f"DEMO-{deal.phone[-4:]}"},
            )

        hour = 16 if day == decision_day else 11
        t.at(t.day(day, hour, 30 + index), pay)

    if deal.install is None:
        return
    tech, booked_day, visit_day, hours = deal.install

    async def book() -> None:
        start = t.slot(visit_day, 10)
        deal.visit = await call(
            admin,
            "POST",
            "/appointments",
            {
                "order_id": deal.order["id"],
                "scheduled_start": start.isoformat(),
                "scheduled_end": (start + timedelta(hours=hours)).isoformat(),
                "technician_ids": [str(cast.ids[tech])],
                "site_address": f"{deal.name.split()[0]}'s home, {SITE.format(city=deal.city)}",
            },
        )

    t.at(t.day(booked_day, 17), book)
    if visit_day < 0 or t.slot(visit_day, 10) > t.now:
        return  # an upcoming visit

    async def start_visit() -> None:
        await call(cast[tech], "POST", f"/appointments/{deal.visit['id']}/start")

    async def complete_visit() -> None:
        visit = await call(cast[tech], "GET", f"/appointments/{deal.visit['id']}")
        deal.visit = await call(
            cast[tech],
            "POST",
            f"/appointments/{visit['id']}/complete",
            {
                "version": visit["version"],
                "checklist": [{"label": c["label"], "done": True} for c in visit["checklist"]],
                "notes": "Installed and demonstrated to the customer.",
                "serials": [],
            },
        )

    t.at(t.day(visit_day, 10, 10), start_visit)
    t.at(t.day(visit_day, 10 + hours - 1, 40), complete_visit)


# ---------------------------------------------------------------------------------- tickets


@dataclass
class TicketPlan:
    deal: Deal
    raised: datetime
    subject: str
    description: str
    category: str
    by_customer: bool = False
    apply_triage: datetime | None = None
    assign: tuple[str, datetime] | None = None
    start: datetime | None = None
    resolve: tuple[datetime, str] | None = None
    close: datetime | None = None  # admin closes (staff tickets) or customer confirms
    ticket: dict[str, Any] = field(default_factory=dict)


def plan_ticket(t: Timeline, cast: Cast, plan: TicketPlan) -> None:
    admin = cast["admin"]

    async def raise_ticket() -> None:
        assets = plan.deal.visit.get("assets") or []
        body: dict[str, Any] = {
            "category": plan.category,
            "subject": plan.subject,
            "description": plan.description,
        }
        if assets:
            body["asset_id"] = assets[0]["id"]
        if plan.by_customer:
            plan.ticket = await call(cast["ravi"], "POST", "/tickets", body)
        else:
            body.update(customer_id=plan.deal.lead["customer_id"], channel="phone")
            plan.ticket = await call(cast["sales"], "POST", "/tickets", body)

    t.at(plan.raised, raise_ticket)

    if plan.apply_triage is not None:

        async def apply() -> None:
            ticket = await call(admin, "GET", f"/tickets/{plan.ticket['id']}")
            if "apply_triage" in ticket["actions"]:
                await call(
                    admin,
                    "POST",
                    f"/tickets/{ticket['id']}/triage/apply",
                    {"version": ticket["version"]},
                )

        t.at(plan.apply_triage, apply)

    if plan.assign is not None:
        tech, when = plan.assign

        async def assign() -> None:
            await call(
                admin,
                "POST",
                f"/tickets/{plan.ticket['id']}/assign",
                {"technician_id": str(cast.ids[tech])},
            )

        t.at(when, assign)

        if plan.start is not None:

            async def start() -> None:
                await call(cast[tech], "POST", f"/tickets/{plan.ticket['id']}/start")

            t.at(plan.start, start)

        if plan.resolve is not None:
            resolved_at, notes = plan.resolve

            async def resolve() -> None:
                await call(
                    cast[tech], "POST", f"/tickets/{plan.ticket['id']}/resolve", {"notes": notes}
                )

            t.at(resolved_at, resolve)

    if plan.close is not None:

        async def close() -> None:
            if plan.by_customer:
                await call(cast["ravi"], "POST", f"/tickets/{plan.ticket['id']}/confirm")
            else:
                await call(admin, "POST", f"/tickets/{plan.ticket['id']}/close", {})

        t.at(plan.close, close)


# ------------------------------------------------------------------------------- the story


def deals() -> list[Deal]:
    return [
        Deal(
            name="Anita Rao",
            phone=MARKER_PHONE,
            city="Mysuru",
            category="solar",
            source="phone",
            value="200000.00",
            inputs={"monthly_units_kwh": 360, "supply_phase": "single", "system_type": "on_grid"},
            fallback_sku="SOL-KIT-3KW",
            lead_day=150,
            quote_day=148,
            decision_day=144,
            payments=[(144, "0.5", "bank_transfer"), (139, "rest", "upi")],
            install=("tech", 143, 140, 5),
        ),
        Deal(
            name="Deepak Hegde",
            phone="+919886010002",
            city="Bengaluru",
            category="cctv",
            source="walk_in",
            value="30000.00",
            inputs={
                "premises_type": "shop",
                "area_sqft": 900,
                "entry_points": 2,
                "outdoor_coverage": True,
            },
            fallback_sku="CCTV-KIT-4",
            lead_day=128,
            quote_day=127,
            decision_day=124,
            payments=[(124, "1", "upi")],
            install=("tech2", 123, 121, 3),
        ),
        Deal(
            name="Lakshmi Iyer",
            phone="+919886010003",
            city="Mysuru",
            category="purifier",
            source="referral",
            value="22000.00",
            inputs={"water_source": "borewell", "tds_ppm": 1100, "household_size": 5},
            fallback_sku="RO-UV-UF-10L",
            lead_day=110,
            quote_day=109,
            decision_day=105,
            rejected="Chose a cheaper brand from a local shop",
        ),
        Deal(
            name="Mohammed Farooq",
            phone="+919886010004",
            city="Hassan",
            category="solar",
            source="website",
            value="320000.00",
            inputs={"monthly_units_kwh": 620, "supply_phase": "three", "system_type": "on_grid"},
            fallback_sku="SOL-KIT-5KW-3P",
            lead_day=95,
            quote_day=94,
            decision_day=90,
            discount="3",
            payments=[(90, "0.3", "cheque")],
            install=("tech", 89, 86, 7),
        ),
        Deal(
            name="Sneha Kulkarni",
            phone="+919886010005",
            city="Mandya",
            category="cctv",
            source="phone",
            value="18000.00",
            inputs={},
            fallback_sku="CCTV-KIT-2",
            lead_day=80,
            contacted_day=79,
            lost=(70, "Not ready to buy this year"),
        ),
        Deal(
            name="Prakash Shetty",
            phone="+919886010006",
            city="Udupi",
            category="solar",
            source="referral",
            value="140000.00",
            inputs={"monthly_units_kwh": 230, "supply_phase": "single", "system_type": "on_grid"},
            fallback_sku="SOL-KIT-2KW",
            lead_day=50,
            quote_day=48,
            decision_day=45,
            payments=[(45, "0.5", "bank_transfer"), (40, "rest", "upi")],
            install=("tech", 44, 42, 4),
        ),
        Deal(
            name="Kavya Reddy",
            phone="+919886010007",
            city="Bengaluru",
            category="cctv",
            source="website",
            value="55000.00",
            inputs={
                "premises_type": "office",
                "area_sqft": 2800,
                "entry_points": 3,
                "outdoor_coverage": True,
                "recording_days": 30,
            },
            fallback_sku="CCTV-KIT-8",
            lead_day=35,
            quote_day=33,
            decision_day=30,
            payments=[(30, "1", "bank_transfer")],
            install=("tech2", 29, 27, 5),
        ),
        Deal(
            name="Rohan Das",
            phone="+919886010008",
            city="Mysuru",
            category="cctv",
            source="referral",
            value="25000.00",
            inputs={},
            fallback_sku="CCTV-KIT-4",
            lead_day=20,
            contacted_day=19,
        ),
        Deal(
            name="Nandini Gowda",
            phone="+919886010009",
            city="Mysuru",
            category="solar",
            source="phone",
            value="250000.00",
            inputs={"monthly_units_kwh": 420, "supply_phase": "single", "system_type": "on_grid"},
            fallback_sku="SOL-KIT-4KW",
            lead_day=10,
            quote_day=9,
            decision_day=7,
            payments=[(7, "0.5", "upi")],
            install=("tech2", 6, -1, 4),  # tomorrow
        ),
        Deal(
            name="Arjun Menon",
            phone="+919886010010",
            city="Mysuru",
            category="solar",
            source="phone",
            value="260000.00",
            inputs={
                "monthly_units_kwh": 300,
                "supply_phase": "single",
                "system_type": "hybrid",
                "backup_hours": 4,
            },
            fallback_sku="SOL-KIT-3KW-HY",
            lead_day=6,
            quote_day=3,
        ),
        Deal(
            name="Farida Begum",
            phone="+919886010011",
            city="Mysuru",
            category="purifier",
            source="walk_in",
            value="15000.00",
            inputs={},
            fallback_sku="RO-UV-8L",
            lead_day=2,
        ),
    ]


def plan_ravi(t: Timeline, cast: Cast) -> Deal:
    """The portal customer finds a purifier with the wizard, asks for a quote, accepts it
    online, and later reports a leak himself."""
    deal = Deal(
        name="Ravi Gowda",
        phone="+919845012345",
        city="Mysuru",
        category="purifier",
        source="recommendation",
        value="17000.00",
        inputs={"water_source": "municipal", "tds_ppm": 220, "household_size": 3},
        fallback_sku="RO-UV-8L",
        lead_day=75,
        payments=[(72, "1", "upi")],
        install=("tech2", 71, 70, 2),
    )
    ravi, sales = cast["ravi"], cast["sales"]

    async def wizard() -> None:
        run = await call(ravi, "POST", "/recommendations/purifier/runs", {"inputs": deal.inputs})
        deal.run_id = run["id"]
        top = next((r for r in run["recommendations"] if r["sku"] in cast.products), None)
        deal.product_id = top["product_id"] if top else cast.products[deal.fallback_sku]
        run = await call(
            ravi,
            "POST",
            f"/recommendations/runs/{run['id']}/request-quote",
            {"notes": "Please call after 6 pm."},
        )
        deal.lead = await call(sales, "GET", f"/leads/{run['lead_id']}")

    async def claim_and_quote() -> None:
        if deal.lead.get("assigned_to") is None:
            deal.lead = await call(
                sales,
                "POST",
                f"/leads/{deal.lead['id']}/assign",
                {"user_id": str(cast.ids["sales"])},
            )
        quote = await call(
            sales,
            "POST",
            "/quotations",
            {
                "customer_id": deal.lead["customer_id"],
                "lead_id": deal.lead["id"],
                "recommendation_run_id": deal.run_id,
                "items": [{"product_id": deal.product_id, "quantity": "1"}],
            },
        )
        deal.quote = await call(sales, "POST", f"/quotations/{quote['id']}/send")

    async def accept_online() -> None:
        deal.order = await call(ravi, "POST", f"/quotations/{deal.quote['id']}/accept")

    t.at(t.day(75, 20), wizard)
    t.at(t.day(74, 9, 30), claim_and_quote)
    t.at(t.day(72, 15), accept_online)
    plan_fulfilment(t, cast, deal, 72)
    return deal


def plan_story(t: Timeline, cast: Cast) -> None:
    admin = cast["admin"]

    async def supplier_delivery() -> None:
        for sku in STOCKED_SKUS:
            if sku in cast.products:
                await call(
                    admin,
                    "POST",
                    "/inventory/receipts",
                    {
                        "product_id": cast.products[sku],
                        "location_id": cast.location_id,
                        "quantity": 3,
                        "reason": "Supplier delivery (demo story)",
                    },
                )

    t.at(t.day(155, 10), supplier_delivery)

    by_name: dict[str, Deal] = {}
    for deal in deals():
        plan_deal(t, cast, deal)
        by_name[deal.name.split()[0]] = deal
    ravi = plan_ravi(t, cast)

    tickets = [
        TicketPlan(
            deal=by_name["Anita"],
            raised=t.day(60, 9, 30),
            subject="Generation has dropped",
            description=(
                "Generation dropped by almost half over the last two weeks; low generation "
                "even on sunny days. The panels look dusty after the dry spell."
            ),
            category="other",
            apply_triage=t.day(60, 9, 50),
            assign=("tech", t.day(60, 10)),
            start=t.day(59, 11),
            resolve=(t.day(59, 15), "Cleaned the panels and reset the inverter; output normal."),
            close=t.day(58, 10),
        ),
        TicketPlan(
            deal=by_name["Deepak"],
            raised=t.day(40, 18),
            subject="Camera 3 shows no video",
            description=(
                "Camera 3 at the shop entrance has shown no video since yesterday evening; "
                "the other cameras are fine."
            ),
            category="not_working",
            assign=("tech2", t.day(40, 18, 30)),
            start=t.day(39, 10),
            resolve=(t.day(38, 12), "Replaced a loose BNC connector and re-crimped the cable."),
            close=t.day(37, 10),
        ),
        TicketPlan(
            deal=ravi,
            raised=t.day(25, 8),
            subject="Water dripping from the purifier",
            description=(
                "Water is dripping from the bottom of the purifier onto the kitchen counter "
                "since this morning."
            ),
            category="leak",
            by_customer=True,
            assign=("tech2", t.day(25, 9)),
            start=t.day(25, 12),
            resolve=(t.day(25, 14), "Tightened the inlet connector and replaced a worn washer."),
            close=t.day(24, 10),
        ),
        TicketPlan(
            deal=by_name["Prakash"],
            raised=t.now - timedelta(hours=2),
            subject="Burning smell near the inverter",
            description=(
                "Customer reports a burning smell near the inverter since this afternoon and "
                "has switched the system off."
            ),
            category="not_working",
            assign=("tech", t.now - timedelta(hours=1, minutes=30)),
        ),
    ]
    for plan in tickets:
        plan_ticket(t, cast, plan)

    async def catch_up() -> None:
        """Staff have read their older notifications; only the last week's stay unread."""
        for who in STAFF_EMAILS:
            await call(cast[who], "POST", "/notifications/read-all")

    t.at(t.day(8, 7), catch_up)


# ------------------------------------------------------------------------------- running


async def _cast(app: FastAPI, password: str) -> Cast:
    clients: dict[str, AsyncClient] = {}
    ids: dict[str, uuid.UUID] = {}
    for who, email in STAFF_EMAILS.items():
        client = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://localhost",
            headers={"X-Requested-With": "fetch"},
        )
        response = await client.post(
            f"{API}/auth/login", json={"email": email, "password": password}
        )
        if response.status_code != 200:
            raise StoryError(
                f"Could not sign in as {email} ({response.status_code}). Run the seed first "
                "and use the same SEED_DEMO_PASSWORD."
            )
        me = await call(client, "GET", "/auth/me")
        clients[who], ids[who] = client, uuid.UUID(me["id"])
    admin = clients["admin"]
    locations = await call(admin, "GET", "/inventory/locations")
    warehouse = next((loc for loc in locations if loc["type"] == "warehouse"), locations[0])
    products: dict[str, str] = {}
    for sku in STOCKED_SKUS:
        response = await admin.get(f"{API}/catalog/products/{sku.lower()}")
        if response.status_code == 200:
            products[sku] = response.json()["id"]
    return Cast(clients=clients, ids=ids, location_id=warehouse["id"], products=products)


async def already_played(app: FastAPI) -> bool:
    async with app.state.db.session_factory() as session:
        found = await session.execute(select(Customer.id).where(Customer.phone == MARKER_PHONE))
        return found.first() is not None


async def play(app: FastAPI, password: str) -> bool:
    """Play the story into the app's database. Returns False if it was already played."""
    if await already_played(app):
        return False
    settings = app.state.settings
    app.state.triager = Triager(
        llm=None, timeout_seconds=settings.llm_timeout_seconds, monthly_token_budget=0
    )
    cast = await _cast(app, password)
    try:
        timeline = Timeline(now=utcnow())
        plan_story(timeline, cast)
        await timeline.play()
    finally:
        for client in cast.clients.values():
            await client.aclose()
    return True


async def main() -> None:
    settings = get_settings()
    if settings.is_production:
        sys.exit("Refusing to write demo history in production.")
    password = os.environ.get("SEED_DEMO_PASSWORD", "")
    if not password:
        sys.exit("Set SEED_DEMO_PASSWORD to the password you used for the seed.")
    app = create_app(settings)
    try:
        played = await play(app, password)
    except StoryError as exc:
        sys.exit(f"The demo story stopped: {exc}")
    finally:
        await app.state.db.dispose()
    if played:
        print("Demo story played: 12 customers over five months.")
        print("Sign in as admin@voltline.test and open Reports to see it.")
    else:
        print("The demo story is already in this database; nothing was changed.")


if __name__ == "__main__":
    asyncio.run(main())
