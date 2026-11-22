"""The questionnaire: what we ask per category, validated before the engine sees it.

`QUESTIONNAIRES` describes the form (labels, help, units, options, limits) so the web app
renders it from the server's definition; the Pydantic models enforce the same limits.
`tests/unit/test_recommender.py` checks the two never drift apart.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints, ValidationError, field_validator

from app.ai.recommender.engine import CctvNeeds, Needs, PurifierNeeds, SolarNeeds
from app.core.errors import BusinessRuleError, FieldError
from app.core.money import Money
from app.core.schemas import InputModel

MAX_BUDGET = Decimal("100000000")


def _positive_amount(
    value: Decimal | None, *, minimum: Decimal, maximum: Decimal
) -> Decimal | None:
    if value is not None and not (minimum <= value <= maximum):
        raise ValueError(f"must be between {minimum} and {maximum}")
    return value


class SolarInputs(InputModel):
    monthly_units_kwh: float | None = Field(default=None, ge=10, le=100_000)
    monthly_bill_inr: Money | None = None
    tariff_inr_per_unit: Money | None = None
    supply_phase: Literal["single", "three"]
    sanctioned_load_kw: float | None = Field(default=None, gt=0, le=1000)
    roof_area_sqft: float | None = Field(default=None, ge=50, le=1_000_000)
    system_type: Literal["on_grid", "off_grid", "hybrid", "unsure"] = "unsure"
    backup_hours: float = Field(default=0, ge=0, le=24)
    budget_inr: Money | None = None
    brand: Annotated[str, StringConstraints(min_length=1, max_length=60)] | None = None
    roof_type: Literal["rcc_flat", "sloped_tile", "metal_sheet", "ground", "unsure"] = "unsure"
    shading: Literal["none", "partial", "heavy", "unsure"] = "unsure"

    @field_validator("monthly_bill_inr")
    @classmethod
    def _bill(cls, value: Decimal | None) -> Decimal | None:
        return _positive_amount(value, minimum=Decimal(100), maximum=Decimal(10_000_000))

    @field_validator("tariff_inr_per_unit")
    @classmethod
    def _tariff(cls, value: Decimal | None) -> Decimal | None:
        return _positive_amount(value, minimum=Decimal(1), maximum=Decimal(50))

    @field_validator("budget_inr")
    @classmethod
    def _budget(cls, value: Decimal | None) -> Decimal | None:
        return _positive_amount(value, minimum=Decimal(1000), maximum=MAX_BUDGET)

    def problems(self) -> list[FieldError]:
        if self.monthly_units_kwh is None and self.monthly_bill_inr is None:
            return [
                FieldError(
                    field="inputs.monthly_units_kwh",
                    message="Give your monthly units or your monthly bill.",
                    code="missing",
                )
            ]
        return []

    def to_needs(self) -> SolarNeeds:
        return SolarNeeds(
            supply_phase=self.supply_phase,
            monthly_units=self.monthly_units_kwh,
            monthly_bill=self.monthly_bill_inr,
            tariff=self.tariff_inr_per_unit,
            sanctioned_load_kw=self.sanctioned_load_kw,
            roof_area_sqft=self.roof_area_sqft,
            system_type=self.system_type,
            backup_hours=self.backup_hours,
            budget=self.budget_inr,
            brand=self.brand,
            roof_type=self.roof_type,
            shading=self.shading,
        )


class CctvInputs(InputModel):
    premises_type: Literal["home", "shop", "office", "warehouse"]
    area_sqft: float = Field(ge=100, le=1_000_000)
    entry_points: int = Field(ge=0, le=50)
    outdoor_coverage: bool = False
    night_vision: bool = True
    audio: bool = False
    remote_viewing: bool = True
    recording_days: int = Field(default=15, ge=1, le=90)
    cameras: int | None = Field(default=None, ge=1, le=64)
    budget_inr: Money | None = None

    @field_validator("budget_inr")
    @classmethod
    def _budget(cls, value: Decimal | None) -> Decimal | None:
        return _positive_amount(value, minimum=Decimal(1000), maximum=MAX_BUDGET)

    def problems(self) -> list[FieldError]:
        return []

    def to_needs(self) -> CctvNeeds:
        return CctvNeeds(
            premises=self.premises_type,
            area_sqft=self.area_sqft,
            entry_points=self.entry_points,
            outdoor=self.outdoor_coverage,
            night_vision=self.night_vision,
            audio=self.audio,
            remote_viewing=self.remote_viewing,
            recording_days=self.recording_days,
            budget=self.budget_inr,
            cameras=self.cameras,
        )


class PurifierInputs(InputModel):
    water_source: Literal["municipal", "borewell", "tanker", "mixed"]
    tds_ppm: int | None = Field(default=None, ge=0, le=5000)
    household_size: int = Field(ge=1, le=30)
    daily_litres: float | None = Field(default=None, ge=1, le=500)
    power_hours: float = Field(default=24, ge=0, le=24)
    budget_inr: Money | None = None

    @field_validator("budget_inr")
    @classmethod
    def _budget(cls, value: Decimal | None) -> Decimal | None:
        return _positive_amount(value, minimum=Decimal(1000), maximum=MAX_BUDGET)

    def problems(self) -> list[FieldError]:
        return []

    def to_needs(self) -> PurifierNeeds:
        return PurifierNeeds(
            water_source=self.water_source,
            household_size=self.household_size,
            tds_ppm=self.tds_ppm,
            daily_litres=self.daily_litres,
            power_hours=self.power_hours,
            budget=self.budget_inr,
        )


InputsModel = SolarInputs | CctvInputs | PurifierInputs
INPUT_MODELS: dict[str, type[InputsModel]] = {
    "solar": SolarInputs,
    "cctv": CctvInputs,
    "purifier": PurifierInputs,
}


def _field_path(loc: tuple[int | str, ...]) -> str:
    path = "inputs"
    for part in loc:
        path += f"[{part}]" if isinstance(part, int) else f".{part}"
    return path


def parse_inputs(category: str, raw: Mapping[str, Any]) -> tuple[Needs, dict[str, Any]]:
    """Validate the answers for `category`; returns the engine's needs and the clean answers
    (JSON-ready, for storing with the run). Invalid answers raise a 422 with one error per
    field, under `inputs.<field>`."""
    model_type = INPUT_MODELS.get(category)
    if model_type is None:
        raise BusinessRuleError(
            "There is no questionnaire for this category.", code="CATEGORY_NOT_SUPPORTED"
        )
    try:
        model = model_type.model_validate(dict(raw))
    except ValidationError as exc:
        errors = [
            FieldError(field=_field_path(tuple(e["loc"])), message=e["msg"], code=e["type"])
            for e in exc.errors()
        ]
        raise BusinessRuleError(
            "Some answers are missing or invalid.", code="VALIDATION_ERROR", errors=errors
        ) from exc
    problems = model.problems()
    if problems:
        raise BusinessRuleError(
            "Some answers are missing or invalid.", code="VALIDATION_ERROR", errors=problems
        )
    return model.to_needs(), model.model_dump(mode="json", exclude_none=True)


# ---------------------------------------------------------------- the form definition


@dataclass(frozen=True, slots=True)
class Question:
    key: str
    label: str
    type: Literal["number", "integer", "money", "select", "boolean", "text"]
    required: bool = False
    unit: str | None = None
    help: str | None = None
    options: tuple[tuple[str, str], ...] = ()
    default: Any = None
    minimum: float | None = None
    maximum: float | None = None
    #: The step of the guided form this question belongs to.
    section: str = ""


@dataclass(frozen=True, slots=True)
class Questionnaire:
    category: str
    title: str
    intro: str
    questions: tuple[Question, ...]
    #: Groups of fields where at least one must be answered.
    one_of: tuple[tuple[str, ...], ...] = field(default_factory=tuple)


BUDGET = Question(
    "budget_inr",
    "Budget",
    "money",
    unit="₹",
    help=(
        "Optional, including installation. Products up to 10% over it are shown with a "
        "warning; more than that are left out."
    ),
    minimum=1000,
    maximum=float(MAX_BUDGET),
)

QUESTIONNAIRES: dict[str, Questionnaire] = {
    "solar": Questionnaire(
        category="solar",
        title="Rooftop solar",
        intro=(
            "Tell us about your electricity use and roof. We size the system and pick "
            "kits that fit."
        ),
        questions=(
            Question(
                "monthly_units_kwh",
                "Monthly electricity use",
                "number",
                unit="units (kWh)",
                help="From your electricity bill. Or give the bill amount below.",
                minimum=10,
                maximum=100_000,
            ),
            Question(
                "monthly_bill_inr",
                "Or: average monthly bill",
                "money",
                unit="₹",
                minimum=100,
                maximum=10_000_000,
            ),
            Question(
                "tariff_inr_per_unit",
                "Tariff per unit",
                "money",
                unit="₹",
                help="Only used with the bill amount. Leave empty for ₹8.",
                minimum=1,
                maximum=50,
            ),
            Question(
                "supply_phase",
                "Electricity connection",
                "select",
                required=True,
                options=(("single", "Single phase"), ("three", "Three phase")),
                default="single",
            ),
            Question(
                "sanctioned_load_kw",
                "Sanctioned load",
                "number",
                unit="kW",
                help="Printed on the bill. Grid-connected systems cannot be bigger.",
                minimum=0.1,
                maximum=1000,
            ),
            Question(
                "roof_area_sqft",
                "Shadow-free roof area",
                "number",
                unit="sq ft",
                help="Roof space with sun most of the day. About 100 sq ft per kW.",
                minimum=50,
                maximum=1_000_000,
            ),
            Question(
                "roof_type",
                "Roof type",
                "select",
                options=(
                    ("unsure", "Not sure"),
                    ("rcc_flat", "Flat concrete (RCC)"),
                    ("sloped_tile", "Sloped tiles"),
                    ("metal_sheet", "Metal sheet"),
                    ("ground", "Ground-mounted (open land)"),
                ),
                default="unsure",
            ),
            Question(
                "shading",
                "Shade on the roof",
                "select",
                help="Trees, water tanks or taller buildings that shade the roof.",
                options=(
                    ("unsure", "Not sure"),
                    ("none", "No shade"),
                    ("partial", "Some shade during the day"),
                    ("heavy", "Heavy shade"),
                ),
                default="unsure",
            ),
            Question(
                "system_type",
                "Type of system",
                "select",
                options=(
                    ("unsure", "Not sure, suggest one"),
                    ("on_grid", "On-grid (lowest cost, no backup)"),
                    ("hybrid", "Hybrid (grid plus battery backup)"),
                    ("off_grid", "Off-grid (battery only)"),
                ),
                default="unsure",
            ),
            Question(
                "backup_hours",
                "Battery backup needed",
                "number",
                unit="hours",
                help="0 if you do not need power during cuts.",
                default=0,
                minimum=0,
                maximum=24,
            ),
            BUDGET,
            Question("brand", "Preferred brand", "text", help="Optional."),
        ),
        one_of=(("monthly_units_kwh", "monthly_bill_inr"),),
    ),
    "cctv": Questionnaire(
        category="cctv",
        title="CCTV cameras",
        intro="Tell us about the place to cover. We count the cameras and the storage needed.",
        questions=(
            Question(
                "premises_type",
                "Premises",
                "select",
                required=True,
                options=(
                    ("home", "Home"),
                    ("shop", "Shop"),
                    ("office", "Office"),
                    ("warehouse", "Warehouse"),
                ),
                default="home",
            ),
            Question(
                "area_sqft",
                "Floor area to cover",
                "number",
                required=True,
                unit="sq ft",
                minimum=100,
                maximum=1_000_000,
            ),
            Question(
                "entry_points",
                "Doors, gates and other entrances",
                "integer",
                required=True,
                help="Each entrance gets its own camera.",
                default=1,
                minimum=0,
                maximum=50,
            ),
            Question("outdoor_coverage", "Cover the outside too", "boolean", default=False),
            Question("night_vision", "Night vision", "boolean", default=True),
            Question("audio", "Record sound", "boolean", default=False),
            Question("remote_viewing", "Watch on your phone", "boolean", default=True),
            Question(
                "cameras",
                "Number of cameras",
                "integer",
                help="Optional. Leave empty and we work it out from the area and entrances.",
                minimum=1,
                maximum=64,
            ),
            Question(
                "recording_days",
                "Keep recordings for",
                "integer",
                unit="days",
                default=15,
                minimum=1,
                maximum=90,
            ),
            BUDGET,
        ),
    ),
    "purifier": Questionnaire(
        category="purifier",
        title="Water purifier",
        intro="Tell us about your water and household. We pick the purification it needs.",
        questions=(
            Question(
                "water_source",
                "Water source",
                "select",
                required=True,
                options=(
                    ("municipal", "Municipal (corporation) supply"),
                    ("borewell", "Borewell"),
                    ("tanker", "Tanker"),
                    ("mixed", "Mixed"),
                ),
                default="municipal",
            ),
            Question(
                "tds_ppm",
                "TDS of your water",
                "integer",
                unit="ppm",
                help="Leave empty if not known; we assume a typical value and tell you.",
                minimum=0,
                maximum=5000,
            ),
            Question(
                "household_size",
                "People in the household",
                "integer",
                required=True,
                default=4,
                minimum=1,
                maximum=30,
            ),
            Question(
                "daily_litres",
                "Drinking and cooking water a day",
                "number",
                unit="litres",
                help="Optional. We assume 3 litres per person.",
                minimum=1,
                maximum=500,
            ),
            Question(
                "power_hours",
                "Electricity per day",
                "number",
                unit="hours",
                default=24,
                minimum=0,
                maximum=24,
            ),
            BUDGET,
        ),
    ),
}


#: The guided form's steps, in order: (title, question keys). Every question is in one step.
SECTIONS: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "solar": (
        (
            "Your electricity",
            (
                "monthly_units_kwh",
                "monthly_bill_inr",
                "tariff_inr_per_unit",
                "supply_phase",
                "sanctioned_load_kw",
            ),
        ),
        ("Your roof", ("roof_area_sqft", "roof_type", "shading")),
        ("System and budget", ("system_type", "backup_hours", "budget_inr", "brand")),
    ),
    "cctv": (
        (
            "The place",
            ("premises_type", "area_sqft", "entry_points", "outdoor_coverage", "cameras"),
        ),
        ("Features", ("night_vision", "audio", "remote_viewing", "recording_days")),
        ("Budget", ("budget_inr",)),
    ),
    "purifier": (
        ("Your water", ("water_source", "tds_ppm", "power_hours")),
        ("Your household", ("household_size", "daily_litres")),
        ("Budget", ("budget_inr",)),
    ),
}


def _with_sections(form: Questionnaire) -> Questionnaire:
    section_of = {key: title for title, keys in SECTIONS[form.category] for key in keys}
    return replace(
        form,
        questions=tuple(replace(q, section=section_of[q.key]) for q in form.questions),
    )


QUESTIONNAIRES = {category: _with_sections(form) for category, form in QUESTIONNAIRES.items()}
