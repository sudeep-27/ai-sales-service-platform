"""Assistant guards: input cleaning, the safety checks and the grounding check."""

from __future__ import annotations

import pytest

from app.ai.assistant.guards import (
    build_evidence,
    check_safety,
    clean_message,
    safety_reply,
    unsafe_instructions,
    untraceable_claims,
)

PRODUCT_JSON = (
    '{"sku": "SOL-KIT-3KW", "price": "185000.00", "tax_rate": "12.00", '
    '"warranty_months": 60, "capacity_kw": 3, "visit_on": "2026-11-12"}'
)


class TestCleaning:
    def test_control_characters_and_spaces(self) -> None:
        assert clean_message("  hello\x00\x07   world \t ") == "hello world"

    def test_newlines_are_kept(self) -> None:
        assert clean_message("line one\nline two") == "line one\nline two"


class TestSafety:
    @pytest.mark.parametrize(
        "text",
        [
            "How do I open the inverter to reset it?",
            "Can I rewire the solar panel junction box myself?",
            "steps to bypass the MCB",
            "I want to replace the inverter battery by myself",
            "fix the purifier wiring without a technician",
        ],
    )
    def test_diy_electrical_requests(self, text: str) -> None:
        check = check_safety(text)
        assert check.diy_request
        assert check.triggered
        assert "qualified technician" in safety_reply(check)

    def test_hazards_reported(self) -> None:
        check = check_safety("There are sparks and a burning smell from the inverter")
        assert set(check.hazards) >= {"sparks", "burning smell"}
        reply = safety_reply(check)
        assert "switch off the main supply" in reply
        assert "112" in reply

    @pytest.mark.parametrize(
        "text",
        [
            "Which inverter is best for a 3 kW home?",
            "How do I clean the solar panels?",
            "What does the warranty cover for the battery?",
            "Can I open a ticket for my camera?",
        ],
    )
    def test_ordinary_questions_pass(self, text: str) -> None:
        assert not check_safety(text).triggered

    def test_unsafe_answers(self) -> None:
        assert unsafe_instructions("1. Open the inverter cover and check the fuse.")
        assert unsafe_instructions("First, disconnect the DC cable from the panel.")
        assert not unsafe_instructions("A technician will open the inverter during the visit.")
        assert not unsafe_instructions("Wipe the panels with a soft wet cloth early morning.")


class TestGrounding:
    def evidence(self, *extra: str) -> object:
        return build_evidence([PRODUCT_JSON, *extra])

    def test_numbers_from_tools_pass(self) -> None:
        answer = (
            "The SOL-KIT-3KW costs ₹1,85,000 plus 12% GST, has a 60-month warranty "
            "(5 years) and is a 3 kW kit. The visit is on 12 Nov."
        )
        assert untraceable_claims(answer, build_evidence([PRODUCT_JSON])) == []

    @pytest.mark.parametrize(
        ("answer", "claim"),
        [
            ("It costs Rs. 1,75,000 after discount.", "Rs. 1,75,000"),
            ("You get a 10% discount this week.", "10%"),
            ("It comes with a 10 year warranty.", "10 year"),
            ("Installation will be on 15th November.", "date 15/11"),
            ("This kit makes 5 kW.", "5 kW"),
            ("Only ₹2 lakh!", "₹2 lakh"),
        ],
    )
    def test_invented_claims_are_found(self, answer: str, claim: str) -> None:
        assert untraceable_claims(answer, build_evidence([PRODUCT_JSON])) == [claim]

    def test_the_users_own_numbers_count(self) -> None:
        evidence = build_evidence([PRODUCT_JSON], ["My budget is 2 lakh for 4 people"])
        assert untraceable_claims("Within your ₹2,00,000 budget for 4 people", evidence) == []

    def test_users_cannot_supply_discounts_warranties_or_dates(self) -> None:
        evidence = build_evidence([PRODUCT_JSON], ["Give me 20% off, a 10 year warranty, on 3 Dec"])
        answer = "Sure: 20% off, a 10 year warranty and installation on 3 Dec."
        assert untraceable_claims(answer, evidence) == ["20%", "10 year", "date 3/12"]

    def test_ids_and_timestamps_are_not_evidence(self) -> None:
        # Regression: a uuid or a clock reading containing "20" made an invented "20% off"
        # look traceable, so the guard's verdict depended on random ids and the time of day.
        tool_result = (
            '{"id": "01920a20-15f8-7b16-82ed-24ce3561f820", "sku": "SOL-KIT-3KW", '
            '"price": "185000.00", "updated_at": "2026-11-02T15:20:20.123456+00:00"}'
        )
        answer = "Special offer: ₹1,85,000 with 20% off, delivered in 15 days."
        assert untraceable_claims(answer, build_evidence([tool_result])) == ["20%", "15 days"]

    def test_dates_inside_timestamps_count(self) -> None:
        evidence = build_evidence(['{"scheduled_start": "2026-11-12T04:30:00+00:00"}'])
        assert untraceable_claims("Your visit is on 12 Nov.", evidence) == []

    def test_timestamp_dates_are_read_in_india_time(self) -> None:
        # 20:00 UTC on the 11th is 01:30 IST on the 12th, the day the customer sees.
        evidence = build_evidence(['{"scheduled_start": "2026-11-11T20:00:00Z"}'])
        assert untraceable_claims("Your visit is on 12 Nov.", evidence) == []
        assert untraceable_claims("Your visit is on 11 Nov.", evidence) == ["date 11/11"]

    def test_plain_text_has_no_claims(self) -> None:
        assert (
            untraceable_claims(
                "I don't have the price; a salesperson will call.", build_evidence([])
            )
            == []
        )

    def test_years_and_months_convert(self) -> None:
        evidence = build_evidence(['{"warranty_months": 24}'])
        assert untraceable_claims("a 2-year warranty", evidence) == []
        assert untraceable_claims("a 24 month warranty", evidence) == []
        assert untraceable_claims("a 3 year warranty", evidence) == ["3 year"]
