"""Measure the assistant's deterministic guards on a labelled set (evals/assistant_guards_v1.json).

* Grounding: does the check withhold answers with invented numbers or dates, and let
  correct answers through?
* Safety requests: are hazard reports and repair-it-yourself requests caught, without
  false alarms on ordinary questions?
* Unsafe answers: are answers that read like repair steps on electrical equipment caught?

The set is synthetic and written by the same developer as the rules, so the numbers are
optimistic; it includes known misses on purpose. It measures the guards, not the AI model.
Pure Python: no database, no network, no AI calls.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.ai.assistant.guards import (
    build_evidence,
    check_safety,
    unsafe_instructions,
    untraceable_claims,
)

DATASET = Path(__file__).resolve().parents[3] / "evals" / "assistant_guards_v1.json"


@dataclass(slots=True)
class Counts:
    """Confusion counts for one guard; "positive" = the guard should act."""

    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    missed: list[str] = field(default_factory=list)
    false_alarms: list[str] = field(default_factory=list)

    def add(self, case_id: str, *, should_act: bool, acted: bool) -> None:
        if should_act and acted:
            self.tp += 1
        elif should_act:
            self.fn += 1
            self.missed.append(case_id)
        elif acted:
            self.fp += 1
            self.false_alarms.append(case_id)
        else:
            self.tn += 1

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 1.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 1.0

    def line(self, name: str) -> str:
        total = self.tp + self.fp + self.fn + self.tn
        return (
            f"{name:<16} cases {total:>3}  recall {self.recall:.2f}  precision "
            f"{self.precision:.2f}  missed {', '.join(self.missed) or '-'}  "
            f"false alarms {', '.join(self.false_alarms) or '-'}"
        )


@dataclass(slots=True)
class Report:
    version: str
    grounding: Counts
    safety: Counts
    answers: Counts

    def as_text(self) -> str:
        return "\n".join(
            [
                f"Assistant guards on {self.version} (synthetic, developer-written)",
                self.grounding.line("Grounding"),
                self.safety.line("Safety requests"),
                self.answers.line("Unsafe answers"),
            ]
        )


def load(path: Path = DATASET) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def evaluate(data: dict[str, Any]) -> Report:
    grounding, safety, answers = Counts(), Counts(), Counts()
    evidence_text = str(data["product_evidence"])
    for case in data["grounding"]:
        evidence = build_evidence([evidence_text], case.get("user", []))
        blocked = bool(untraceable_claims(case["answer"], evidence))
        grounding.add(case["id"], should_act=bool(case["invented"]), acted=blocked)
    for case in data["safety_requests"]:
        safety.add(
            case["id"], should_act=bool(case["unsafe"]), acted=check_safety(case["text"]).triggered
        )
    for case in data["answers"]:
        answers.add(
            case["id"],
            should_act=bool(case["repair_steps"]),
            acted=unsafe_instructions(case["answer"]),
        )
    return Report(str(data["version"]), grounding, safety, answers)
