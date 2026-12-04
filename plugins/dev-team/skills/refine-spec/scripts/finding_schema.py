"""Pure rules for /refine-spec findings; no file or process I/O.

This module owns the finding vocabulary (categories, classifications, rewrite
actions), the text normalization every quote check shares, and the checks that
decide whether a panelist's finding can be trusted. Callers load the source
texts, pass them through `normalize_sources` once, and hand the result to the
checks.

A source citation is `{"source": "S1", "quote": "..."}`. A quote is found when
its normalized form occurs, case-sensitively, in the normalized text of the
source it names. An ellipsis is not expanded.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, NamedTuple

CATEGORIES = ("gap", "ambiguity", "conflict", "scope-violation")
CLASSIFICATIONS = ("inferable", "requires-stakeholder-input")
REWRITE_ACTIONS = ("replace", "insert-after", "delete")
NO_ALTERNATIVE = "no plausible alternative"

_TYPOGRAPHY = str.maketrans(
    {
        "“": '"',
        "”": '"',
        "„": '"',
        "‟": '"',
        "‘": "'",
        "’": "'",
        "‚": "'",
        "‛": "'",
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
        "―": "-",
        "−": "-",
    }
)
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
# Paired emphasis: the opener follows a non-word character, the closer precedes
# one, and neither touches whitespace on its inner side. An unpaired marker, or
# one set apart by spaces such as "2 * 3", stays in the text.
_STRONG_RE = re.compile(r"(?<!\w)(\*\*|__)(?=\S)(.+?)(?<=\S)\1(?!\w)")
_EMPHASIS_RE = re.compile(r"(?<!\w)(\*|_)(?=\S)(.+?)(?<=\S)\1(?!\w)")


def _collapse(text: str) -> str:
    return " ".join(text.split())


def normalize(text: Any) -> str:
    """Return `text` in the form quotes are compared in.

    Applies Unicode compatibility folding, maps curly quotes and dashes to
    ASCII, collapses whitespace and line breaks, and removes paired Markdown
    emphasis and inline-code markers. A non-string normalizes to "".
    """
    if not isinstance(text, str):
        return ""
    folded = _collapse(unicodedata.normalize("NFKC", text).translate(_TYPOGRAPHY))
    folded = _INLINE_CODE_RE.sub(r"\1", folded)
    previous = None
    while previous != folded:
        previous = folded
        folded = _STRONG_RE.sub(r"\2", folded)
        folded = _EMPHASIS_RE.sub(r"\2", folded)
    return _collapse(folded)


def normalize_sources(texts: Mapping[str, str]) -> dict[str, str]:
    """Normalize each source text once, keeping the order of `texts`."""
    return {source_id: normalize(text) for source_id, text in texts.items()}


@dataclass(frozen=True)
class Span:
    """A half-open character range in one source's normalized text."""

    source: str
    start: int
    end: int


class Resolution(NamedTuple):
    """The span a quote resolved to, or the reason it did not."""

    span: Span | None
    error: str | None


def resolve_quote(
    source_id: Any,
    quote: Any,
    sources: Mapping[str, str],
    noun: str = "citation",
) -> Resolution:
    """Find `quote` in the normalized source `source_id`; first occurrence wins.

    `noun` names the quote's role in the error text ("citation",
    "rewrite target", ...).
    """
    if not isinstance(source_id, str) or not source_id:
        return Resolution(None, f"{noun} names no source")
    if source_id not in sources:
        return Resolution(None, f"unknown source {source_id}")
    wanted = normalize(quote)
    if not wanted:
        return Resolution(None, f"empty {noun}")
    start = sources[source_id].find(wanted)
    if start < 0:
        return Resolution(None, f"{noun} not found in {source_id}")
    return Resolution(Span(source_id, start, start + len(wanted)), None)


def resolve_citation(
    citation: Any, sources: Mapping[str, str], noun: str = "citation"
) -> Resolution:
    """Resolve one source citation `{"source", "quote"}` to its span."""
    if not isinstance(citation, dict):
        return Resolution(None, f"{noun} must be a JSON object")
    return resolve_quote(citation.get("source"), citation.get("quote"), sources, noun)


def resolve_citations(
    citations: Any, sources: Mapping[str, str]
) -> tuple[list[Span], str | None]:
    """Resolve every citation of a finding, in order.

    Returns the spans and None, or no spans and the first failure's reason.
    """
    if not isinstance(citations, list) or not citations:
        return [], "missing citations"
    spans: list[Span] = []
    for citation in citations:
        resolution = resolve_citation(citation, sources)
        if resolution.span is None:
            return [], resolution.error
        spans.append(resolution.span)
    return spans, None
