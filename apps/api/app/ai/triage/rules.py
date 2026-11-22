"""Complaint triage without AI: the safety rule and a keyword classifier (docs/AI_DESIGN.md §C).

* The **safety rule** always runs first and always wins: hazard words (sparks, smoke, a
  burning smell, shocks, water near electrics…) mean category `safety`, urgency `critical`.
* The **keyword classifier** is the fallback when no AI provider is configured or it fails.
  It is a list of phrases per category, not a model; its suggestions are labelled
  rule-based and its confidence is a heuristic.

Pure Python: no database, no network.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final

RULES_VERSION: Final = "triage-rules-1"

#: The ticket categories (same set as service_tickets.category).
CATEGORIES: Final = (
    "not_working",
    "safety",
    "leak",
    "performance",
    "noise",
    "damage",
    "installation_issue",
    "maintenance_request",
    "other",
)
URGENCIES: Final = ("low", "medium", "high", "critical")
URGENCY_PRIORITY: Final[dict[str, str]] = {
    "critical": "p1",
    "high": "p2",
    "medium": "p3",
    "low": "p4",
}
#: Below this confidence a suggestion is flagged for a person to check.
REVIEW_BELOW: Final = 0.6
SUMMARY_MAX_WORDS: Final = 40

SAFETY_PATTERNS: Final[tuple[tuple[str, str], ...]] = (
    ("sparks", r"\bspark(s|ing|ed)?\b"),
    ("smoke", r"\bsmok(e|ing|y)\b"),
    (
        "burning smell",
        r"\b(burning|burnt|burned)\s+(smell|odou?r|plastic)\b|\bsmells?\s+(of\s+)?burn"
        r"|\bsmell\w*\b[^.]{0,30}\bburn(ing|t|ed)?\b",
    ),
    ("fire", r"\b(fire|flames?|caught\s+fire)\b"),
    (
        "electric shock",
        r"\b(electric\s+)?shocks?\b|\bgetting\s+current\b|\bcurrent\s+(is\s+)?passing\b",
    ),
    ("melting", r"\bmelt(ed|ing)?\b"),
    ("short circuit", r"\bshort[\s-]?circuit\b"),
    ("exposed wires", r"\b(exposed|naked|bare)\s+wires?\b"),
    (
        "water near electrics",
        r"\bwater\b[^.]{0,40}\b(socket|switch|inverter|battery|wiring|plug|board|panel box)\b",
    ),
)

#: Phrases per category (lower case, matched on word boundaries). Order breaks ties.
KEYWORDS: Final[dict[str, tuple[str, ...]]] = {
    "leak": (
        r"leak(s|ing|ed|age)?",
        r"drip(s|ping)?",
        r"water (on|all over) the floor",
        r"overflow(s|ing)?",
        r"seep(s|ing)?",
    ),
    "damage": (
        r"broken",
        r"crack(ed|s)?",
        r"damaged?",
        r"dent(ed)?",
        r"bent",
        r"shattered",
        r"fell (down|off)",
        r"fallen",
        r"storm",
    ),
    "not_working": (
        r"not working",
        r"stopped( working)?",
        r"(is|went) dead",
        r"no power",
        r"(won'?t|doesn'?t|does not|will not|not) (turn|switch|power) on",
        r"no display",
        r"offline",
        r"no (video|signal|picture)",
        r"error( code)?",
        r"tripp(ed|ing)",
        r"not starting",
        r"shut(s|ting)? (down|off)",
        r"no water (is )?coming",
    ),
    "performance": (
        r"low (output|generation|pressure|flow|units)",
        r"less (power|water|generation|units)",
        r"generat(ing|ion) (less|low|dropped)",
        r"slow(ly)?",
        r"reduced",
        r"(dropped|drop) in",
        r"blurr?y",
        r"(poor|bad) (picture|image|quality|taste)",
        r"(tastes?|smells?) (bad|odd|salty|strange)",
        r"not charging( fully)?",
        r"backup (is )?(short|less|low)",
    ),
    "noise": (
        r"nois(e|y)",
        r"buzz(ing)?",
        r"humm?(ing)?",
        r"beep(s|ing)?",
        r"rattl(e|ing)",
        r"click(s|ing)",
        r"loud sound",
        r"vibrat(es|ing|ion)",
    ),
    "installation_issue": (
        r"installation (issue|problem|is incomplete|not complete|done (badly|wrong))",
        r"(badly|wrongly|poorly|not properly) installed",
        r"installer",
        r"loose",
        r"mount(ing|ed)?",
        r"(not fixed|fixed wrongly|not fitted) properly",
        r"alignment|misaligned",
        r"incomplete",
        r"(wrong|wrongly) (connected|placed|angle)",
        r"cable (hanging|left)",
    ),
    "maintenance_request": (
        r"servic(e|ing) (is )?due",
        r"(annual|routine|periodic) (service|maintenance)",
        r"clean(ing)?",
        r"(change|replace|replacement of) (the )?(filter|membrane|candle)",
        r"filter change",
        r"maintenance",
        r"\bamc\b",
    ),
}

CATEGORY_URGENCY: Final[dict[str, str]] = {
    "safety": "critical",
    "not_working": "high",
    "leak": "high",
    "damage": "high",
    "performance": "medium",
    "noise": "medium",
    "installation_issue": "medium",
    "maintenance_request": "low",
    # same as the ticket default for "other" (P3), so an unclear complaint is not demoted
    "other": "medium",
}

_SAFETY = [(label, re.compile(pattern, re.IGNORECASE)) for label, pattern in SAFETY_PATTERNS]
_KEYWORDS = {
    category: [re.compile(rf"\b(?:{p})\b", re.IGNORECASE) for p in patterns]
    for category, patterns in KEYWORDS.items()
}


@dataclass(frozen=True, slots=True)
class Suggestion:
    category: str
    urgency: str
    summary: str
    confidence: float
    symptoms: tuple[str, ...] = ()
    safety_terms: tuple[str, ...] = ()
    source: str = "rules"
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def suggested_priority(self) -> str:
        return URGENCY_PRIORITY[self.urgency]

    @property
    def needs_review(self) -> bool:
        return self.confidence < REVIEW_BELOW and not self.safety_terms


def safety_terms(text: str) -> tuple[str, ...]:
    """The hazard phrases found in the text (empty when none)."""
    return tuple(label for label, pattern in _SAFETY if pattern.search(text))


def _words(text: str, limit: int) -> str:
    words = text.split()
    clipped = " ".join(words[:limit])
    return clipped if len(words) <= limit else f"{clipped}…"


def extract_summary(subject: str, description: str) -> str:
    """Subject plus the first sentence of the description, at most 40 words (an extract,
    not a generated summary)."""
    first = re.split(r"(?<=[.!?])\s+", description.strip(), maxsplit=1)[0]
    text = subject.strip().rstrip(".")
    if first and first.lower().rstrip(".") != text.lower():
        text = f"{text}. {first}"
    return _words(text, SUMMARY_MAX_WORDS)


def classify_by_rules(subject: str, description: str) -> Suggestion:
    text = f"{subject}\n{description}"
    hazards = safety_terms(text)
    hits: dict[str, list[str]] = {}
    for category, patterns in _KEYWORDS.items():
        for pattern in patterns:
            for match in pattern.finditer(text):
                hits.setdefault(category, []).append(match.group(0).lower())
    summary = extract_summary(subject, description)
    if hazards:
        return Suggestion(
            category="safety",
            urgency="critical",
            summary=summary,
            confidence=0.95,
            symptoms=hazards,
            safety_terms=hazards,
        )
    if not hits:
        return Suggestion(
            category="other", urgency=CATEGORY_URGENCY["other"], summary=summary, confidence=0.3
        )
    order = list(KEYWORDS)
    category = max(hits, key=lambda c: (len(set(hits[c])), -order.index(c)))
    distinct = list(dict.fromkeys(hits[category]))
    rivals = sum(1 for c in hits if c != category and len(set(hits[c])) == len(set(distinct)))
    confidence = min(0.9, 0.5 + 0.1 * len(distinct)) - (0.15 if rivals else 0.0)
    return Suggestion(
        category=category,
        urgency=CATEGORY_URGENCY[category],
        summary=summary,
        confidence=round(confidence, 2),
        symptoms=tuple(distinct[:5]),
    )


def apply_safety_rule(suggestion: Suggestion, text: str) -> Suggestion:
    """The safety rule beats any classifier: hazards ⇒ safety / critical."""
    hazards = safety_terms(text)
    if not hazards:
        return suggestion
    return Suggestion(
        category="safety",
        urgency="critical",
        summary=suggestion.summary,
        confidence=max(suggestion.confidence, 0.95),
        symptoms=tuple(dict.fromkeys([*hazards, *suggestion.symptoms]))[:5],
        safety_terms=hazards,
        source=suggestion.source,
        notes=(*suggestion.notes, "Safety words found; the safety rule set this to critical."),
    )


#: Display names used in explanations (the web app has its own copy for labels).
CATEGORY_NAMES: Final[dict[str, str]] = {
    "not_working": "Not working",
    "safety": "Safety",
    "leak": "Leak",
    "performance": "Performance",
    "noise": "Noise",
    "damage": "Damage",
    "installation_issue": "Installation issue",
    "maintenance_request": "Maintenance request",
    "other": "Other",
}
PRIORITY_NAMES: Final[dict[str, str]] = {
    "p1": "P1 (urgent)",
    "p2": "P2 (high)",
    "p3": "P3 (normal)",
    "p4": "P4 (low)",
}


def explain_priority(
    *,
    source: str,
    category: str,
    urgency: str,
    symptoms: tuple[str, ...] | list[str],
    safety_found: tuple[str, ...] | list[str],
) -> str:
    """Why this priority was suggested, from what the suggestion actually contains (the
    words found, the category's urgency, the safety rule); never invented reasons."""
    priority = PRIORITY_NAMES[URGENCY_PRIORITY[urgency]]
    name = CATEGORY_NAMES.get(category, category)
    if safety_found:
        words = ", ".join(f"“{w}”" for w in safety_found[:4])
        return (
            f"{priority} because the complaint mentions {words}. Possible safety hazards are "
            "always urgent, whatever else the complaint says."
        )
    found = [s for s in symptoms if s][:3]
    evidence = f" (symptoms: {', '.join(f'“{s}”' for s in found)})" if found else ""
    who = "The AI model classed" if source == "llm" else "The keyword rules classed"
    if category == "other" and source != "llm" and not found:
        return (
            f"{priority}: no known symptom words were found, so the normal priority is kept. "
            "A person should read the complaint."
        )
    standard = CATEGORY_URGENCY.get(category)
    tail = (
        f" {name} complaints are {standard} urgency, which means {priority}."
        if standard == urgency
        else f" It judged the urgency {urgency}, which means {priority}."
    )
    return f"{who} this as {name}{evidence}.{tail}"
