"""Product specifications described per category.

A category declares which attributes its products have (e.g. solar panels: capacity in kW,
phase, type). Product specifications are validated against that schema on every write, and
only attributes marked `filterable` may be used in catalogue filters.
"""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from app.core.errors import BusinessRuleError, FieldError
from app.core.schemas import InputModel, OutputModel

SpecKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
SpecType = Literal["number", "text", "boolean", "select"]
MAX_TEXT_LENGTH = 200
MAX_FIELDS = 30


class SpecField(InputModel):
    key: SpecKey
    label: Annotated[str, StringConstraints(min_length=1, max_length=60)]
    type: SpecType
    unit: Annotated[str, StringConstraints(max_length=12)] | None = None
    options: list[Annotated[str, StringConstraints(min_length=1, max_length=60)]] | None = Field(
        default=None, max_length=30
    )
    required: bool = False
    filterable: bool = False

    @model_validator(mode="after")
    def _options_match_type(self) -> Self:
        if self.type == "select":
            if not self.options:
                raise ValueError("A 'select' attribute needs at least one option.")
            if len(set(self.options)) != len(self.options):
                raise ValueError("Options must be unique.")
        elif self.options:
            raise ValueError("Only 'select' attributes can have options.")
        if self.unit and self.type != "number":
            raise ValueError("Only numeric attributes can have a unit.")
        return self


class SpecFieldRead(OutputModel):
    key: str
    label: str
    type: SpecType
    unit: str | None = None
    options: list[str] | None = None
    required: bool = False
    filterable: bool = False


def check_unique_keys(fields: list[SpecField]) -> list[SpecField]:
    keys = [f.key for f in fields]
    if len(set(keys)) != len(keys):
        raise ValueError("Attribute keys must be unique within a category.")
    return fields


def parse_schema(raw: list[dict[str, Any]]) -> list[SpecField]:
    """Load a stored schema (already validated on write)."""
    return [SpecField.model_validate(item) for item in raw]


def _coerce(field: SpecField, value: Any) -> Any:
    """Return the value to store, or raise ValueError with a user-facing message."""
    if field.type == "number":
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError("must be a number")
        if not math.isfinite(value) or abs(value) > 1_000_000_000:
            raise ValueError("must be a finite number")
        return value
    if field.type == "boolean":
        if not isinstance(value, bool):
            raise ValueError("must be true or false")
        return value
    if not isinstance(value, str):
        raise ValueError("must be text")
    text = value.strip()
    if not text:
        raise ValueError("cannot be empty")
    if len(text) > MAX_TEXT_LENGTH:
        raise ValueError(f"must be at most {MAX_TEXT_LENGTH} characters")
    if field.type == "select" and text not in (field.options or []):
        raise ValueError(f"must be one of: {', '.join(field.options or [])}")
    return text


def validate_specifications(schema: list[SpecField], values: dict[str, Any]) -> dict[str, Any]:
    """Validate product specifications against the category schema.

    Unknown attributes, missing required attributes and wrongly typed values are all
    reported together as field errors on `specifications.<key>`.
    """
    by_key = {f.key: f for f in schema}
    errors: list[FieldError] = []
    clean: dict[str, Any] = {}
    for key, value in values.items():
        field = by_key.get(key)
        if field is None:
            errors.append(
                FieldError(
                    field=f"specifications.{key}", message="is not defined for this category"
                )
            )
            continue
        if value is None:
            continue
        try:
            clean[key] = _coerce(field, value)
        except ValueError as exc:
            errors.append(FieldError(field=f"specifications.{key}", message=f"{field.label} {exc}"))
    for field in schema:
        if (
            field.required
            and field.key not in clean
            and not any(e.field == f"specifications.{field.key}" for e in errors)
        ):
            errors.append(
                FieldError(
                    field=f"specifications.{field.key}", message=f"{field.label} is required"
                )
            )
    if errors:
        raise BusinessRuleError(
            "Some specifications are invalid.", code="INVALID_SPECIFICATIONS", errors=errors
        )
    return clean


# ------------------------------------------------------------------ catalogue filters


class SpecFilter(InputModel):
    key: str
    equals: str | None = None
    minimum: float | None = None
    maximum: float | None = None


def parse_spec_filters(params: dict[str, str], schema: list[SpecField]) -> list[SpecFilter]:
    """Turn `spec.<key>=value`, `spec.<key>.min=…`, `spec.<key>.max=…` query parameters into
    filters, accepting only attributes the category marks as filterable."""
    by_key = {f.key: f for f in schema if f.filterable}
    filters: dict[str, SpecFilter] = {}
    errors: list[FieldError] = []
    for name, raw in params.items():
        if not name.startswith("spec."):
            continue
        parts = name.split(".")
        key = parts[1] if len(parts) > 1 else ""
        bound = parts[2] if len(parts) == 3 else None
        field = by_key.get(key)
        if field is None or len(parts) > 3 or (bound not in (None, "min", "max")):
            errors.append(FieldError(field=name, message="is not a filterable attribute"))
            continue
        current = filters.setdefault(key, SpecFilter(key=key))
        if bound is None:
            if field.type == "number":
                errors.append(FieldError(field=name, message="use .min / .max for numbers"))
            else:
                current.equals = raw.strip()[:MAX_TEXT_LENGTH]
            continue
        if field.type != "number":
            errors.append(FieldError(field=name, message="ranges only apply to numbers"))
            continue
        try:
            number = float(raw)
        except ValueError:
            errors.append(FieldError(field=name, message="must be a number"))
            continue
        if not math.isfinite(number):
            errors.append(FieldError(field=name, message="must be a number"))
            continue
        if bound == "min":
            current.minimum = number
        else:
            current.maximum = number
    if errors:
        raise BusinessRuleError(
            "Invalid specification filter.", code="INVALID_FILTER", errors=errors
        )
    return list(filters.values())


def typed_equals(field_type: SpecType, value: str) -> Any:
    if field_type == "boolean":
        if value.lower() not in {"true", "false"}:
            raise BusinessRuleError("Boolean filters must be true or false.", code="INVALID_FILTER")
        return value.lower() == "true"
    return value
