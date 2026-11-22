"""Explainable product recommendation: rule-based eligibility filters + weighted scoring.

This is a deterministic rules engine with expert-set weights (docs/AI_DESIGN.md §A), not a
trained model. Pure Python, no database or network, so every rule is unit-tested:

1. derive the requirement from the customer's answers (e.g. "you need about 3.9 kW");
2. exclude products that cannot work, with the reasons;
3. score the rest on weighted factors (0-1 each; weights per category sum to 1);
4. rank them deterministically (score, then capacity fit, then price, then SKU);
5. explain every factor in a plain sentence built from the numbers above.

Hard limits (technical fit, budget beyond the tolerance, out of stock unless the
organisation allows it) exclude a product whatever its score. Prices compared with a budget
are installed prices (product plus its installation charge). The weights come from
`config.Config` (the default ruleset unless an organisation overrides them); the score is a
normalised ranking score between 0 and 1, not a probability of anything.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.ai.recommender import rules
from app.ai.recommender.config import DEFAULT, Config

# ---------------------------------------------------------------- inputs


@dataclass(frozen=True, slots=True)
class Candidate:
    """A catalogue product as the engine sees it (prices are Decimal, never float)."""

    product_id: uuid.UUID
    sku: str
    name: str
    brand: str | None
    price: Decimal
    warranty_months: int
    specifications: Mapping[str, Any]
    is_stocked: bool
    #: Units free to sell right now (on hand minus reserved); 0 when none or not stocked.
    available: int = 0
    #: Charged on top of the price when the product needs installation (0 otherwise).
    installation_charge: Decimal = Decimal("0")

    @property
    def installed_price(self) -> Decimal:
        return self.price + self.installation_charge

    @property
    def availability(self) -> str:
        """in_stock | made_to_order | out_of_stock"""
        if not self.is_stocked:
            return "made_to_order"
        return "in_stock" if self.available > 0 else "out_of_stock"


@dataclass(frozen=True, slots=True)
class SolarNeeds:
    supply_phase: str  # "single" | "three"
    monthly_units: float | None = None
    monthly_bill: Decimal | None = None
    tariff: Decimal | None = None
    sanctioned_load_kw: float | None = None
    roof_area_sqft: float | None = None
    system_type: str = "unsure"  # on_grid | off_grid | hybrid | unsure
    backup_hours: float = 0.0
    budget: Decimal | None = None
    brand: str | None = None
    roof_type: str = "unsure"  # rcc_flat | sloped_tile | metal_sheet | ground | unsure
    shading: str = "none"  # none | partial | heavy | unsure


@dataclass(frozen=True, slots=True)
class CctvNeeds:
    premises: str  # home | shop | office | warehouse
    area_sqft: float
    entry_points: int
    outdoor: bool = False
    night_vision: bool = True
    audio: bool = False
    remote_viewing: bool = True
    recording_days: int = 15
    budget: Decimal | None = None
    #: The number of cameras the customer wants, when they know (overrides our estimate).
    cameras: int | None = None


@dataclass(frozen=True, slots=True)
class PurifierNeeds:
    water_source: str  # municipal | borewell | tanker | mixed
    household_size: int
    tds_ppm: int | None = None
    daily_litres: float | None = None
    power_hours: float = 24.0
    budget: Decimal | None = None


Needs = SolarNeeds | CctvNeeds | PurifierNeeds

# ---------------------------------------------------------------- outputs


@dataclass(frozen=True, slots=True)
class Derived:
    """One line of "what you need", shown to the user with the numbers behind it."""

    key: str
    label: str
    value: float
    unit: str | None
    text: str
    note: str | None = None


@dataclass(frozen=True, slots=True)
class Factor:
    key: str
    label: str
    weight: float
    raw: str
    normalised: float
    contribution: float
    sentence: str


@dataclass(frozen=True, slots=True)
class Recommendation:
    candidate: Candidate
    rank: int
    total_score: float
    factors: tuple[Factor, ...]
    warnings: tuple[str, ...]
    headline: str


@dataclass(frozen=True, slots=True)
class Exclusion:
    candidate: Candidate
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Result:
    category: str
    derived: tuple[Derived, ...]
    assumptions: tuple[str, ...]
    recommendations: tuple[Recommendation, ...]
    #: Excluded products, closest first (fewest reasons, then cheapest, then SKU).
    excluded: tuple[Exclusion, ...]
    engine_version: str = rules.ENGINE_VERSION
    ruleset_version: str = rules.RULESET_VERSION
    #: The weights used for this category, and where they came from.
    weights: Mapping[str, float] = field(default_factory=dict)
    config_source: str = "default"

    @property
    def nearest(self) -> tuple[Exclusion, ...]:
        """When nothing fits: the closest options and what ruled them out."""
        return () if self.recommendations else self.excluded[: rules.NEAREST_N]


# ---------------------------------------------------------------- formatting helpers


def inr(amount: Decimal) -> str:
    """₹ with Indian digit grouping, whole rupees: 185000 → ₹1,85,000."""
    whole = int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    digits = str(abs(whole))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join([*groups, tail])
    return f"{'-' if whole < 0 else ''}₹{digits}"


def _num(value: float) -> str:
    """Up to two decimals, no trailing zeros: 3.0 → "3", 0.54 → "0.54"."""
    return f"{round(value, 2):g}"


def _kw(value: float) -> str:
    return f"{_num(value)} kW"


def _warranty_text(months: int) -> str:
    if months <= 0:
        return "No warranty listed"
    if months % 12 == 0:
        return f"{months // 12}-year warranty"
    return f"{months}-month warranty"


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


# ---------------------------------------------------------------- shared scoring


def capacity_fit(capacity: float, required: float) -> float:
    """1 at an exact match; under-capacity costs fully, over-capacity half as much."""
    if required <= 0:
        return 1.0
    gap = (capacity - required) / required
    penalty = gap * rules.OVERSIZE_PENALTY if gap >= 0 else -gap
    return _clamp(1.0 - penalty)


def budget_fit(price: Decimal, budget: Decimal) -> float:
    """1 at or below 80% of the budget, falling linearly to 0 at 110%."""
    ratio = float(price / budget)
    if ratio <= rules.BUDGET_FULL_MARKS_RATIO:
        return 1.0
    if ratio >= rules.BUDGET_ZERO_RATIO:
        return 0.0
    span = rules.BUDGET_ZERO_RATIO - rules.BUDGET_FULL_MARKS_RATIO
    return _clamp((rules.BUDGET_ZERO_RATIO - ratio) / span)


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def _price_text(candidate: Candidate) -> str:
    """The installed price, with the installation charge spelled out when there is one."""
    if candidate.installation_charge > 0:
        return (
            f"{inr(candidate.installed_price)} installed "
            f"({inr(candidate.price)} + {inr(candidate.installation_charge)} installation)"
        )
    return inr(candidate.price)


def _budget_check(candidate: Candidate, budget: Decimal | None) -> tuple[str | None, str | None]:
    """(reason to exclude, warning) for the installed price against the budget."""
    if budget is None:
        return None, None
    price = candidate.installed_price
    if price > budget * (1 + rules.BUDGET_TOLERANCE):
        return (
            f"{_price_text(candidate)} is more than 10% over your budget of {inr(budget)}",
            None,
        )
    if price > budget:
        return None, f"Slightly over your budget ({inr(price - budget)} more)"
    return None, None


def _availability(candidate: Candidate) -> tuple[float, str]:
    if not candidate.is_stocked:
        return rules.AVAILABILITY_MADE_TO_ORDER, "Made to order"
    if candidate.available > 0:
        return rules.AVAILABILITY_IN_STOCK, "In stock"
    return rules.AVAILABILITY_OUT_OF_STOCK, "Out of stock right now (longer delivery)"


@dataclass(slots=True)
class _Scorer:
    """Collects factor values for one candidate, then weighs them."""

    weights: Mapping[str, float]
    labels: dict[str, str] = field(default_factory=dict)
    values: dict[str, tuple[float, str, str]] = field(default_factory=dict)

    def add(self, key: str, label: str, normalised: float, raw: str, sentence: str) -> None:
        self.labels[key] = label
        self.values[key] = (_clamp(normalised), raw, sentence)

    def factors(self) -> tuple[Factor, ...]:
        out: list[Factor] = []
        for key, weight in self.weights.items():
            normalised, raw, sentence = self.values[key]
            out.append(
                Factor(
                    key=key,
                    label=self.labels[key],
                    weight=weight,
                    raw=raw,
                    normalised=round(normalised, 4),
                    contribution=round(weight * normalised, 4),
                    sentence=sentence,
                )
            )
        return tuple(out)


def _add_common(
    scorer: _Scorer,
    candidate: Candidate,
    budget: Decimal | None,
    *,
    full_marks_months: int,
    value_per: Callable[[Candidate], float | None],
    unit: str,
    best_value: float | None,
) -> None:
    """Budget (or value for money), warranty and availability: the same for every category."""
    price = candidate.installed_price
    if budget is not None:
        fit = budget_fit(price, budget)
        text = _price_text(candidate)
        if price <= budget * Decimal(str(rules.BUDGET_FULL_MARKS_RATIO)):
            sentence = f"Well within your budget at {text}"
        elif price <= budget:
            sentence = f"Within your budget at {text}"
        else:
            sentence = f"Slightly over your budget at {text}"
        scorer.add("budget", "Budget fit", fit, inr(price), sentence)
    else:
        per = value_per(candidate)
        if per is None or best_value is None or per <= 0:
            scorer.add(
                "budget",
                "Value for money",
                0.5,
                inr(price),
                f"Priced at {_price_text(candidate)}; value per unit not comparable",
            )
        else:
            fit = best_value / per
            per_text = inr(Decimal(str(round(per, 2))))
            sentence = (
                f"Best price per {unit} of the matches ({per_text})"
                if fit >= 0.999
                else f"{per_text} per {unit}"
            )
            scorer.add("budget", "Value for money", fit, per_text, sentence)
    months = candidate.warranty_months
    scorer.add(
        "warranty",
        "Warranty",
        months / full_marks_months if full_marks_months else 0.0,
        f"{months} months",
        _warranty_text(months),
    )
    availability, text = _availability(candidate)
    scorer.add("availability", "Availability", availability, text, text)


# ---------------------------------------------------------------- category profiles


@dataclass(slots=True)
class _Context:
    derived: list[Derived]
    assumptions: list[str]
    numbers: dict[str, float]
    flags: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _Profile:
    derive: Callable[[Any], _Context]
    check: Callable[[_Context, Any, Candidate], tuple[list[str], list[str]]]
    score: Callable[[_Context, Any, Candidate, _Scorer], None]
    capacity_key: str
    full_marks_months: int
    value_per: Callable[[Candidate], float | None]
    unit: str
    #: Called once with the eligible products before scoring (for relative factors).
    prepare: Callable[[_Context, list[Candidate]], None] | None = None


# ----- solar


def _solar_derive(needs: SolarNeeds) -> _Context:
    assumptions: list[str] = []
    if needs.monthly_units is not None:
        units = needs.monthly_units
    else:
        if needs.monthly_bill is None:  # guarded by input validation
            raise ValueError("monthly units or the monthly bill is required")
        tariff = needs.tariff or rules.SOLAR_DEFAULT_TARIFF
        units = float(needs.monthly_bill / tariff)
        if needs.tariff is None:
            assumptions.append(
                f"Monthly units worked out from your bill at {inr(tariff)} per unit."
            )
    required = round(units / (30 * rules.SOLAR_PEAK_SUN_HOURS * rules.SOLAR_PERFORMANCE_RATIO), 2)
    target, note = required, None
    roof_kw: float | None = None
    usable = rules.SOLAR_SHADE_USABLE.get(needs.shading, 1.0)
    if needs.roof_area_sqft is not None:
        roof_kw = round(needs.roof_area_sqft * usable / rules.SOLAR_SQFT_PER_KW, 2)
        if roof_kw < target:
            target = roof_kw
            note = "limited by your roof space" + (" (allowing for shade)" if usable < 1 else "")
    grid_tied = needs.system_type != "off_grid"
    if grid_tied and needs.sanctioned_load_kw is not None and needs.sanctioned_load_kw < target:
        target, note = round(needs.sanctioned_load_kw, 2), "limited by your sanctioned load"
    needs_backup = needs.backup_hours > 0 or needs.system_type in ("off_grid", "hybrid")
    derived = [
        Derived(
            "monthly_units",
            "Monthly electricity use",
            round(units, 1),
            "units",
            f"{units:,.0f} units",
        ),
        Derived("required_kw", "Solar size for your use", required, "kW", f"{required:.1f} kW"),
        Derived("target_kw", "Size we looked for", target, "kW", f"{target:.1f} kW", note),
        Derived(
            "roof_sqft",
            "Shadow-free roof needed",
            round(target * rules.SOLAR_SQFT_PER_KW),
            "sq ft",
            f"about {target * rules.SOLAR_SQFT_PER_KW:,.0f} sq ft",
        ),
    ]
    if needs.roof_type != "unsure" or needs.shading not in ("none", "unsure"):
        shade_text = {
            "none": "no shade",
            "partial": "some shade",
            "heavy": "heavy shade",
            "unsure": "shade not known",
        }[needs.shading]
        derived.append(
            Derived(
                "roof",
                "Roof",
                usable,
                None,
                f"{rules.SOLAR_ROOF_TYPES[needs.roof_type].capitalize()}, {shade_text}",
                f"about {usable:.0%} of the roof counted as usable" if usable < 1 else None,
            )
        )
    if needs_backup:
        derived.append(
            Derived(
                "backup",
                "Battery backup",
                needs.backup_hours,
                "hours",
                f"{_num(needs.backup_hours)} hours" if needs.backup_hours else "needed",
                "hybrid or off-grid systems only",
            )
        )
    assumptions.append(
        f"Assumes {_num(rules.SOLAR_PEAK_SUN_HOURS)} peak sun hours a day and "
        f"{rules.SOLAR_PERFORMANCE_RATIO:.0%} system efficiency (typical for Karnataka)."
    )
    assumptions.append(
        "Estimate: the final design needs a site survey (shading and roof structure)."
    )
    if needs.shading == "partial":
        assumptions.append("Some shade: we counted about 80% of the roof as usable.")
    if needs.shading == "heavy":
        assumptions.append(
            "Heavy shade: we counted about half the roof; a site survey may find rooftop "
            "solar unsuitable."
        )
    if needs.roof_type == "metal_sheet":
        assumptions.append(
            "Metal-sheet roofs need a special mounting structure; the installation quote may "
            "differ."
        )
    numbers = {"units": units, "required": required, "target": target}
    if roof_kw is not None:
        numbers["roof_kw"] = roof_kw
    flags = {
        "needs_backup": needs_backup,
        "heavy_shade": needs.shading == "heavy",
        "size_capped": note is not None,
    }
    return _Context(derived, assumptions, numbers, flags)


def _solar_check(
    ctx: _Context, needs: SolarNeeds, candidate: Candidate
) -> tuple[list[str], list[str]]:
    specs = candidate.specifications
    reasons: list[str] = []
    warnings: list[str] = []
    system = _text(specs.get("system_type")).lower()
    if system == "component":
        reasons.append("A single component, not a complete system")
    capacity = _number(specs.get("capacity_kw"))
    if capacity is None or capacity <= 0:
        reasons.append("Capacity is not listed")
        return reasons, warnings
    target = ctx.numbers["target"]
    minimum = (
        rules.SOLAR_MIN_SIZE_RATIO_LIMITED
        if ctx.flags.get("size_capped")
        else rules.SOLAR_MIN_SIZE_RATIO
    )
    if capacity < target * minimum:
        reasons.append(f"Too small: {_kw(capacity)} for the {target:.1f} kW you need")
    elif capacity > target * rules.SOLAR_MAX_SIZE_RATIO:
        reasons.append(f"Much bigger than you need: {_kw(capacity)} for {target:.1f} kW")
    roof_kw = ctx.numbers.get("roof_kw")
    if roof_kw is not None and capacity > roof_kw + 1e-9 and needs.roof_area_sqft is not None:
        reasons.append(
            f"Needs about {capacity * rules.SOLAR_SQFT_PER_KW:,.0f} sq ft of roof; "
            f"you have {needs.roof_area_sqft:,.0f}"
        )
    grid_product = system in ("on-grid", "hybrid")
    if (
        grid_product
        and needs.system_type != "off_grid"
        and needs.sanctioned_load_kw is not None
        and capacity > needs.sanctioned_load_kw + 1e-9
    ):
        reasons.append(f"Bigger than your sanctioned load of {_kw(needs.sanctioned_load_kw)}")
    if _text(specs.get("phase")).lower() == "three phase" and needs.supply_phase == "single":
        reasons.append("Needs a three-phase electricity connection")
    if ctx.flags["needs_backup"] and system == "on-grid":
        reasons.append("No battery backup (on-grid only)")
    if needs.system_type == "on_grid" and system == "off-grid":
        reasons.append("Off-grid systems cannot send power to the grid")
    roof_types = specs.get("roof_types")
    if (
        needs.roof_type != "unsure"
        and isinstance(roof_types, list)
        and roof_types
        and needs.roof_type not in roof_types
    ):
        reasons.append(f"Not designed for a {rules.SOLAR_ROOF_TYPES[needs.roof_type]}")
    if not system:
        warnings.append("System type is not listed; check with sales")
    if ctx.flags["heavy_shade"]:
        warnings.append("Heavy shade on the roof: confirm with a site survey before buying")
    return reasons, warnings


def _technology_score(technology: str) -> float:
    key = technology.lower()
    if key in rules.SOLAR_PANEL_TECHNOLOGY:
        return rules.SOLAR_PANEL_TECHNOLOGY[key]
    for name in sorted(rules.SOLAR_PANEL_TECHNOLOGY, key=len, reverse=True):
        if name in key:
            return rules.SOLAR_PANEL_TECHNOLOGY[name]
    return rules.SOLAR_UNKNOWN_TECHNOLOGY


def _solar_score(ctx: _Context, needs: SolarNeeds, candidate: Candidate, scorer: _Scorer) -> None:
    specs = candidate.specifications
    capacity = _number(specs.get("capacity_kw")) or 0.0
    target = ctx.numbers["target"]
    sentence = (
        f"{_kw(capacity)} covers the {target:.1f} kW you need"
        if capacity >= target
        else f"{_kw(capacity)} is a little below the {target:.1f} kW you need"
    )
    scorer.add("capacity", "Size fit", capacity_fit(capacity, target), _kw(capacity), sentence)
    technology = _text(specs.get("panel_technology"))
    if technology:
        scorer.add(
            "technology",
            "Panel technology",
            _technology_score(technology),
            technology,
            f"{technology} panels",
        )
    else:
        scorer.add(
            "technology",
            "Panel technology",
            rules.SOLAR_UNKNOWN_TECHNOLOGY,
            "not listed",
            "Panel technology not listed",
        )
    if needs.brand:
        match = bool(candidate.brand) and _text(candidate.brand).lower() == needs.brand.lower()
        scorer.add(
            "brand",
            "Brand preference",
            1.0 if match else 0.0,
            candidate.brand or "not listed",
            "Your preferred brand" if match else f"Not your preferred brand ({needs.brand})",
        )
    else:
        scorer.add(
            "brand", "Brand preference", 1.0, candidate.brand or "-", "No brand preference given"
        )


def _per_kw(candidate: Candidate) -> float | None:
    capacity = _number(candidate.specifications.get("capacity_kw"))
    return float(candidate.installed_price) / capacity if capacity else None


# ----- CCTV


def _cctv_derive(needs: CctvNeeds) -> _Context:
    per_camera = rules.CCTV_SQFT_PER_CAMERA[needs.premises]
    indoor = math.ceil(needs.area_sqft / per_camera)
    outdoor = rules.CCTV_OUTDOOR_EXTRA_CAMERAS if needs.outdoor else 0
    estimate = max(1, needs.entry_points + indoor + outdoor)
    cameras = needs.cameras if needs.cameras is not None else estimate
    storage_tb = round(
        cameras
        * rules.CCTV_MBPS_PER_CAMERA
        * 3600
        * rules.CCTV_RECORDING_HOURS
        * needs.recording_days
        / 8
        / 1_000_000,
        1,
    )
    parts = [f"{needs.entry_points} for entrances", f"{indoor} for {needs.area_sqft:,.0f} sq ft"]
    if outdoor:
        parts.append(f"{outdoor} outdoor")
    camera_note = (
        f"you asked for {cameras}; our estimate was {estimate} ({', '.join(parts)})"
        if needs.cameras is not None
        else ", ".join(parts)
    )
    derived = [
        Derived("cameras", "Cameras needed", cameras, None, str(cameras), camera_note),
        Derived(
            "storage_tb",
            "Recording storage",
            storage_tb,
            "TB",
            f"{storage_tb:.1f} TB",
            f"{needs.recording_days} days of recording",
        ),
    ]
    wanted = [
        label
        for label, on in (
            ("night vision", needs.night_vision),
            ("audio", needs.audio),
            ("remote viewing", needs.remote_viewing),
        )
        if on
    ]
    if wanted:
        derived.append(
            Derived("features", "Features asked for", len(wanted), None, ", ".join(wanted))
        )
    assumptions = [
        f"One indoor camera covers about {per_camera:,.0f} sq ft of a {needs.premises}.",
        f"Storage assumes {_num(rules.CCTV_MBPS_PER_CAMERA)} Mbps per camera, recording "
        f"{rules.CCTV_RECORDING_HOURS} hours a day.",
        "Camera positions are confirmed on a site visit.",
    ]
    return _Context(derived, assumptions, {"cameras": cameras, "storage_tb": storage_tb})


def _cctv_feature_status(needs: CctvNeeds, specs: Mapping[str, Any]) -> list[tuple[str, bool]]:
    """(feature, confirmed) for each feature the customer asked for, plus enough storage."""
    status: list[tuple[str, bool]] = []
    for label, wanted, key in (
        ("night vision", needs.night_vision, "night_vision"),
        ("audio", needs.audio, "audio"),
        ("remote viewing", needs.remote_viewing, "remote_viewing"),
        ("outdoor-rated cameras", needs.outdoor, "outdoor_rated"),
    ):
        if wanted:
            status.append((label, specs.get(key) is True))
    return status


def _cctv_check(
    ctx: _Context, needs: CctvNeeds, candidate: Candidate
) -> tuple[list[str], list[str]]:
    specs = candidate.specifications
    reasons: list[str] = []
    warnings: list[str] = []
    cameras = int(ctx.numbers["cameras"])
    channels = _number(specs.get("channels"))
    if channels is None or channels <= 0:
        reasons.append("Number of camera channels is not listed")
    elif channels < cameras:
        plural = "camera" if channels == 1 else "cameras"
        reasons.append(f"Supports {_num(channels)} {plural}; you need {cameras}")
    if needs.night_vision:
        if specs.get("night_vision") is False:
            reasons.append("No night vision")
        elif specs.get("night_vision") is not True:
            reasons.append("Night vision is not listed")
    for wanted, key, missing, unknown in (
        (needs.audio, "audio", "No audio recording", "Audio recording is not listed"),
        (
            needs.remote_viewing,
            "remote_viewing",
            "No remote viewing on a phone",
            "Remote viewing is not listed",
        ),
    ):
        if not wanted:
            continue
        if specs.get(key) is False:
            reasons.append(missing)
        elif specs.get(key) is not True:
            warnings.append(f"{unknown}; check with sales")
    if needs.outdoor:
        if specs.get("outdoor_rated") is False:
            reasons.append("Cameras are not rated for outdoor use")
        elif specs.get("outdoor_rated") is not True:
            warnings.append("Outdoor (weatherproof) rating is not listed; check with sales")
    storage = _number(specs.get("storage_tb"))
    need = ctx.numbers["storage_tb"]
    if storage is None:
        warnings.append("Storage size is not listed")
    elif storage + 1e-9 < need:
        warnings.append(
            f"Comes with {_num(storage)} TB; {need:.1f} TB is needed for "
            f"{needs.recording_days} days, so add a larger drive"
        )
    return reasons, warnings


def _cctv_score(ctx: _Context, needs: CctvNeeds, candidate: Candidate, scorer: _Scorer) -> None:
    specs = candidate.specifications
    cameras = int(ctx.numbers["cameras"])
    channels = _number(specs.get("channels")) or 0.0
    spare = int(channels) - cameras
    sentence = f"{_num(channels)} channels for {cameras} cameras" + (
        f" ({spare} spare for later)" if spare > 0 else ""
    )
    scorer.add(
        "coverage",
        "Coverage fit",
        capacity_fit(channels, cameras),
        f"{_num(channels)} ch",
        sentence,
    )
    status = _cctv_feature_status(needs, specs)
    storage = _number(specs.get("storage_tb"))
    enough = storage is not None and storage + 1e-9 >= ctx.numbers["storage_tb"]
    status.append(("enough storage", enough))
    met = sum(1 for _, ok in status if ok)
    missing = [label for label, ok in status if not ok]
    scorer.add(
        "features",
        "Feature match",
        met / len(status),
        f"{met}/{len(status)}",
        "Has everything you asked for"
        if not missing
        else f"Has {met} of {len(status)}; not confirmed: {', '.join(missing)}",
    )
    resolution = _number(specs.get("resolution_mp"))
    if resolution is None:
        scorer.add("resolution", "Picture quality", 0.5, "not listed", "Resolution not listed")
    else:
        scorer.add(
            "resolution",
            "Picture quality",
            resolution / rules.CCTV_RESOLUTION_FULL_MARKS_MP,
            f"{_num(resolution)} MP",
            f"{_num(resolution)} MP cameras",
        )


def _per_channel(candidate: Candidate) -> float | None:
    channels = _number(candidate.specifications.get("channels"))
    return float(candidate.installed_price) / channels if channels else None


# ----- water purifiers


_TECHNOLOGY_NEED = {
    "high": "RO (reverse osmosis), to bring the TDS down",
    "medium": "RO (reverse osmosis), to bring the TDS down",
    "low_municipal": "UV or UF is enough and keeps the minerals",
    "low_other": "UV or RO+UV, to kill germs",
}


def _normalise_technology(value: Any) -> str:
    return "".join(_text(value).upper().split())


def _purifier_derive(needs: PurifierNeeds) -> _Context:
    assumed = needs.tds_ppm is None
    tds = (
        needs.tds_ppm
        if needs.tds_ppm is not None
        else rules.PURIFIER_ASSUMED_TDS[needs.water_source]
    )
    if tds > rules.PURIFIER_TDS_HIGH:
        band = "high"
    elif tds >= rules.PURIFIER_TDS_LOW:
        band = "medium"
    else:
        band = "low_municipal" if needs.water_source == "municipal" else "low_other"
    daily = needs.daily_litres or needs.household_size * rules.PURIFIER_LITRES_PER_PERSON
    storage = max(rules.PURIFIER_MIN_STORAGE_LITRES, round(daily / 2, 1))
    derived = [
        Derived(
            "tds_ppm",
            "Dissolved solids (TDS)",
            tds,
            "ppm",
            f"{tds} ppm",
            f"assumed for {needs.water_source} water" if assumed else None,
        ),
        Derived("technology", "Purification needed", 0, None, _TECHNOLOGY_NEED[band]),
        Derived(
            "daily_litres",
            "Drinking and cooking water",
            round(daily, 1),
            "L",
            f"{_num(daily)} L a day",
        ),
        Derived("storage_litres", "Tank size", storage, "L", f"at least {_num(storage)} L"),
    ]
    assumptions: list[str] = []
    if assumed:
        assumptions.append(
            f"TDS not known: we assumed about {tds} ppm for {needs.water_source} water. "
            "A free water test confirms it."
        )
    if needs.daily_litres is None:
        assumptions.append(
            f"{_num(rules.PURIFIER_LITRES_PER_PERSON)} litres of drinking and cooking water "
            "per person a day."
        )
    numbers = {"tds": float(tds), "storage": storage, "daily": daily}
    return _Context(derived, assumptions, numbers, {"band": band})


def _purifier_check(
    ctx: _Context, needs: PurifierNeeds, candidate: Candidate
) -> tuple[list[str], list[str]]:
    specs = candidate.specifications
    reasons: list[str] = []
    warnings: list[str] = []
    band = ctx.flags["band"]
    tds = int(ctx.numbers["tds"])
    technology = _normalise_technology(specs.get("technology"))
    if not technology:
        reasons.append("Purification technology is not listed")
    elif band in ("high", "medium") and technology not in rules.PURIFIER_RO_TECHNOLOGIES:
        reasons.append(f"Your water needs RO (TDS about {tds} ppm); {technology} alone cannot")
    elif band == "low_other" and technology == "UF":
        reasons.append("UF alone does not kill germs in borewell or tanker water")
    max_tds = _number(specs.get("max_tds_ppm"))
    if max_tds is not None and max_tds < tds:
        reasons.append(f"Rated for water up to {_num(max_tds)} ppm; yours is about {tds} ppm")
    if (
        technology
        and technology not in rules.PURIFIER_NON_ELECTRIC
        and needs.power_hours < rules.PURIFIER_MIN_POWER_HOURS
    ):
        warnings.append(
            f"Needs electricity; you have power about {_num(needs.power_hours)} hours a day"
        )
    if band == "low_municipal" and technology in rules.PURIFIER_RO_TECHNOLOGIES:
        warnings.append("RO removes useful minerals from low-TDS water and wastes some water")
    if _number(specs.get("storage_litres")) is None:
        warnings.append("Tank size is not listed")
    return reasons, warnings


def _purifier_score(
    ctx: _Context, needs: PurifierNeeds, candidate: Candidate, scorer: _Scorer
) -> None:
    specs = candidate.specifications
    band = ctx.flags["band"]
    technology = _normalise_technology(specs.get("technology"))
    fit = rules.PURIFIER_TECHNOLOGY_FIT[band].get(technology, 0.5)
    low_power = (
        technology not in rules.PURIFIER_NON_ELECTRIC
        and needs.power_hours < rules.PURIFIER_MIN_POWER_HOURS
    )
    if low_power:
        fit = max(0.0, fit - rules.PURIFIER_LOW_POWER_PENALTY)
    water = {
        "high": "hard (high-TDS)",
        "medium": "medium-TDS",
        "low_municipal": "low-TDS municipal",
        "low_other": "low-TDS borewell or tanker",
    }[band]
    verb = (
        "is ideal for" if fit >= 0.9 else "suits" if fit >= 0.8 else "works, but is not ideal for"
    )
    sentence = f"{technology} {verb} {water} water"
    if low_power:
        sentence = (
            f"{technology} needs electricity; with about {_num(needs.power_hours)} hours a "
            f"day it often will not run"
        )
    elif technology in rules.PURIFIER_NON_ELECTRIC and needs.power_hours < 24:
        sentence += " and works without electricity"
    scorer.add("technology", "Technology fit", fit, technology, sentence)
    storage = _number(specs.get("storage_litres"))
    needed = ctx.numbers["storage"]
    if storage is None:
        scorer.add("capacity", "Tank size", 0.5, "not listed", "Tank size not listed")
    else:
        scorer.add(
            "capacity",
            "Tank size",
            capacity_fit(storage, needed),
            f"{_num(storage)} L",
            f"{_num(storage)} L tank for the {_num(needed)} L you need",
        )
    _purifier_maintenance(ctx, candidate, scorer)


def _purifier_prepare(ctx: _Context, eligible: list[Candidate]) -> None:
    costs = [
        cost
        for c in eligible
        if (cost := _number(c.specifications.get("annual_maintenance_inr"))) is not None
        and cost > 0
    ]
    if costs:
        ctx.numbers["best_maintenance"] = min(costs)


def _purifier_maintenance(ctx: _Context, candidate: Candidate, scorer: _Scorer) -> None:
    cost = _number(candidate.specifications.get("annual_maintenance_inr"))
    best = ctx.numbers.get("best_maintenance")
    if cost is None or best is None or cost <= 0:
        scorer.add(
            "maintenance",
            "Yearly running cost",
            0.5,
            "not listed",
            "Yearly maintenance cost not listed",
        )
        return
    yearly = inr(Decimal(str(cost)))
    scorer.add(
        "maintenance",
        "Yearly running cost",
        best / cost,
        f"{yearly}/yr",
        f"Lowest yearly upkeep of the matches ({yearly})"
        if cost <= best
        else f"About {yearly} a year for filters and service",
    )


def _per_litre(candidate: Candidate) -> float | None:
    storage = _number(candidate.specifications.get("storage_litres"))
    return float(candidate.installed_price) / storage if storage else None


_PROFILES: dict[str, _Profile] = {
    "solar": _Profile(
        _solar_derive,
        _solar_check,
        _solar_score,
        "capacity",
        rules.SOLAR_WARRANTY_FULL_MARKS_MONTHS,
        _per_kw,
        "kW",
    ),
    "cctv": _Profile(
        _cctv_derive,
        _cctv_check,
        _cctv_score,
        "coverage",
        rules.CCTV_WARRANTY_FULL_MARKS_MONTHS,
        _per_channel,
        "camera channel",
    ),
    "purifier": _Profile(
        _purifier_derive,
        _purifier_check,
        _purifier_score,
        "capacity",
        rules.PURIFIER_WARRANTY_FULL_MARKS_MONTHS,
        _per_litre,
        "litre of tank",
        _purifier_prepare,
    ),
}

_NEEDS_TYPES: dict[str, type[object]] = {
    "solar": SolarNeeds,
    "cctv": CctvNeeds,
    "purifier": PurifierNeeds,
}


# ---------------------------------------------------------------- entry point


def recommend(
    category: str,
    needs: Needs,
    candidates: Iterable[Candidate],
    config: Config | None = None,
) -> Result:
    """Rank `candidates` for `needs`. Deterministic: the same inputs give the same output."""
    profile = _PROFILES.get(category)
    if profile is None:
        raise ValueError(f"No recommendation rules for category {category!r}")
    config = config or DEFAULT
    weights = config.weights_for(category)
    if not isinstance(needs, _NEEDS_TYPES[category]):
        raise TypeError(f"{category} needs {_NEEDS_TYPES[category].__name__}")
    ctx = profile.derive(needs)
    budget = needs.budget
    eligible: list[tuple[Candidate, list[str]]] = []
    excluded: list[Exclusion] = []
    for candidate in sorted(candidates, key=lambda c: c.sku):
        reasons, warnings = profile.check(ctx, needs, candidate)
        reason, warning = _budget_check(candidate, budget)
        if reason:
            reasons.append(reason)
        if warning:
            warnings.append(warning)
        if candidate.availability == "out_of_stock":
            if config.exclude_out_of_stock:
                reasons.append("Out of stock right now")
            else:
                warnings.append("Out of stock right now, so delivery takes longer")
        if reasons:
            excluded.append(Exclusion(candidate, tuple(reasons)))
        else:
            eligible.append((candidate, warnings))

    if profile.prepare is not None:
        profile.prepare(ctx, [c for c, _ in eligible])
    per_unit = [profile.value_per(c) for c, _ in eligible]
    positive = [p for p in per_unit if p is not None and p > 0]
    best_value = min(positive) if positive else None

    scored: list[tuple[Candidate, tuple[Factor, ...], tuple[str, ...]]] = []
    for candidate, warnings in eligible:
        scorer = _Scorer(weights)
        profile.score(ctx, needs, candidate, scorer)
        _add_common(
            scorer,
            candidate,
            budget,
            full_marks_months=profile.full_marks_months,
            value_per=profile.value_per,
            unit=profile.unit,
            best_value=best_value,
        )
        scored.append((candidate, scorer.factors(), tuple(warnings)))

    def rank_key(item: tuple[Candidate, tuple[Factor, ...], tuple[str, ...]]) -> tuple[Any, ...]:
        candidate, factors, _ = item
        total = round(sum(f.contribution for f in factors), 3)
        capacity = next(f.normalised for f in factors if f.key == profile.capacity_key)
        return (-total, -capacity, candidate.installed_price, candidate.sku)

    ranked = sorted(scored, key=rank_key)[: rules.TOP_N]
    recommendations = tuple(
        Recommendation(
            candidate=candidate,
            rank=index,
            total_score=round(sum(f.contribution for f in factors), 3),
            factors=factors,
            warnings=warnings,
            headline=_headline(factors),
        )
        for index, (candidate, factors, warnings) in enumerate(ranked, start=1)
    )
    excluded.sort(key=lambda e: (len(e.reasons), e.candidate.installed_price, e.candidate.sku))
    return Result(
        category=category,
        derived=tuple(ctx.derived),
        assumptions=tuple(ctx.assumptions),
        recommendations=recommendations,
        excluded=tuple(excluded),
        weights=dict(weights),
        config_source=config.source,
    )


@dataclass(frozen=True, slots=True)
class Attribute:
    key: str
    label: str
    value: str  # "Not listed" when the product does not say


def describe(category: str, candidate: Candidate) -> tuple[Attribute, ...]:
    """The attributes that matter for `category`, formatted for a side-by-side comparison.
    Missing values are shown as "Not listed", never guessed."""
    out: list[Attribute] = []
    for key, label, unit in rules.COMPARE_ATTRIBUTES.get(category, ()):
        value = candidate.specifications.get(key)
        if value is None or value == "":
            text = "Not listed"
        elif isinstance(value, bool):
            text = "Yes" if value else "No"
        elif unit == "₹" and (number := _number(value)) is not None:
            text = f"{inr(Decimal(str(number)))} a year"
        elif (number := _number(value)) is not None:
            text = f"{_num(number)} {unit}" if unit else _num(number)
        else:
            text = str(value)
        out.append(Attribute(key, label, text))
    out.append(Attribute("warranty", "Warranty", _warranty_text(candidate.warranty_months)))
    return tuple(out)


def _headline(factors: Sequence[Factor]) -> str:
    """The two factors that contributed most, as one sentence."""
    top = sorted(factors, key=lambda f: (-f.contribution, f.key))[:2]
    first, *rest = [f.sentence for f in top]
    if not rest:
        return first
    second = rest[0]
    return f"{first}. {second[:1].upper()}{second[1:]}."
