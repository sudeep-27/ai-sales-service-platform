"""Priority explanations are built from what the triage suggestion contains."""

from __future__ import annotations

from app.ai.triage.rules import classify_by_rules, explain_priority


def test_safety_words_explain_an_urgent_priority() -> None:
    text = explain_priority(
        source="rules",
        category="safety",
        urgency="critical",
        symptoms=["sparks"],
        safety_found=["sparks", "burning smell"],
    )
    assert text.startswith("P1 (urgent) because the complaint mentions “sparks”, “burning smell”")


def test_rules_name_the_words_and_the_category_urgency() -> None:
    s = classify_by_rules("Inverter stopped", "It shows an error code since morning.")
    text = explain_priority(
        source=s.source,
        category=s.category,
        urgency=s.urgency,
        symptoms=s.symptoms,
        safety_found=s.safety_terms,
    )
    assert text.startswith("The keyword rules classed this as Not working (symptoms: “stopped”")
    assert text.endswith("Not working complaints are high urgency, which means P2 (high).")


def test_no_symptoms_keeps_the_normal_priority() -> None:
    text = explain_priority(
        source="rules", category="other", urgency="medium", symptoms=[], safety_found=[]
    )
    assert "no known symptom words" in text
    assert text.startswith("P3 (normal)")


def test_an_ai_judgement_that_differs_from_the_category_default_is_said_so() -> None:
    text = explain_priority(
        source="llm",
        category="performance",
        urgency="high",
        symptoms=["generation halved"],
        safety_found=[],
    )
    assert text == (
        "The AI model classed this as Performance (symptoms: “generation halved”). "
        "It judged the urgency high, which means P2 (high)."
    )
