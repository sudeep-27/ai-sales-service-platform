"""The recommendation ruleset: sizing assumptions, eligibility limits and factor weights.

These are expert-set business assumptions, not learned values (docs/AI_DESIGN.md §A). Every
run stores `RULESET_VERSION`, so a stored recommendation can always be explained and
reproduced. Change a number here ⇒ bump the version and note why in docs/DECISIONS.md.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

ENGINE_VERSION: Final = "rec-engine-2"
RULESET_VERSION: Final = "rec-rules-2026.11"

SUPPORTED_CATEGORIES: Final = ("solar", "cctv", "purifier")

# ---------------------------------------------------------------- shared

#: An item up to 10% over the customer's budget is shown with a warning; beyond that it is
#: excluded.
BUDGET_TOLERANCE: Final = Decimal("0.10")
#: Budget fit is full marks at or below 80% of the budget, falling to zero at 110%.
BUDGET_FULL_MARKS_RATIO: Final = 0.80
BUDGET_ZERO_RATIO: Final = 1.10
#: Being bigger than needed costs half as much score as being smaller.
OVERSIZE_PENALTY: Final = 0.5
#: Out-of-stock products are a hard exclusion by default (availability is not traded off
#: against a high score); an organisation can switch this off to show them with a warning.
EXCLUDE_OUT_OF_STOCK: Final = True
#: Availability scores: in stock / made to order / out of stock (only when not excluded).
AVAILABILITY_IN_STOCK: Final = 1.0
AVAILABILITY_MADE_TO_ORDER: Final = 0.6
AVAILABILITY_OUT_OF_STOCK: Final = 0.3
#: How many recommendations a run returns, and how many "closest" options when none fit.
TOP_N: Final = 5
NEAREST_N: Final = 3

# ---------------------------------------------------------------- solar

#: Average peak sun hours per day (Karnataka) and system performance ratio.
SOLAR_PEAK_SUN_HOURS: Final = 4.5
SOLAR_PERFORMANCE_RATIO: Final = 0.75
#: Default electricity tariff used to turn a monthly bill into units (₹ per unit).
SOLAR_DEFAULT_TARIFF: Final = Decimal("8.00")
#: Shadow-free roof area one kW of panels needs.
SOLAR_SQFT_PER_KW: Final = 100.0
#: Eligible kits are between 85% and 150% of the size the customer needs: smaller ones will
#: not cover the bill; much bigger ones mostly cost more.
SOLAR_MIN_SIZE_RATIO: Final = 0.85
SOLAR_MAX_SIZE_RATIO: Final = 1.50
#: When the roof or the sanctioned load caps the size, a system that fits is better than
#: none, so smaller kits are accepted down to 70% of the cap (found by evaluation, ADR-036).
SOLAR_MIN_SIZE_RATIO_LIMITED: Final = 0.70
SOLAR_WARRANTY_FULL_MARKS_MONTHS: Final = 60
SOLAR_PANEL_TECHNOLOGY: Final[dict[str, float]] = {
    "topcon": 1.0,
    "bifacial": 1.0,
    "mono perc": 0.85,
    "monocrystalline": 0.8,
    "mono": 0.8,
    "polycrystalline": 0.6,
    "poly": 0.6,
}
SOLAR_UNKNOWN_TECHNOLOGY: Final = 0.5
#: Share of the roof that stays usable with shade (a site survey measures the real figure).
SOLAR_SHADE_USABLE: Final[dict[str, float]] = {
    "none": 1.0,
    "partial": 0.8,
    "heavy": 0.5,
    "unsure": 1.0,
}
SOLAR_ROOF_TYPES: Final[dict[str, str]] = {
    "rcc_flat": "flat concrete (RCC) roof",
    "sloped_tile": "sloped tiled roof",
    "metal_sheet": "metal-sheet roof",
    "ground": "ground-mounted",
    "unsure": "roof type not given",
}
SOLAR_WEIGHTS: Final[dict[str, float]] = {
    "capacity": 0.35,
    "budget": 0.25,
    "technology": 0.15,
    "warranty": 0.10,
    "brand": 0.05,
    "availability": 0.10,
}

# ---------------------------------------------------------------- CCTV

#: Floor area one indoor camera covers, by kind of premises.
CCTV_SQFT_PER_CAMERA: Final[dict[str, float]] = {
    "home": 600.0,
    "shop": 500.0,
    "office": 700.0,
    "warehouse": 1500.0,
}
CCTV_OUTDOOR_EXTRA_CAMERAS: Final = 2
#: Average recorded stream per camera (H.265, 2 MP) and recording hours per day.
CCTV_MBPS_PER_CAMERA: Final = 1.0
CCTV_RECORDING_HOURS: Final = 24
CCTV_RESOLUTION_FULL_MARKS_MP: Final = 4.0
CCTV_WARRANTY_FULL_MARKS_MONTHS: Final = 24
CCTV_WEIGHTS: Final[dict[str, float]] = {
    "coverage": 0.30,
    "features": 0.25,
    "budget": 0.20,
    "resolution": 0.10,
    "warranty": 0.10,
    "availability": 0.05,
}

# ---------------------------------------------------------------- water purifiers

#: Above this TDS (ppm) water needs reverse osmosis; between LOW and HIGH, RO is still
#: required; below LOW, municipal water is fine with UV/UF (which keep the minerals).
PURIFIER_TDS_HIGH: Final = 500
PURIFIER_TDS_LOW: Final = 200
#: When the TDS is unknown we assume this, by water source (and say so).
PURIFIER_ASSUMED_TDS: Final[dict[str, int]] = {
    "borewell": 800,
    "tanker": 800,
    "mixed": 800,
    "municipal": 300,
}
#: Drinking and cooking water per person per day (litres).
PURIFIER_LITRES_PER_PERSON: Final = 3.0
#: The tank should hold about half a day's water, and at least this much.
PURIFIER_MIN_STORAGE_LITRES: Final = 5.0
#: Below this many hours of electricity a day, electric purifiers get a warning.
PURIFIER_MIN_POWER_HOURS: Final = 6.0
#: With less power than that, electric purifiers lose this much technology fit (they will
#: often have no water), so a gravity purifier can win; the order among electric ones stays.
PURIFIER_LOW_POWER_PENALTY: Final = 0.4
PURIFIER_RO_TECHNOLOGIES: Final = frozenset({"RO", "RO+UV", "RO+UV+UF"})
PURIFIER_NON_ELECTRIC: Final = frozenset({"UF"})
#: How well each technology suits each kind of water (1 = ideal).
PURIFIER_TECHNOLOGY_FIT: Final[dict[str, dict[str, float]]] = {
    "high": {"RO+UV+UF": 1.0, "RO+UV": 0.95, "RO": 0.8},
    "medium": {"RO+UV+UF": 1.0, "RO+UV": 1.0, "RO": 0.8},
    "low_municipal": {"UV": 1.0, "UF": 0.8, "RO+UV+UF": 0.6, "RO+UV": 0.6, "RO": 0.5},
    "low_other": {"UV": 0.9, "RO+UV+UF": 0.85, "RO+UV": 0.85, "RO": 0.7},
}
PURIFIER_WARRANTY_FULL_MARKS_MONTHS: Final = 24
#: Running cost uses the product's `annual_maintenance_inr` (filters, service visit); a
#: product without it gets a neutral 0.5 and says so.
PURIFIER_WEIGHTS: Final[dict[str, float]] = {
    "technology": 0.35,
    "capacity": 0.20,
    "budget": 0.20,
    "maintenance": 0.10,
    "warranty": 0.10,
    "availability": 0.05,
}

#: Display names of the factors, per category (for settings and comparison views).
FACTOR_LABELS: Final[dict[str, dict[str, str]]] = {
    "solar": {
        "capacity": "Size fit",
        "budget": "Budget fit / value for money",
        "technology": "Panel technology",
        "warranty": "Warranty",
        "brand": "Brand preference",
        "availability": "Availability",
    },
    "cctv": {
        "coverage": "Coverage fit",
        "features": "Feature match",
        "budget": "Budget fit / value for money",
        "resolution": "Picture quality",
        "warranty": "Warranty",
        "availability": "Availability",
    },
    "purifier": {
        "technology": "Technology fit",
        "capacity": "Tank size",
        "budget": "Budget fit / value for money",
        "maintenance": "Yearly running cost",
        "warranty": "Warranty",
        "availability": "Availability",
    },
}

#: Product attributes shown side by side in the comparison view: (key, label, unit).
COMPARE_ATTRIBUTES: Final[dict[str, tuple[tuple[str, str, str | None], ...]]] = {
    "solar": (
        ("capacity_kw", "Capacity", "kW"),
        ("system_type", "System type", None),
        ("phase", "Phase", None),
        ("panel_technology", "Panel technology", None),
    ),
    "cctv": (
        ("channels", "Camera channels", None),
        ("resolution_mp", "Resolution", "MP"),
        ("night_vision", "Night vision", None),
        ("audio", "Audio", None),
        ("remote_viewing", "Phone viewing", None),
        ("outdoor_rated", "Outdoor rated", None),
        ("storage_tb", "Storage", "TB"),
    ),
    "purifier": (
        ("technology", "Technology", None),
        ("storage_litres", "Tank", "L"),
        ("max_tds_ppm", "Max input TDS", "ppm"),
        ("annual_maintenance_inr", "Yearly maintenance", "₹"),
    ),
}

WEIGHTS: Final[dict[str, dict[str, float]]] = {
    "solar": SOLAR_WEIGHTS,
    "cctv": CCTV_WEIGHTS,
    "purifier": PURIFIER_WEIGHTS,
}
