"""Category specification schemas and product specification validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.catalog.specs import (
    SpecField,
    check_unique_keys,
    parse_spec_filters,
    typed_equals,
    validate_specifications,
)
from app.core.errors import BusinessRuleError

SCHEMA = [
    SpecField(
        key="capacity_kw",
        label="Capacity",
        type="number",
        unit="kW",
        required=True,
        filterable=True,
    ),
    SpecField(
        key="phase", label="Phase", type="select", options=["Single", "Three"], filterable=True
    ),
    SpecField(key="hybrid", label="Hybrid", type="boolean", filterable=True),
    SpecField(key="notes", label="Notes", type="text"),
]


def test_valid_specifications_are_normalised() -> None:
    clean = validate_specifications(
        SCHEMA, {"capacity_kw": 3, "phase": " Single ", "hybrid": False, "notes": None}
    )
    assert clean == {"capacity_kw": 3, "phase": "Single", "hybrid": False}


@pytest.mark.parametrize(
    ("values", "field"),
    [
        ({}, "specifications.capacity_kw"),
        ({"capacity_kw": True}, "specifications.capacity_kw"),
        ({"capacity_kw": float("inf")}, "specifications.capacity_kw"),
        ({"capacity_kw": 3, "phase": "Two"}, "specifications.phase"),
        ({"capacity_kw": 3, "hybrid": "yes"}, "specifications.hybrid"),
        ({"capacity_kw": 3, "notes": "x" * 201}, "specifications.notes"),
        ({"capacity_kw": 3, "notes": "   "}, "specifications.notes"),
        ({"capacity_kw": 3, "colour": "red"}, "specifications.colour"),
    ],
)
def test_invalid_specifications_report_the_field(values: dict[str, object], field: str) -> None:
    with pytest.raises(BusinessRuleError) as caught:
        validate_specifications(SCHEMA, values)
    assert caught.value.code == "INVALID_SPECIFICATIONS"
    assert field in [e.field for e in caught.value.errors]


def test_schema_rules() -> None:
    with pytest.raises(ValidationError):
        SpecField(key="phase", label="Phase", type="select")
    with pytest.raises(ValidationError):
        SpecField(key="notes", label="Notes", type="text", options=["a"])
    with pytest.raises(ValidationError):
        SpecField(key="notes", label="Notes", type="text", unit="kg")
    with pytest.raises(ValidationError):
        SpecField(key="1bad", label="Bad", type="text")
    with pytest.raises(ValueError, match="unique"):
        check_unique_keys([SCHEMA[0], SCHEMA[0]])


def test_filters_parse_ranges_and_equality() -> None:
    filters = parse_spec_filters(
        {"spec.capacity_kw.min": "3", "spec.capacity_kw.max": "5", "spec.phase": "Three"}, SCHEMA
    )
    by_key = {f.key: f for f in filters}
    assert (by_key["capacity_kw"].minimum, by_key["capacity_kw"].maximum) == (3.0, 5.0)
    assert by_key["phase"].equals == "Three"


@pytest.mark.parametrize(
    "params",
    [
        {"spec.notes": "x"},  # not filterable
        {"spec.capacity_kw": "3"},  # numbers need a range
        {"spec.phase.min": "1"},  # ranges only for numbers
        {"spec.capacity_kw.min": "nan"},
        {"spec.capacity_kw.avg": "3"},
        {"spec.capacity_kw.min.x": "3"},
    ],
)
def test_invalid_filters(params: dict[str, str]) -> None:
    with pytest.raises(BusinessRuleError):
        parse_spec_filters(params, SCHEMA)


def test_boolean_filter_values() -> None:
    assert typed_equals("boolean", "TRUE") is True
    assert typed_equals("select", "Three") == "Three"
    with pytest.raises(BusinessRuleError):
        typed_equals("boolean", "maybe")
