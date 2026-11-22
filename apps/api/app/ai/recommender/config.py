"""Scoring configuration: the default ruleset, with optional per-organisation overrides.

An organisation may change the factor weights per category and whether out-of-stock
products are excluded. Overrides are validated (same factors, each weight 0-1, summing to
1); anything invalid is refused when saved and ignored (with the default used) when read,
so a bad setting can never break recommendations. Every run stores the weights it used.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from app.ai.recommender import rules

WEIGHT_TOLERANCE = 0.001
SETTINGS_KEY = "recommender"


@dataclass(frozen=True, slots=True)
class Config:
    weights: Mapping[str, Mapping[str, float]] = field(default_factory=lambda: rules.WEIGHTS)
    exclude_out_of_stock: bool = rules.EXCLUDE_OUT_OF_STOCK
    #: "default" or "organisation" (some value came from the organisation's settings).
    source: str = "default"

    def weights_for(self, category: str) -> Mapping[str, float]:
        return self.weights.get(category, rules.WEIGHTS[category])


DEFAULT = Config()


def weight_problems(category: str, weights: Mapping[str, Any]) -> list[str]:
    """Why these weights cannot be used for `category` (empty when they can)."""
    expected = set(rules.WEIGHTS[category])
    problems: list[str] = []
    if set(weights) != expected:
        missing = sorted(expected - set(weights))
        extra = sorted(set(weights) - expected)
        if missing:
            problems.append(f"missing factors: {', '.join(missing)}")
        if extra:
            problems.append(f"unknown factors: {', '.join(extra)}")
        return problems
    values: list[float] = []
    for key in sorted(weights):
        value = weights[key]
        if isinstance(value, bool) or not isinstance(value, int | float):
            problems.append(f"{key} must be a number")
            continue
        if not 0 <= value <= 1:
            problems.append(f"{key} must be between 0 and 1")
        values.append(float(value))
    if not problems and abs(sum(values) - 1.0) > WEIGHT_TOLERANCE:
        problems.append(f"weights must add up to 1 (they add up to {sum(values):.3f})")
    return problems


def from_settings(settings: Mapping[str, Any] | None) -> Config:
    """The configuration for an organisation's settings JSON; invalid parts are ignored."""
    raw = (settings or {}).get(SETTINGS_KEY)
    if not isinstance(raw, Mapping):
        return DEFAULT
    weights: dict[str, Mapping[str, float]] = dict(rules.WEIGHTS)
    custom = False
    raw_weights = raw.get("weights")
    if isinstance(raw_weights, Mapping):
        for category in rules.SUPPORTED_CATEGORIES:
            candidate = raw_weights.get(category)
            if isinstance(candidate, Mapping) and not weight_problems(category, candidate):
                weights[category] = {k: float(candidate[k]) for k in rules.WEIGHTS[category]}
                custom = True
    exclude = raw.get("exclude_out_of_stock")
    if isinstance(exclude, bool) and exclude != rules.EXCLUDE_OUT_OF_STOCK:
        custom = True
    else:
        exclude = rules.EXCLUDE_OUT_OF_STOCK
    if not custom:
        return DEFAULT
    return Config(weights=weights, exclude_out_of_stock=exclude, source="organisation")


def settings_problems(
    weights: Mapping[str, Mapping[str, Any]],
) -> dict[str, list[str]]:
    """Per-category problems in submitted weights (empty when they can be saved)."""
    problems: dict[str, list[str]] = {}
    for category, values in weights.items():
        if category not in rules.SUPPORTED_CATEGORIES:
            problems[category] = ["unknown category"]
            continue
        found = weight_problems(category, values)
        if found:
            problems[category] = found
    return problems


def to_settings(
    weights: Mapping[str, Mapping[str, float]], exclude_out_of_stock: bool
) -> dict[str, Any] | None:
    """The settings entry to store: only what differs from the defaults (None = all default).
    Call `settings_problems` first."""
    stored: dict[str, Any] = {}
    custom: dict[str, dict[str, float]] = {}
    for category, values in weights.items():
        defaults = rules.WEIGHTS[category]
        if any(abs(float(values[k]) - defaults[k]) > 1e-9 for k in defaults):
            custom[category] = {k: round(float(values[k]), 4) for k in defaults}
    if custom:
        stored["weights"] = custom
    if exclude_out_of_stock != rules.EXCLUDE_OUT_OF_STOCK:
        stored["exclude_out_of_stock"] = exclude_out_of_stock
    return stored or None
