"""Recommendation engine: golden scenarios and properties (docs/AI_DESIGN.md §A, Evaluation).

The golden scenarios are hand-written: each states the customer's answers, which products
must be eligible, the expected first choice and, where it matters, why others are excluded.
The catalogues below are fixtures written for these tests (not the demo seed), so the
expectations do not change when the demo catalogue does.
"""

from __future__ import annotations

import itertools
import uuid
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

import pytest

from app.ai.recommender import rules
from app.ai.recommender.config import Config
from app.ai.recommender.engine import (
    Candidate,
    CctvNeeds,
    Needs,
    PurifierNeeds,
    Result,
    SolarNeeds,
    budget_fit,
    capacity_fit,
    inr,
    recommend,
)


def product(
    sku: str,
    price: str,
    specs: dict[str, Any],
    *,
    warranty: int = 12,
    available: int = 5,
    stocked: bool = True,
    brand: str | None = None,
) -> Candidate:
    return Candidate(
        product_id=uuid.uuid5(uuid.NAMESPACE_URL, sku),
        sku=sku,
        name=sku.replace("-", " ").title(),
        brand=brand,
        price=Decimal(price),
        warranty_months=warranty,
        specifications=specs,
        is_stocked=stocked,
        available=available if stocked else 0,
    )


def solar(
    kw: float, system: str, phase: str = "Single phase", tech: str = "Mono PERC"
) -> dict[str, Any]:
    return {"capacity_kw": kw, "system_type": system, "phase": phase, "panel_technology": tech}


SOLAR = [
    product("S-ON-2KW", "120000", solar(2, "On-grid"), warranty=60, available=3),
    product("S-ON-3KW", "175000", solar(3, "On-grid"), warranty=60, brand="Waaree"),
    product("S-ON-4KW", "235000", solar(4, "On-grid", tech="TOPCon"), warranty=60, available=2),
    product(
        "S-ON-5KW-3P",
        "280000",
        solar(5, "On-grid", "Three phase", "Bifacial"),
        warranty=60,
        available=1,
    ),
    product("S-HY-3KW", "240000", solar(3, "Hybrid"), warranty=60, brand="Luminous"),
    product("S-HY-5KW", "330000", solar(5, "Hybrid"), warranty=60, available=0),
    product(
        "S-OFF-2KW",
        "160000",
        solar(2, "Off-grid", tech="Polycrystalline"),
        warranty=24,
        stocked=False,
    ),
    product(
        "S-ON-10KW-3P",
        "560000",
        solar(10, "On-grid", "Three phase", "Bifacial"),
        warranty=60,
        available=1,
    ),
    product("S-PANEL", "14500", {"capacity_kw": 0.54, "system_type": "Component"}, warranty=300),
    product("S-NOCAP", "200000", {"system_type": "Hybrid"}),
]


def cctv(ch: int, mp: float, night: bool | None = True, **extra: Any) -> dict[str, Any]:
    specs: dict[str, Any] = {"channels": ch, "resolution_mp": mp, **extra}
    if night is not None:
        specs["night_vision"] = night
    return specs


CCTV = [
    product("C-KIT-2", "14000", cctv(2, 2, storage_tb=0.5, audio=False, remote_viewing=True)),
    product("C-KIT-4", "24500", cctv(4, 2, storage_tb=1, remote_viewing=True), available=10),
    product(
        "C-KIT-4-AUD",
        "32000",
        cctv(4, 4, storage_tb=2, audio=True, remote_viewing=True),
        warranty=24,
        available=2,
    ),
    product("C-KIT-8", "46500", cctv(8, 4, storage_tb=2, remote_viewing=True), available=4),
    product("C-KIT-8-NONV", "39000", cctv(8, 5, night=False, storage_tb=2)),
    product(
        "C-KIT-16",
        "89000",
        cctv(16, 4, storage_tb=4, audio=True, remote_viewing=True),
        warranty=24,
        stocked=False,
    ),
    product("C-DOME", "2400", cctv(1, 2)),
    product("C-NOCH", "9000", {"resolution_mp": 2, "night_vision": True}),
]


def purifier(tech: str, litres: float, max_tds: float) -> dict[str, Any]:
    return {"technology": tech, "storage_litres": litres, "max_tds_ppm": max_tds}


PURIFIERS = [
    product("P-RO-UV-8", "16900", purifier("RO+UV", 8, 2000), available=15),
    product("P-RO-UV-UF-10", "21900", purifier("RO+UV+UF", 10, 2500), available=8),
    product("P-RO-7", "12900", purifier("RO", 7, 1500)),
    product("P-UV-7", "9900", purifier("UV", 7, 300), available=2),
    product("P-UF-6", "7000", purifier("UF", 6, 300), warranty=6, available=4),
    product("P-RO-UV-15", "34000", purifier("RO+UV", 15, 3000), warranty=24, stocked=False),
    product("P-NOTECH", "8000", {"storage_litres": 8}),
]

CATALOGUES = {"solar": SOLAR, "cctv": CCTV, "purifier": PURIFIERS}


@dataclass(frozen=True)
class Scenario:
    name: str
    category: str
    needs: Needs
    top: str | None
    eligible: frozenset[str]
    #: sku -> text that must appear in one of its exclusion reasons
    excluded_because: tuple[tuple[str, str], ...] = ()


def S(  # noqa: N802 - reads like a table row
    name: str,
    category: str,
    needs: Needs,
    top: str | None,
    eligible: set[str],
    *because: tuple[str, str],
) -> Scenario:
    return Scenario(name, category, needs, top, frozenset(eligible), tuple(because))


SINGLE = "single"
GOLDEN: list[Scenario] = [
    # ------------------------------------------------------------------ solar (13)
    S(
        "solar: 300 units, no other limits",
        "solar",
        SolarNeeds(SINGLE, monthly_units=300),
        "S-ON-3KW",
        {"S-ON-3KW", "S-ON-4KW", "S-HY-3KW"},
        ("S-ON-2KW", "Too small"),
        ("S-PANEL", "single component"),
        ("S-NOCAP", "Capacity is not listed"),
    ),
    S(
        "solar: 400 units on a single-phase connection",
        "solar",
        SolarNeeds(SINGLE, monthly_units=400),
        "S-ON-4KW",
        {"S-ON-4KW"},
        ("S-ON-5KW-3P", "three-phase"),
        ("S-ON-3KW", "Too small"),
        ("S-HY-5KW", "Out of stock"),
    ),
    S(
        "solar: 400 units on a three-phase connection",
        "solar",
        SolarNeeds("three", monthly_units=400),
        "S-ON-4KW",
        {"S-ON-4KW", "S-ON-5KW-3P"},
        ("S-HY-5KW", "Out of stock"),
    ),
    S(
        "solar: needs 4 hours of backup",
        "solar",
        SolarNeeds(SINGLE, monthly_units=400, backup_hours=4),
        None,  # the only suitable kit is out of stock: availability is a hard limit
        set(),
        ("S-ON-4KW", "No battery backup"),
        ("S-HY-5KW", "Out of stock"),
    ),
    S(
        "solar: off-grid, 250 units",
        "solar",
        SolarNeeds(SINGLE, monthly_units=250, system_type="off_grid"),
        "S-HY-3KW",
        {"S-HY-3KW"},
        ("S-OFF-2KW", "Too small"),
        ("S-ON-3KW", "No battery backup"),
    ),
    S(
        "solar: off-grid, 200 units",
        "solar",
        SolarNeeds(SINGLE, monthly_units=200, system_type="off_grid"),
        "S-OFF-2KW",
        {"S-OFF-2KW"},
        ("S-HY-3KW", "Much bigger"),
    ),
    S(
        "solar: only the bill is known (default tariff)",
        "solar",
        SolarNeeds(SINGLE, monthly_bill=Decimal("3000")),
        "S-ON-4KW",
        {"S-ON-4KW"},
    ),
    S(
        "solar: roof space limits the size",
        "solar",
        SolarNeeds(SINGLE, monthly_units=600, roof_area_sqft=300),
        "S-ON-3KW",
        {"S-ON-3KW", "S-HY-3KW"},
        ("S-ON-4KW", "sq ft of roof"),
    ),
    S(
        "solar: sanctioned load limits the size",
        "solar",
        SolarNeeds(SINGLE, monthly_units=500, sanctioned_load_kw=3),
        "S-ON-3KW",
        {"S-ON-3KW", "S-HY-3KW"},
        ("S-ON-4KW", "sanctioned load"),
    ),
    S(
        "solar: a budget rules out the pricier kits",
        "solar",
        SolarNeeds(SINGLE, monthly_units=300, budget=Decimal("180000")),
        "S-ON-3KW",
        {"S-ON-3KW"},
        ("S-ON-4KW", "over your budget"),
        ("S-HY-3KW", "over your budget"),
    ),
    S(
        "solar: slightly over budget is still shown",
        "solar",
        SolarNeeds(SINGLE, monthly_units=300, budget=Decimal("170000")),
        "S-ON-3KW",
        {"S-ON-3KW"},
    ),
    S(
        "solar: far more than any kit (no match)",
        "solar",
        SolarNeeds(SINGLE, monthly_units=2000),
        None,
        set(),
        ("S-ON-10KW-3P", "Too small"),
    ),
    S(
        "solar: brand preference is only a small factor",
        "solar",
        SolarNeeds(SINGLE, monthly_units=300, brand="Luminous"),
        "S-ON-3KW",
        {"S-ON-3KW", "S-ON-4KW", "S-HY-3KW"},
    ),
    # ------------------------------------------------------------------ CCTV (10)
    S(
        "cctv: home, 1,200 sq ft, 2 entrances",
        "cctv",
        CctvNeeds("home", 1200, 2),
        "C-KIT-4-AUD",
        {"C-KIT-4", "C-KIT-4-AUD", "C-KIT-8", "C-KIT-16"},
        ("C-KIT-2", "Supports 2 cameras"),
        ("C-KIT-8-NONV", "No night vision"),
        ("C-NOCH", "channels is not listed"),
    ),
    S(
        "cctv: same home on a 25,000 budget",
        "cctv",
        CctvNeeds("home", 1200, 2, budget=Decimal("25000")),
        "C-KIT-4",
        {"C-KIT-4"},
        ("C-KIT-4-AUD", "over your budget"),
    ),
    S(
        "cctv: small shop needs two cameras",
        "cctv",
        CctvNeeds("shop", 400, 1),
        "C-KIT-2",
        {"C-KIT-2", "C-KIT-4", "C-KIT-4-AUD", "C-KIT-8", "C-KIT-16"},
        ("C-DOME", "Supports 1 camera;"),
    ),
    S(
        "cctv: sound recording asked for",
        "cctv",
        CctvNeeds("home", 1200, 2, audio=True),
        "C-KIT-4-AUD",
        {"C-KIT-4", "C-KIT-4-AUD", "C-KIT-8", "C-KIT-16"},
    ),
    S(
        "cctv: warehouse with outdoor coverage",
        "cctv",
        CctvNeeds("warehouse", 6000, 2, outdoor=True),
        "C-KIT-8",
        {"C-KIT-8", "C-KIT-16"},
        ("C-KIT-4", "you need 8"),
    ),
    S(
        "cctv: night vision not needed",
        "cctv",
        CctvNeeds("home", 1200, 2, night_vision=False),
        "C-KIT-4-AUD",
        {"C-KIT-4", "C-KIT-4-AUD", "C-KIT-8", "C-KIT-8-NONV", "C-KIT-16"},
    ),
    S(
        "cctv: 30 days of recordings",
        "cctv",
        CctvNeeds("home", 1200, 2, recording_days=30),
        "C-KIT-4-AUD",
        {"C-KIT-4", "C-KIT-4-AUD", "C-KIT-8", "C-KIT-16"},
    ),
    S(
        "cctv: 20 cameras is beyond every kit (no match)",
        "cctv",
        CctvNeeds("office", 7000, 10),
        None,
        set(),
        ("C-KIT-16", "you need 20"),
    ),
    S(
        "cctv: shop without remote viewing",
        "cctv",
        CctvNeeds("shop", 400, 1, remote_viewing=False),
        "C-KIT-2",
        {"C-KIT-2", "C-KIT-4", "C-KIT-4-AUD", "C-KIT-8", "C-KIT-16"},
    ),
    S(
        "cctv: budget below every kit (no match)",
        "cctv",
        CctvNeeds("shop", 400, 1, budget=Decimal("10000")),
        None,
        set(),
        ("C-KIT-2", "over your budget"),
    ),
    # ------------------------------------------------------------------ purifiers (10)
    S(
        "purifier: borewell, TDS unknown, family of 4",
        "purifier",
        PurifierNeeds("borewell", 4),
        "P-RO-UV-8",
        {"P-RO-UV-8", "P-RO-UV-UF-10", "P-RO-7", "P-RO-UV-15"},
        ("P-UV-7", "needs RO"),
        ("P-UF-6", "needs RO"),
        ("P-NOTECH", "technology is not listed"),
    ),
    S(
        "purifier: low-TDS municipal water",
        "purifier",
        PurifierNeeds("municipal", 3, tds_ppm=120),
        "P-UV-7",
        {"P-RO-UV-8", "P-RO-UV-UF-10", "P-RO-7", "P-UV-7", "P-UF-6", "P-RO-UV-15"},
    ),
    S(
        "purifier: medium-TDS municipal water",
        "purifier",
        PurifierNeeds("municipal", 4, tds_ppm=350),
        "P-RO-UV-8",
        {"P-RO-UV-8", "P-RO-UV-UF-10", "P-RO-7", "P-RO-UV-15"},
        ("P-UV-7", "needs RO"),
    ),
    S(
        "purifier: very hard tanker water",
        "purifier",
        PurifierNeeds("tanker", 4, tds_ppm=1800),
        "P-RO-UV-8",
        {"P-RO-UV-8", "P-RO-UV-UF-10", "P-RO-UV-15"},
        ("P-RO-7", "up to 1500 ppm"),
    ),
    S(
        "purifier: extremely hard borewell water",
        "purifier",
        PurifierNeeds("borewell", 4, tds_ppm=2800),
        "P-RO-UV-15",
        {"P-RO-UV-15"},
        ("P-RO-UV-UF-10", "up to 2500 ppm"),
    ),
    S(
        "purifier: low-TDS borewell water still needs germ killing",
        "purifier",
        PurifierNeeds("borewell", 4, tds_ppm=150),
        "P-UV-7",
        {"P-RO-UV-8", "P-RO-UV-UF-10", "P-RO-7", "P-UV-7", "P-RO-UV-15"},
        ("P-UF-6", "UF alone"),
    ),
    S(
        "purifier: only 4 hours of electricity",
        "purifier",
        PurifierNeeds("borewell", 4, power_hours=4),
        "P-RO-UV-8",
        {"P-RO-UV-8", "P-RO-UV-UF-10", "P-RO-7", "P-RO-UV-15"},
    ),
    S(
        "purifier: tight budget",
        "purifier",
        PurifierNeeds("borewell", 4, budget=Decimal("15000")),
        "P-RO-7",
        {"P-RO-7"},
        ("P-RO-UV-8", "over your budget"),
    ),
    S(
        "purifier: large household on municipal water",
        "purifier",
        PurifierNeeds("municipal", 10, tds_ppm=100),
        "P-UV-7",
        {"P-RO-UV-8", "P-RO-UV-UF-10", "P-RO-7", "P-UV-7", "P-UF-6", "P-RO-UV-15"},
    ),
    S(
        "purifier: municipal water, TDS unknown",
        "purifier",
        PurifierNeeds("municipal", 4),
        "P-RO-UV-8",
        {"P-RO-UV-8", "P-RO-UV-UF-10", "P-RO-7", "P-RO-UV-15"},
    ),
]


def run(scenario: Scenario) -> Result:
    return recommend(scenario.category, scenario.needs, CATALOGUES[scenario.category])


def test_there_are_at_least_ten_scenarios_per_category() -> None:
    for category in rules.SUPPORTED_CATEGORIES:
        assert sum(1 for s in GOLDEN if s.category == category) >= 10


@pytest.mark.parametrize("scenario", GOLDEN, ids=[s.name for s in GOLDEN])
def test_golden_scenario(scenario: Scenario) -> None:
    result = run(scenario)
    excluded = {e.candidate.sku for e in result.excluded}
    eligible = {c.sku for c in CATALOGUES[scenario.category]} - excluded
    assert eligible == set(scenario.eligible), "hard filters must match exactly"
    shown = {r.candidate.sku for r in result.recommendations}
    assert shown <= eligible
    assert len(shown) == min(len(eligible), rules.TOP_N)
    top = result.recommendations[0].candidate.sku if result.recommendations else None
    assert top == scenario.top
    reasons = {e.candidate.sku: " | ".join(e.reasons) for e in result.excluded}
    for sku, text in scenario.excluded_because:
        assert text.lower() in reasons[sku].lower(), (sku, reasons.get(sku))
    if not result.recommendations:
        assert len(result.nearest) == min(rules.NEAREST_N, len(result.excluded))


# ---------------------------------------------------------------------- explanations


@pytest.mark.parametrize("scenario", GOLDEN, ids=[s.name for s in GOLDEN])
def test_every_factor_is_explained(scenario: Scenario) -> None:
    weights = rules.WEIGHTS[scenario.category]
    for rec in run(scenario).recommendations:
        assert [f.key for f in rec.factors] == list(weights)
        assert all(f.sentence and f.label for f in rec.factors)
        assert all(0 <= f.normalised <= 1 for f in rec.factors)
        assert rec.total_score == round(sum(f.contribution for f in rec.factors), 3)
        assert rec.headline


def test_weights_sum_to_one() -> None:
    for category, weights in rules.WEIGHTS.items():
        assert abs(sum(weights.values()) - 1) < 1e-9, category


def test_derived_requirements_are_shown() -> None:
    result = recommend("solar", SolarNeeds(SINGLE, monthly_units=405), SOLAR)
    derived = {d.key: d for d in result.derived}
    assert derived["required_kw"].value == 4.0  # 405 / (30 * 4.5 * 0.75)
    assert derived["roof_sqft"].value == 400
    roof = recommend("solar", SolarNeeds(SINGLE, monthly_units=600, roof_area_sqft=300), SOLAR)
    assert {d.key: d for d in roof.derived}["target_kw"].note == "limited by your roof space"
    bill = recommend("solar", SolarNeeds(SINGLE, monthly_bill=Decimal("3000")), SOLAR)
    assert any("₹8 per unit" in a for a in bill.assumptions)
    cameras = recommend("cctv", CctvNeeds("warehouse", 6000, 2, outdoor=True), CCTV)
    assert {d.key: d.value for d in cameras.derived}["cameras"] == 8
    water = recommend("purifier", PurifierNeeds("tanker", 2), PURIFIERS)
    assert {d.key: d.note for d in water.derived}["tds_ppm"] == "assumed for tanker water"


def test_warnings_explain_compromises() -> None:
    over = recommend(
        "solar", SolarNeeds(SINGLE, monthly_units=300, budget=Decimal("170000")), SOLAR
    )
    assert any("Slightly over your budget" in w for w in over.recommendations[0].warnings)
    allowed = Config(exclude_out_of_stock=False)
    backup = recommend(
        "solar", SolarNeeds(SINGLE, monthly_units=400, backup_hours=4), SOLAR, allowed
    )
    assert any("Out of stock" in w for w in backup.recommendations[0].warnings)
    storage = recommend("cctv", CctvNeeds("home", 1200, 2, recording_days=30), CCTV)
    kit4 = next(r for r in storage.recommendations if r.candidate.sku == "C-KIT-4")
    assert any("larger drive" in w for w in kit4.warnings)
    power = recommend("purifier", PurifierNeeds("borewell", 4, power_hours=4), PURIFIERS)
    assert all(any("electricity" in w for w in r.warnings) for r in power.recommendations)


# ---------------------------------------------------------------------- properties


def test_same_inputs_give_the_same_answer_in_any_order() -> None:
    for scenario in GOLDEN:
        first = run(scenario)
        again = recommend(
            scenario.category, scenario.needs, list(reversed(CATALOGUES[scenario.category]))
        )
        assert first == again, scenario.name


def _needs_grid() -> list[tuple[str, Needs]]:
    grid: list[tuple[str, Needs]] = []
    for units, phase, system, backup in itertools.product(
        (150, 300, 450, 800), ("single", "three"), ("unsure", "on_grid", "hybrid"), (0, 3)
    ):
        needs = SolarNeeds(phase, monthly_units=units, system_type=system, backup_hours=backup)
        grid.append(("solar", needs))
    for premises, area, entries, audio in itertools.product(
        ("home", "shop", "warehouse"), (300, 1200, 5000), (0, 2, 4), (False, True)
    ):
        grid.append(("cctv", CctvNeeds(premises, area, entries, audio=audio)))
    for source, tds, people in itertools.product(
        ("municipal", "borewell", "tanker"), (None, 100, 350, 1200, 2700), (1, 4, 9)
    ):
        grid.append(("purifier", PurifierNeeds(source, people, tds_ppm=tds)))
    return grid


BUDGETS = [Decimal(b) for b in ("5000", "15000", "30000", "150000", "250000", "400000", "900000")]


def test_more_budget_never_makes_a_product_ineligible() -> None:
    for category, needs in _needs_grid():
        previous: set[str] = set()
        for budget in BUDGETS:
            result = recommend(category, replace(needs, budget=budget), CATALOGUES[category])
            eligible = {e.candidate.sku for e in result.excluded}
            eligible = {c.sku for c in CATALOGUES[category]} - eligible
            assert previous <= eligible, (category, needs, budget)
            previous = eligible


def test_recommendations_respect_the_hard_limits() -> None:
    for category, needs in _needs_grid():
        for budget in (None, *BUDGETS):
            result = recommend(category, replace(needs, budget=budget), CATALOGUES[category])
            for rec in result.recommendations:
                if budget is not None:
                    assert rec.candidate.price <= budget * Decimal("1.10")
                specs = rec.candidate.specifications
                if isinstance(needs, SolarNeeds):
                    if needs.supply_phase == "single":
                        assert specs.get("phase") != "Three phase"
                    if needs.backup_hours > 0 or needs.system_type == "hybrid":
                        assert specs.get("system_type") != "On-grid"
                    assert specs.get("system_type") != "Component"
                if isinstance(needs, CctvNeeds):
                    cameras = next(d.value for d in result.derived if d.key == "cameras")
                    assert specs["channels"] >= cameras
                    assert specs.get("night_vision") is True
                if isinstance(needs, PurifierNeeds):
                    tds = next(d.value for d in result.derived if d.key == "tds_ppm")
                    assert specs["max_tds_ppm"] >= tds
                    if tds >= rules.PURIFIER_TDS_LOW:
                        assert specs["technology"].startswith("RO")
            ranks = [r.rank for r in result.recommendations]
            assert ranks == list(range(1, len(ranks) + 1))
            scores = [r.total_score for r in result.recommendations]
            assert scores == sorted(scores, reverse=True)
            assert len(result.recommendations) <= rules.TOP_N


def test_capacity_fit_prefers_the_closest_size() -> None:
    assert capacity_fit(4, 4) == 1
    # under-sizing costs twice as much as the same over-sizing
    assert capacity_fit(3, 4) < capacity_fit(5, 4)
    # a bigger requirement never makes an undersized system fit better
    for capacity in (1, 2, 3):
        fits = [capacity_fit(capacity, required) for required in (3, 4, 5, 6, 8)]
        assert fits == sorted(fits, reverse=True)
    # among undersized systems, the larger one always fits better
    assert capacity_fit(2, 5) < capacity_fit(3, 5) < capacity_fit(4, 5)


def test_budget_fit_bands() -> None:
    budget = Decimal("100000")
    assert budget_fit(Decimal("80000"), budget) == 1
    assert budget_fit(Decimal("110000"), budget) == 0
    assert budget_fit(Decimal("95000"), budget) == pytest.approx(0.5)


def test_rupee_formatting() -> None:
    assert inr(Decimal("185000")) == "₹1,85,000"
    assert inr(Decimal("12345678.50")) == "₹1,23,45,679"
    assert inr(Decimal("999")) == "₹999"


def test_unknown_category_is_refused() -> None:
    with pytest.raises(ValueError, match="No recommendation rules"):
        recommend("services", PurifierNeeds("municipal", 2), [])
    with pytest.raises(TypeError):
        recommend("solar", PurifierNeeds("municipal", 2), [])
