"""Approved documents → searchable chunks (docs/AI_DESIGN.md §B, retrieval).

A document is a Markdown file with a small front-matter block:

    ---
    slug: solar-troubleshooting
    title: Solar system troubleshooting
    doc_type: troubleshooting
    category: solar
    audience: customer
    version: 2026.11
    status: approved
    approved_by: Voltline Operations
    approved_on: 2026-11-01
    ---

It is cut at its headings; a long section is split at paragraph boundaries so each chunk
stays under `MAX_WORDS`. A heading may narrow who can read its section and everything
under it: `## Checks for technicians {audience=technician}`. Audiences are ordered
customer < staff < technician; a section can only narrow, never widen, its document's.

Pure Python: no database.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Final

DOC_TYPES: Final = (
    "warranty",
    "installation",
    "maintenance",
    "troubleshooting",
    "safety",
    "policy",
    "product_guide",
)
CATEGORIES: Final = ("general", "solar", "cctv", "purifier")
AUDIENCES: Final = ("customer", "staff", "technician")
STATUSES: Final = ("approved", "draft")
MAX_WORDS: Final = 180
REQUIRED: Final = ("slug", "title", "doc_type", "category", "audience", "version", "status")

_HEADING = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_AUDIENCE_TAG = re.compile(r"\s*\{audience=(\w+)\}\s*$")
_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class DocumentError(ValueError):
    """The file is not a valid knowledge document."""


@dataclass(frozen=True, slots=True)
class DocumentMeta:
    slug: str
    title: str
    doc_type: str
    category: str
    audience: str
    version: str
    status: str
    approved_by: str | None
    approved_on: date | None


@dataclass(frozen=True, slots=True)
class ChunkDraft:
    position: int
    heading: str
    audience: str
    content: str

    @property
    def word_count(self) -> int:
        return len(self.content.split())


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    meta: DocumentMeta
    body: str
    content_hash: str
    chunks: tuple[ChunkDraft, ...]


def _front_matter(text: str, source: str) -> tuple[dict[str, str], str]:
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        raise DocumentError(f"{source}: missing front matter (start the file with ---).")
    try:
        end = next(i for i, line in enumerate(lines[1:], start=1) if line.strip() == "---")
    except StopIteration as exc:
        raise DocumentError(f"{source}: the front matter is not closed with ---.") from exc
    values: dict[str, str] = {}
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.partition(":")
        if not sep:
            raise DocumentError(f"{source}: front-matter line without a colon: {line!r}")
        values[key.strip().lower()] = value.strip().strip('"').strip("'")
    return values, "\n".join(lines[end + 1 :]).strip()


def _meta(values: dict[str, str], source: str) -> DocumentMeta:
    missing = [k for k in REQUIRED if not values.get(k)]
    if missing:
        raise DocumentError(f"{source}: missing {', '.join(missing)} in the front matter.")
    checks = {
        "doc_type": DOC_TYPES,
        "category": CATEGORIES,
        "audience": AUDIENCES,
        "status": STATUSES,
    }
    for key, allowed in checks.items():
        if values[key] not in allowed:
            raise DocumentError(f"{source}: {key} must be one of {', '.join(allowed)}.")
    if not _SLUG.match(values["slug"]):
        raise DocumentError(f"{source}: slug must be lowercase words joined by hyphens.")
    approved_on: date | None = None
    if values.get("approved_on"):
        try:
            approved_on = date.fromisoformat(values["approved_on"])
        except ValueError as exc:
            raise DocumentError(f"{source}: approved_on must be a date (YYYY-MM-DD).") from exc
    approved_by = values.get("approved_by") or None
    if values["status"] == "approved" and (approved_by is None or approved_on is None):
        raise DocumentError(f"{source}: an approved document needs approved_by and approved_on.")
    return DocumentMeta(
        slug=values["slug"],
        title=values["title"][:200],
        doc_type=values["doc_type"],
        category=values["category"],
        audience=values["audience"],
        version=values["version"][:40],
        status=values["status"],
        approved_by=approved_by,
        approved_on=approved_on,
    )


def _narrower(current: str, requested: str, source: str) -> str:
    if requested not in AUDIENCES:
        raise DocumentError(f"{source}: unknown audience {requested!r} in a heading.")
    return max(current, requested, key=AUDIENCES.index)


def _split(paragraphs: list[str]) -> list[str]:
    """Group paragraphs into pieces of at most MAX_WORDS (a longer paragraph is cut)."""
    pieces: list[str] = []
    current: list[str] = []
    count = 0
    for paragraph in paragraphs:
        words = paragraph.split()
        while len(words) > MAX_WORDS:
            if current:
                pieces.append("\n\n".join(current))
                current, count = [], 0
            pieces.append(" ".join(words[:MAX_WORDS]))
            words = words[MAX_WORDS:]
        if not words:
            continue
        text = " ".join(words) if len(words) != len(paragraph.split()) else paragraph
        if count + len(words) > MAX_WORDS and current:
            pieces.append("\n\n".join(current))
            current, count = [], 0
        current.append(text)
        count += len(words)
    if current:
        pieces.append("\n\n".join(current))
    return pieces


def load_directory(directory: Path) -> list[tuple[str, ParsedDocument]]:
    """Parse every `*.md` file in `directory` (file name, document), sorted by name."""
    docs = [
        (path.name, parse_document(path.read_text(encoding="utf-8"), path.name))
        for path in sorted(directory.glob("*.md"))
    ]
    slugs = [doc.meta.slug for _, doc in docs]
    duplicates = sorted({s for s in slugs if slugs.count(s) > 1})
    if duplicates:
        raise DocumentError(f"Duplicate document slugs: {', '.join(duplicates)}.")
    return docs


def parse_document(text: str, source: str = "document") -> ParsedDocument:
    values, body = _front_matter(text, source)
    meta = _meta(values, source)
    # (level, title, audience) of the open headings; level 0 is the document itself
    stack: list[tuple[int, str, str]] = [(0, meta.title, meta.audience)]
    sections: list[tuple[str, str, list[str]]] = []
    paragraph: list[str] = []
    current: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            current.append("\n".join(paragraph).strip())
            paragraph.clear()

    def flush_section() -> None:
        flush_paragraph()
        if current:
            path = " > ".join(title for _, title, _ in stack[1:]) or meta.title
            sections.append((path, stack[-1][2], list(current)))
            current.clear()

    for line in body.split("\n"):
        heading = _HEADING.match(line)
        if heading:
            flush_section()
            level, title = len(heading.group(1)), heading.group(2)
            tag = _AUDIENCE_TAG.search(title)
            while stack[-1][0] >= level:
                stack.pop()
            audience = stack[-1][2]
            if tag:
                audience = _narrower(audience, tag.group(1), source)
                title = _AUDIENCE_TAG.sub("", title)
            stack.append((level, title.strip(), audience))
        elif line.strip():
            paragraph.append(line.rstrip())
        else:
            flush_paragraph()
    flush_section()
    if not sections:
        raise DocumentError(f"{source}: the document has no text.")

    chunks: list[ChunkDraft] = []
    for path, audience, paragraphs in sections:
        for piece in _split(paragraphs):
            chunks.append(
                ChunkDraft(position=len(chunks) + 1, heading=path, audience=audience, content=piece)
            )
    digest = hashlib.sha256(text.replace("\r\n", "\n").encode()).hexdigest()
    return ParsedDocument(meta=meta, body=body, content_hash=digest, chunks=tuple(chunks))


# ---------------------------------------------------------------- search queries

_STOPWORDS: Final = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "can",
        "do",
        "does",
        "for",
        "from",
        "have",
        "how",
        "i",
        "if",
        "in",
        "is",
        "it",
        "its",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "please",
        "should",
        "so",
        "that",
        "the",
        "this",
        "to",
        "was",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "you",
        "your",
        "yours",
        "tell",
        "about",
        "any",
        "there",
        "them",
        "they",
        "need",
        "want",
        "get",
    }
)
#: Small vocabulary bridges for lexical search (the documents' words on the right).
SYNONYMS: Final[dict[str, tuple[str, ...]]] = {
    "guarantee": ("warranty",),
    "claim": ("warranty",),
    "camera": ("cctv",),
    "cameras": ("cctv",),
    "ro": ("purifier",),
    "filter": ("cartridge",),
    "dripping": ("leak",),
    "leaking": ("leak",),
    "fitting": ("installation",),
    "fixed": ("installation",),
    "broken": ("damage",),
    "dirty": ("cleaning",),
    "dust": ("cleaning",),
    "offline": ("connection",),
    "electricity": ("generation",),
    "units": ("generation",),
}
MAX_TERMS: Final = 12


def query_terms(text: str) -> list[str]:
    """Plain lowercase words (safe inside to_tsquery), stopwords dropped, synonyms added."""
    terms: list[str] = []
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if len(word) < 2 or word in _STOPWORDS:
            continue
        for term in (word, *SYNONYMS.get(word, ())):
            if term not in terms:
                terms.append(term)
    return terms[:MAX_TERMS]


def tsquery(terms: list[str]) -> str:
    """Any of the terms (OR); ranking prefers chunks that match more of them."""
    return " | ".join(terms)
