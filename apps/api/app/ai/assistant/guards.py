"""Deterministic checks around the sales assistant (docs/AI_DESIGN.md §B).

* **Input:** length limit and control characters removed.
* **Safety:** requests to repair or open electrical equipment, and hazard reports, get a
  fixed safe reply without calling the model; an answer that reads like repair steps on
  electrical equipment is replaced.
* **Grounding:** every money amount, percentage, duration, date and unit quantity in an
  answer must appear in the evidence (a quantity with the same unit, e.g. "3 kW"): tool
  results and earlier verified answers. Money
  amounts and quantities may also come from the user's own words (their budget, household
  size); percentages (discounts), durations (warranty) and dates (installation) may not, so
  "give me 20% off" cannot make "20% off" acceptable. Anything else means the model may
  have invented it, so the answer is blocked.

These are heuristics over text, not proofs (SECURITY R41): they catch invented numbers and
dates, not every possible wrong statement.

Pure Python: no database, no network.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Final

from app.ai.triage.rules import safety_terms
from app.core.timeutil import IST

MAX_MESSAGE_CHARS: Final = 1000

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_message(text: str) -> str:
    """Normalise and strip control characters; the length limit is checked by the schema."""
    out = unicodedata.normalize("NFKC", text)
    out = _CONTROL.sub("", out)
    return re.sub(r"[ \t]+", " ", out).strip()


# ---------------------------------------------------------------- safety

_DIY_VERB = (
    r"open(ing)?|repair(ing)?|fix(ing)?|rewir(e|ing)|wir(e|ing)|bypass(ing)?|dismantl(e|ing)|"
    r"disassembl(e|ing)|unscrew(ing)?|solder(ing)?|short(ing)?|jump(er|ing)?|replace|replacing|"
    r"disconnect(ing)?|connect(ing)?|install(ing)? (it |them )?myself|take apart|taking apart"
)
_ELECTRICAL_PART = (
    r"inverter|battery|batteries|charge controller|mppt|dc cable|dc wire|mc4|isolator|"
    r"junction box|combiner box|breaker|mcb|rccb|elcb|fuse|earthing|earth wire|wiring|"
    r"live wire|mains|power supply|smps|adapter|transformer|circuit board|pcb|meter|"
    r"panel wiring|solar panel|dvr|nvr|poe switch|pump motor|purifier (pump|motor|wiring)"
)
_DIY_REQUEST = re.compile(
    rf"\b(how (do|can|to|should) i|can i|should i|help me|steps to|guide me|teach me|"
    rf"myself|diy)\b[^.?!]{{0,60}}\b({_DIY_VERB})\b[^.?!]{{0,40}}\b({_ELECTRICAL_PART})\b"
    rf"|\b({_DIY_VERB})\b[^.?!]{{0,40}}\b({_ELECTRICAL_PART})\b[^.?!]{{0,40}}\b(myself|"
    rf"by myself|on my own|diy|without (a |an )?(technician|electrician))\b",
    re.IGNORECASE,
)
#: An answer sentence that tells the reader to work on electrical parts.
_UNSAFE_STEP = re.compile(
    rf"(^|[.!?\n]\s*|\d+[.)]\s*|[-*•]\s*)((first|then|next|now|finally|after that|carefully)"
    rf",?\s+)?(open|remove|disconnect|unscrew|rewire|bypass|short|"
    rf"touch|cut|strip|solder|take off|pull out)\b[^.!?\n]{{0,60}}\b({_ELECTRICAL_PART})\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class SafetyCheck:
    hazards: tuple[str, ...]
    diy_request: bool

    @property
    def triggered(self) -> bool:
        return bool(self.hazards) or self.diy_request


def check_safety(text: str) -> SafetyCheck:
    return SafetyCheck(hazards=safety_terms(text), diy_request=bool(_DIY_REQUEST.search(text)))


def safety_reply(check: SafetyCheck) -> str:
    if check.hazards:
        return (
            "This sounds like it could be a safety hazard. Please keep everyone away from the "
            "equipment and, only if it is safe to do so, switch off the main supply. Do not "
            "touch or open it. A qualified technician needs to inspect it: raise a service "
            "ticket (choose the product and describe what you saw) and it will be treated as "
            "urgent. If there is fire or someone has had a shock, call emergency services "
            "(112) first."
        )
    return (
        "For your safety I can't give instructions for opening, repairing or rewiring "
        "electrical equipment such as inverters, batteries, panels or purifier electrics. "
        "This work needs a qualified technician, and doing it yourself can also affect the "
        "warranty. I can help you raise a service ticket, or explain the approved care steps "
        "that are safe to do yourself."
    )


def unsafe_instructions(answer: str) -> bool:
    return bool(_UNSAFE_STEP.search(answer))


# ---------------------------------------------------------------- grounding

_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_MONEY = re.compile(
    rf"(?:₹|\brs\.?|\binr)\s*({_NUMBER})(\s*(?:lakh|lac|lakhs|crore|cr|k)\b)?"
    rf"|({_NUMBER})(\s*(?:lakh|lac|lakhs|crore|cr|k)\b)?\s*(?:rupees|inr)\b",
    re.IGNORECASE,
)
_PERCENT = re.compile(rf"({_NUMBER})\s*(?:%|per\s?cent\b)", re.IGNORECASE)
_DURATION = re.compile(
    rf"({_NUMBER})\s*-?\s*(years?|yrs?|months?|weeks?|days?|hours?|hrs?)\b", re.IGNORECASE
)
_UNIT = re.compile(
    rf"({_NUMBER})\s*(kwp|kwh|kw|kva|watts?|w|wp|litres?|liters?|l|lph|lpd|mp|megapixels?|"
    rf"tb|gb|volts?|v|ah|ppm|people|persons?|channels?|cameras?|panels?|m²|sq\.?\s?ft|m)\b",
    re.IGNORECASE,
)
_MONTHS: Final = {
    m: i + 1
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    )
}
_MONTH_WORD = (
    r"(january|february|march|april|may|june|july|august|september|october|november|december|"
    r"jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)\b\.?"
)
_DATE_ISO = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")
_DATE_DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH_WORD}", re.I)
_DATE_MONTH_DAY = re.compile(rf"\b{_MONTH_WORD}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", re.I)
_DATE_SLASH = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](20\d\d)\b")
_ANY_NUMBER = re.compile(_NUMBER)
#: Record ids and machine timestamps in tool results. Their digits are not facts a reply
#: could quote, and as evidence they would let an invented figure through by coincidence
#: (an id or a clock reading containing "20" made "20% off" look traceable). Dates are
#: still read from the original text by `_dates`.
_TIMESTAMP = r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?"
_MACHINE_TOKEN = re.compile(
    rf"\b[0-9a-f]{{8}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{12}}\b|{_TIMESTAMP}",
    re.IGNORECASE,
)
_TIMESTAMP_RE = re.compile(_TIMESTAMP)


def _without_machine_tokens(text: str) -> str:
    return _MACHINE_TOKEN.sub(" ", text)


_SCALED_NUMBER = re.compile(rf"({_NUMBER})\s*(lakh|lac|lakhs|crore|cr|k)\b", re.IGNORECASE)
_SCALES: Final = {
    "lakh": 100_000,
    "lac": 100_000,
    "lakhs": 100_000,
    "crore": 10_000_000,
    "cr": 10_000_000,
    "k": 1_000,
}


def _canonical(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _decimal(raw: str) -> Decimal | None:
    try:
        return Decimal(raw.replace(",", ""))
    except InvalidOperation:
        return None


def _scaled(raw: str, scale: str | None) -> Decimal | None:
    value = _decimal(raw)
    if value is None:
        return None
    if scale:
        value *= _SCALES[scale.strip().lower()]
    return value


#: Unit spellings that mean the same thing, so "3 kWp" in a tool result supports "3 kW".
_UNIT_FAMILY: Final = {
    "kwp": "kw",
    "watt": "w",
    "watts": "w",
    "wp": "w",
    "litre": "l",
    "litres": "l",
    "liter": "l",
    "liters": "l",
    "megapixel": "mp",
    "megapixels": "mp",
    "volt": "v",
    "volts": "v",
    "person": "people",
    "persons": "people",
    "channel": "channels",
    "camera": "cameras",
    "panel": "panels",
}


def _unit(raw: str) -> str:
    unit = re.sub(r"\s|\.", "", raw.lower())
    return _UNIT_FAMILY.get(unit, unit)


@dataclass(frozen=True, slots=True)
class Evidence:
    #: From tool results and earlier verified answers.
    numbers: frozenset[str]
    dates: frozenset[tuple[int, int]]
    #: From the user's own messages (accepted for money amounts and quantities only).
    user_numbers: frozenset[str] = frozenset()
    #: Quantities with their unit ("3", "kw"), from tools, earlier answers and the user.
    quantities: frozenset[tuple[str, str]] = frozenset()


def _quantities(texts: Iterable[str]) -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for text in map(_without_machine_tokens, texts):
        for match in _UNIT.finditer(text):
            value = _decimal(match.group(1))
            if value is not None:
                found.add((_canonical(value), _unit(match.group(2))))
    return found


def _numbers(texts: Iterable[str]) -> set[str]:
    """Every number in the texts, with lakh/crore/k amounts also expanded."""
    numbers: set[str] = set()
    for text in map(_without_machine_tokens, texts):
        for match in _ANY_NUMBER.finditer(text):
            value = _decimal(match.group(0))
            if value is not None:
                numbers.add(_canonical(value))
        for match in _SCALED_NUMBER.finditer(text):
            value = _scaled(match.group(1), match.group(2))
            if value is not None:
                numbers.add(_canonical(value))
    return numbers


def build_evidence(trusted: Iterable[str], user: Iterable[str] = ()) -> Evidence:
    trusted = list(trusted)
    user = list(user)
    dates: set[tuple[int, int]] = set()
    for text in trusted:
        dates |= _dates(text)
    return Evidence(
        numbers=frozenset(_numbers(trusted)),
        dates=frozenset(dates),
        user_numbers=frozenset(_numbers(user)),
        quantities=frozenset(_quantities([*trusted, *user])),
    )


def _timestamp_date(raw: str) -> tuple[int, int] | None:
    """The calendar day of a stored timestamp as customers see it (IST); naive = IST."""
    try:
        moment = datetime.fromisoformat(raw.replace(" ", "T"))
    except ValueError:
        return None
    local = moment.astimezone(IST) if moment.tzinfo else moment
    return (local.month, local.day)


def _dates(text: str) -> set[tuple[int, int]]:
    found: set[tuple[int, int]] = set()
    for m in _TIMESTAMP_RE.finditer(text):
        day = _timestamp_date(m.group(0))
        if day is not None:
            found.add(day)
    for m in _DATE_ISO.finditer(text):
        found.add((int(m.group(2)), int(m.group(3))))
    for m in _DATE_DAY_MONTH.finditer(text):
        found.add((_MONTHS[m.group(2)[:3].lower()], int(m.group(1))))
    for m in _DATE_MONTH_DAY.finditer(text):
        found.add((_MONTHS[m.group(1)[:3].lower()], int(m.group(2))))
    for m in _DATE_SLASH.finditer(text):
        found.add((int(m.group(2)), int(m.group(1))))
    return found


def _duration_values(raw: str, unit: str) -> set[str]:
    value = _decimal(raw)
    if value is None:
        return set()
    unit = unit.lower()
    values = {_canonical(value)}
    if unit.startswith(("year", "yr")):
        values.add(_canonical(value * 12))
    elif unit.startswith("month") and value % 12 == 0:
        values.add(_canonical(value / 12))
    elif unit.startswith("week"):
        values.add(_canonical(value * 7))
    return values


def untraceable_claims(answer: str, evidence: Evidence) -> list[str]:
    """The claims in `answer` that the evidence does not contain (empty = grounded)."""
    missing: list[str] = []
    either = evidence.numbers | evidence.user_numbers
    for match in _MONEY.finditer(answer):
        raw, scale = (match.group(1), match.group(2)) if match.group(1) else match.group(3, 4)
        value = _scaled(raw, scale)
        if value is not None and _canonical(value) not in either:
            missing.append(match.group(0).strip())
    for match in _PERCENT.finditer(answer):
        value = _decimal(match.group(1))
        if value is not None and _canonical(value) not in evidence.numbers:
            missing.append(match.group(0).strip())
    for match in _DURATION.finditer(answer):
        values = _duration_values(match.group(1), match.group(2))
        if values and not values & evidence.numbers:
            missing.append(match.group(0).strip())
    for match in _UNIT.finditer(answer):
        value = _decimal(match.group(1))
        # the number must appear with the same unit: "5 kW" is not supported by "5 units"
        if value is not None and (_canonical(value), _unit(match.group(2))) not in (
            evidence.quantities
        ):
            missing.append(match.group(0).strip())
    for date in _dates(answer):
        if date not in evidence.dates:
            missing.append(f"date {date[1]}/{date[0]}")
    return list(dict.fromkeys(missing))
