"""Display names for codes that appear in reports."""

from __future__ import annotations

from typing import Final

LEAD_SOURCES: Final[dict[str, str]] = {
    "website": "Website",
    "recommendation": "Recommendation",
    "assistant": "Assistant",
    "phone": "Phone",
    "walk_in": "Walk-in",
    "referral": "Referral",
    "other": "Other",
}

PRIORITIES: Final[dict[str, str]] = {
    "p1": "P1 · Urgent",
    "p2": "P2 · High",
    "p3": "P3 · Normal",
    "p4": "P4 · Low",
}

TICKET_CATEGORIES: Final[dict[str, str]] = {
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
