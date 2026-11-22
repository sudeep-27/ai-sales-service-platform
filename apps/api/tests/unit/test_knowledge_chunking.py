"""Knowledge documents: front matter, chunking at headings, audiences, search terms, and
the approved documents shipped in apps/api/knowledge."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.knowledge.chunking import (
    MAX_WORDS,
    DocumentError,
    load_directory,
    parse_document,
    query_terms,
    tsquery,
)

KNOWLEDGE = Path(__file__).resolve().parents[2] / "knowledge"

HEADER = """---
slug: test-guide
title: Test guide
doc_type: troubleshooting
category: solar
audience: customer
version: 1
status: approved
approved_by: Ops
approved_on: 2026-11-01
---
"""


def doc(body: str, header: str = HEADER) -> str:
    return header + "\n" + body


class TestParsing:
    def test_sections_become_chunks_with_heading_paths(self) -> None:
        parsed = parse_document(
            doc(
                "# Guide\n\n## Cleaning\n\nUse water.\n\n### Tools\n\nA soft cloth.\n\n"
                "## Errors\n\nNote the code."
            )
        )
        assert [(c.position, c.heading, c.content) for c in parsed.chunks] == [
            (1, "Guide > Cleaning", "Use water."),
            (2, "Guide > Cleaning > Tools", "A soft cloth."),
            (3, "Guide > Errors", "Note the code."),
        ]
        assert parsed.meta.slug == "test-guide"
        assert parsed.meta.approved_on is not None

    def test_audience_tags_narrow_a_section_and_its_children(self) -> None:
        parsed = parse_document(
            doc(
                "## Safe\n\nWipe.\n\n## Checks {audience=technician}\n\nIsolate.\n\n"
                "### More\n\nMeasure.\n\n## Back\n\nDone."
            )
        )
        assert [(c.heading, c.audience) for c in parsed.chunks] == [
            ("Safe", "customer"),
            ("Checks", "technician"),
            ("Checks > More", "technician"),
            ("Back", "customer"),
        ]

    def test_a_section_cannot_widen_the_audience(self) -> None:
        staff = HEADER.replace("audience: customer", "audience: staff")
        parsed = parse_document(doc("## Public {audience=customer}\n\nText.", staff))
        assert parsed.chunks[0].audience == "staff"

    def test_long_sections_are_split(self) -> None:
        paragraph = " ".join(["word"] * 100)
        parsed = parse_document(doc(f"## Long\n\n{paragraph}\n\n{paragraph}\n\n{paragraph}"))
        assert len(parsed.chunks) == 3
        assert all(c.word_count <= MAX_WORDS for c in parsed.chunks)
        huge = parse_document(doc("## Huge\n\n" + " ".join(["w"] * (MAX_WORDS * 2 + 5))))
        assert [c.word_count for c in huge.chunks] == [MAX_WORDS, MAX_WORDS, 5]

    def test_content_hash_changes_with_the_text(self) -> None:
        assert (
            parse_document(doc("## A\n\nOne.")).content_hash
            != parse_document(doc("## A\n\nTwo.")).content_hash
        )

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("no front matter", "missing front matter"),
            ("---\nslug: x\n", "not closed"),
            (HEADER.replace("doc_type: troubleshooting", "doc_type: rumour"), "doc_type must be"),
            (HEADER.replace("slug: test-guide", "slug: Bad Slug"), "slug must be"),
            (HEADER.replace("approved_by: Ops\n", ""), "needs approved_by"),
            (HEADER.replace("approved_on: 2026-11-01", "approved_on: soon"), "approved_on must be"),
            (HEADER.replace("title: Test guide\n", ""), "missing title"),
            (HEADER, "no text"),
            (doc("## X {audience=everyone}\n\nText."), "unknown audience"),
        ],
    )
    def test_invalid_documents(self, text: str, message: str) -> None:
        with pytest.raises(DocumentError, match=message):
            parse_document(text, "file.md")

    def test_drafts_need_no_approval(self) -> None:
        draft = HEADER.replace("status: approved", "status: draft").replace(
            "approved_by: Ops\n", ""
        )
        assert parse_document(doc("## A\n\nText.", draft)).meta.status == "draft"


class TestSearchTerms:
    def test_words_stopwords_and_synonyms(self) -> None:
        assert query_terms("How do I claim the guarantee on my RO?") == [
            "claim",
            "warranty",
            "guarantee",
            "ro",
            "purifier",
        ]

    def test_terms_are_safe_for_to_tsquery(self) -> None:
        terms = query_terms("panel's \"cleaning\" & (inverter) | !error: 'E-03'")
        assert all(t.isalnum() for t in terms)
        assert tsquery(["a", "b"]) == "a | b"

    def test_term_limit(self) -> None:
        assert len(query_terms(" ".join(f"word{i}" for i in range(30)))) == 12


class TestShippedDocuments:
    def test_every_document_is_valid_and_approved(self) -> None:
        docs = load_directory(KNOWLEDGE)
        assert len(docs) >= 8
        for name, parsed in docs:
            assert parsed.meta.status == "approved", name
            assert parsed.chunks, name

    def test_technical_procedures_are_never_customer_readable(self) -> None:
        for _, parsed in load_directory(KNOWLEDGE):
            for chunk in parsed.chunks:
                if "isolat" in chunk.content.lower() and "tester" in chunk.content.lower():
                    assert chunk.audience == "technician", chunk.heading

    def test_documents_carry_no_prices(self) -> None:
        for name, parsed in load_directory(KNOWLEDGE):
            for chunk in parsed.chunks:
                assert "₹" not in chunk.content, name
                assert "Rs." not in chunk.content, name
