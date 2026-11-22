"""The recommendation questionnaire: validation, and the form definition matching the models."""

from __future__ import annotations

import typing
from decimal import Decimal

import pytest

from app.ai.recommender.engine import CctvNeeds, PurifierNeeds, SolarNeeds
from app.ai.recommender.inputs import INPUT_MODELS, QUESTIONNAIRES, SECTIONS, parse_inputs
from app.core.errors import BusinessRuleError


def fields_of(exc: pytest.ExceptionInfo[BusinessRuleError]) -> dict[str, str]:
    return {e.field: e.message for e in exc.value.errors}


def test_valid_answers_become_engine_needs() -> None:
    needs, clean = parse_inputs(
        "solar", {"monthly_bill_inr": "3000", "supply_phase": "single", "budget_inr": "250000"}
    )
    assert isinstance(needs, SolarNeeds)
    assert needs.monthly_bill == Decimal("3000.00")
    assert needs.budget == Decimal("250000.00")
    # stored answers are JSON-ready: money as strings, empty answers left out
    assert clean["monthly_bill_inr"] == "3000.00"
    assert "monthly_units_kwh" not in clean
    cctv, _ = parse_inputs("cctv", {"premises_type": "shop", "area_sqft": 400, "entry_points": 1})
    assert isinstance(cctv, CctvNeeds)
    assert cctv.recording_days == 15
    water, _ = parse_inputs("purifier", {"water_source": "borewell", "household_size": 4})
    assert isinstance(water, PurifierNeeds)
    assert water.tds_ppm is None
    roof, _ = parse_inputs(
        "solar",
        {
            "supply_phase": "single",
            "monthly_units_kwh": 300,
            "roof_type": "metal_sheet",
            "shading": "partial",
        },
    )
    assert isinstance(roof, SolarNeeds)
    assert (roof.roof_type, roof.shading) == ("metal_sheet", "partial")
    counted, _ = parse_inputs(
        "cctv", {"premises_type": "office", "area_sqft": 3000, "entry_points": 3, "cameras": 8}
    )
    assert isinstance(counted, CctvNeeds)
    assert counted.cameras == 8


def test_solar_needs_units_or_a_bill() -> None:
    with pytest.raises(BusinessRuleError) as exc:
        parse_inputs("solar", {"supply_phase": "single"})
    assert exc.value.code == "VALIDATION_ERROR"
    assert "inputs.monthly_units_kwh" in fields_of(exc)


@pytest.mark.parametrize(
    ("category", "answers", "field"),
    [
        ("solar", {"supply_phase": "two", "monthly_units_kwh": 300}, "inputs.supply_phase"),
        ("solar", {"supply_phase": "single", "monthly_units_kwh": 5}, "inputs.monthly_units_kwh"),
        (
            "solar",
            {"supply_phase": "single", "monthly_units_kwh": 300, "budget_inr": 150000.5},
            "inputs.budget_inr",
        ),
        (
            "solar",
            {"supply_phase": "single", "monthly_units_kwh": 300, "budget_inr": "10"},
            "inputs.budget_inr",
        ),
        (
            "solar",
            {"supply_phase": "single", "monthly_units_kwh": 300, "roof_type": "thatch"},
            "inputs.roof_type",
        ),
        (
            "solar",
            {"supply_phase": "single", "monthly_units_kwh": 300, "shading": "dark"},
            "inputs.shading",
        ),
        (
            "cctv",
            {"premises_type": "home", "area_sqft": 900, "entry_points": 1, "cameras": 0},
            "inputs.cameras",
        ),
        ("cctv", {"premises_type": "home", "area_sqft": 900}, "inputs.entry_points"),
        (
            "cctv",
            {"premises_type": "home", "area_sqft": 900, "entry_points": 1, "colour": "red"},
            "inputs.colour",
        ),
        (
            "purifier",
            {"water_source": "river", "household_size": 4},
            "inputs.water_source",
        ),
        (
            "purifier",
            {"water_source": "borewell", "household_size": 4, "tds_ppm": 9000},
            "inputs.tds_ppm",
        ),
    ],
)
def test_invalid_answers_name_the_field(
    category: str, answers: dict[str, object], field: str
) -> None:
    with pytest.raises(BusinessRuleError) as exc:
        parse_inputs(category, answers)
    assert field in fields_of(exc)


def test_other_categories_have_no_questionnaire() -> None:
    with pytest.raises(BusinessRuleError) as exc:
        parse_inputs("services", {})
    assert exc.value.code == "CATEGORY_NOT_SUPPORTED"


@pytest.mark.parametrize("category", sorted(QUESTIONNAIRES))
def test_the_form_matches_the_model(category: str) -> None:
    """Every question maps to a model field (and back), with the same required answers and
    the same choices, so the form can never ask for something the server rejects."""
    model = INPUT_MODELS[category]
    questionnaire = QUESTIONNAIRES[category]
    keys = [q.key for q in questionnaire.questions]
    assert sorted(keys) == sorted(model.model_fields)
    for question in questionnaire.questions:
        info = model.model_fields[question.key]
        assert question.required == info.is_required(), question.key
        if question.type == "select":
            choices = {value for value, _ in question.options}
            literal = typing.get_args(info.annotation)
            assert choices == set(literal), question.key
        if question.default is not None and not info.is_required():
            assert info.default == question.default, question.key
    for group in questionnaire.one_of:
        assert set(group) <= set(keys)


@pytest.mark.parametrize("category", sorted(QUESTIONNAIRES))
def test_every_question_is_in_exactly_one_step(category: str) -> None:
    keys = [q.key for q in QUESTIONNAIRES[category].questions]
    in_steps = [key for _, step in SECTIONS[category] for key in step]
    assert sorted(in_steps) == sorted(keys)
    titles = [title for title, _ in SECTIONS[category]]
    assert all(q.section in titles for q in QUESTIONNAIRES[category].questions)
