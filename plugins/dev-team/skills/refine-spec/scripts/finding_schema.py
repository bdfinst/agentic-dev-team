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

INFERABLE, STAKEHOLDER_INPUT = CLASSIFICATIONS
CONFLICT = "conflict"
DELETE = "delete"

# Categories whose findings record the predictability check.
ALTERNATIVE_CATEGORIES = ("gap", "ambiguity")

# Fields a panelist supplies, per category: the one table the completeness check
# reads. Nested fields (`alternative.text`, `classification.question`, ...) are
# checked beside their parent, see `_missing_field`.
PANELIST_FIELDS = {
    category: (
        "category",
        "issue",
        "citations",
        "consequence",
        *(("alternative",) if category in ALTERNATIVE_CATEGORIES else ()),
        "classification",
        "suggested_rewrite",
    )
    for category in CATEGORIES
}

# Fields only scripts set; a panelist never supplies them.
INTERNAL_FIELDS = ("id", "raised_by", "notes")

# Fields a classification holds, per class.
_CLASSIFICATION_FIELDS = {
    INFERABLE: ("resolution", "rationale"),
    STAKEHOLDER_INPUT: ("question", "recommended_answer"),
}
_REWRITE_FIELDS = ("source", "target", "action")
_OBJECT_FIELDS = ("alternative", "classification", "suggested_rewrite")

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
# one set apart by spaces such as "2 * 3", stays in the text. A span is at
# most 1000 characters, so a run of unclosed markers costs linear time.
_STRONG_RE = re.compile(r"(?<!\w)(\*\*|__)(?=\S)(.{1,1000}?)(?<=\S)\1(?!\w)")
_EMPHASIS_RE = re.compile(r"(?<!\w)(\*|_)(?=\S)(.{1,1000}?)(?<=\S)\1(?!\w)")


MAX_EMPHASIS_PASSES = 4


def _collapse(text: str) -> str:
    return " ".join(text.split())


def normalize(text: Any) -> str:
    """Return `text` in the form quotes are compared in.

    Applies Unicode compatibility folding, maps curly quotes and dashes to
    ASCII, collapses whitespace and line breaks, and removes paired Markdown
    emphasis (spans up to 1000 characters, nested up to 4 deep) and
    inline-code markers. A non-string normalizes to "".
    """
    if not isinstance(text, str):
        return ""
    folded = _collapse(unicodedata.normalize("NFKC", text).translate(_TYPOGRAPHY))
    folded = _INLINE_CODE_RE.sub(r"\1", folded)
    for _ in range(MAX_EMPHASIS_PASSES):
        stripped = _EMPHASIS_RE.sub(r"\2", _STRONG_RE.sub(r"\2", folded))
        if stripped == folded:
            break
        folded = stripped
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


def locate_quote(quote: Any, sources: Mapping[str, str]) -> Span | None:
    """Find `quote` in every source in order; return the first source's span.

    Matches like a citation. Returns None when no source holds it or the
    quote is empty after normalization.
    """
    for source_id in sources:
        span = resolve_quote(source_id, quote, sources).span
        if span is not None:
            return span
    return None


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


def _present(value: Any) -> bool:
    """Return whether `value` is text with something other than whitespace."""
    return isinstance(value, str) and bool(value.strip())


def _field_present(name: str, value: Any) -> bool:
    """Return whether a required field holds the type its name calls for."""
    if name == "citations":
        return isinstance(value, list) and bool(value)
    if name in _OBJECT_FIELDS:
        return isinstance(value, dict) and bool(value)
    return _present(value)


def is_text_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _object(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _missing_field(finding: dict[str, Any], category: str) -> str | None:
    """Return the dotted name of the first required field that is absent."""
    for name in PANELIST_FIELDS[category]:
        value = finding.get(name)
        if not _field_present(name, value):
            return name
        if name == "alternative" and not _present(value.get("text")):
            return "alternative.text"
        if name == "suggested_rewrite":
            for sub in _REWRITE_FIELDS:
                if not _present(value.get(sub)):
                    return f"{name}.{sub}"
        if name == "classification":
            kind = value.get("class")
            if not _present(kind):
                return "classification.class"
            if kind not in CLASSIFICATIONS:
                return None
            for sub in _CLASSIFICATION_FIELDS[kind]:
                if not _present(value.get(sub)):
                    return f"classification.{sub}"
    return None


def _unknown_classification(finding: dict[str, Any]) -> str | None:
    kind = _object(finding.get("classification")).get("class")
    if kind in CLASSIFICATIONS:
        return None
    return (
        f"unknown classification {kind}; expected "
        f"{CLASSIFICATIONS[0]} or {CLASSIFICATIONS[1]}"
    )


def _unknown_category(category: Any) -> str | None:
    if category in CATEGORIES:
        return None
    return (
        f"unknown category {category}; expected "
        f"{', '.join(CATEGORIES[:-1])}, or {CATEGORIES[-1]}"
    )


def _overlap(first: Span, second: Span) -> bool:
    return (
        first.source == second.source
        and first.start < second.end
        and second.start < first.end
    )


def _has_distinct_pair(spans: list[Span]) -> bool:
    return any(
        not _overlap(first, second)
        for index, first in enumerate(spans)
        for second in spans[index + 1 :]
    )


def _checked_rewrite(
    rewrite: dict[str, Any], sources: Mapping[str, str]
) -> tuple[dict[str, str] | None, str | None]:
    action = rewrite["action"]
    if action not in REWRITE_ACTIONS:
        return None, f"invalid rewrite action {action}"
    text = rewrite.get("text")
    if action != DELETE and not _present(text):
        return None, "rewrite text required"
    resolution = resolve_quote(
        rewrite["source"], rewrite["target"], sources, "rewrite target"
    )
    if resolution.span is None:
        return None, resolution.error
    checked = {
        "source": rewrite["source"],
        "target": rewrite["target"],
        "action": action,
    }
    if action != DELETE:
        checked["text"] = text
    return checked, None


def _checked_classification(classification: dict[str, Any]) -> dict[str, str]:
    kind = classification["class"]
    fields = _CLASSIFICATION_FIELDS[kind]
    return {"class": kind, **{name: classification[name] for name in fields}}


def _checked_ruled_out_by(citation: Any) -> dict[str, Any] | None:
    if not isinstance(citation, dict):
        return None
    return {"source": citation.get("source"), "quote": citation.get("quote")}


def _ruled_out_check(
    alternative: dict[str, Any], sources: Mapping[str, str]
) -> tuple[bool, str | None]:
    """Return whether the ruled-out quote is verified, and a note when it is not.

    A missing citation is unverified and carries no note.
    """
    citation = alternative.get("ruled_out_by")
    if citation is None:
        return False, None
    if not isinstance(citation, dict):
        return False, "ruled-out citation must be a JSON object"
    source, quote = citation.get("source"), citation.get("quote")
    if not isinstance(source, str) or not isinstance(quote, str):
        return False, "ruled-out citation needs a text source and quote"
    resolution = resolve_quote(source, quote, sources, "ruled-out quote")
    return resolution.span is not None, resolution.error


def _downgraded(
    classification: dict[str, str], alternative: dict[str, Any]
) -> dict[str, str]:
    """Turn an unproven inferable classification into a stakeholder question."""
    return {
        "class": STAKEHOLDER_INPUT,
        "question": (
            f'Does the spec rule out "{alternative["text"]}"? '
            f"The panelist's rationale: {classification['rationale']}"
        ),
        "recommended_answer": classification["resolution"],
    }


def _apply_predictability(
    checked: dict[str, Any],
    raw_alternative: dict[str, Any],
    sources: Mapping[str, str],
) -> None:
    """Drop an unverified ruled-out quote; downgrade an unproven inferable class.

    An inferable class is proven when the alternative is the sentinel or a
    verified quote of the source rules the alternative out.
    """
    verified, note = _ruled_out_check(raw_alternative, sources)
    if not verified:
        checked["alternative"]["ruled_out_by"] = None
    if checked["classification"]["class"] != INFERABLE:
        return
    if verified or _collapse(raw_alternative["text"]) == NO_ALTERNATIVE:
        return
    checked["classification"] = _downgraded(
        checked["classification"], checked["alternative"]
    )
    notes = list(checked.get("notes") or [])
    if note and note not in notes:
        notes.append(note)
    if notes:
        checked["notes"] = notes


def rejected_entry(
    raw: Any, reason: str | None, raised_by: list[str]
) -> dict[str, Any]:
    """Describe a rejected finding by its raisers, reason, issue text, and quotes."""
    finding = _object(raw)
    citations = finding.get("citations")
    quotes = [
        citation["quote"]
        for citation in (citations if isinstance(citations, list) else [])
        if isinstance(citation, dict) and isinstance(citation.get("quote"), str)
    ]
    issue = finding.get("issue")
    return {
        "raised_by": raised_by,
        "reason": reason,
        "issue": issue if isinstance(issue, str) else "",
        "quotes": quotes,
    }


class Verdict(NamedTuple):
    """An accepted finding in its checked form, or the reason it was rejected."""

    finding: dict[str, Any] | None
    reason: str | None


def _rejected(reason: str | None) -> Verdict:
    return Verdict(None, reason)


def check_finding(finding: Any, sources: Mapping[str, str]) -> Verdict:
    """Check one finding against the normalized `sources`.

    Verifies, in order: the category, the fields the category requires, every
    citation, a conflict's two sides, and the suggested rewrite. A gap or
    ambiguity classified `inferable` without proof that the spec rules out its
    alternative is downgraded to `requires-stakeholder-input`. The accepted
    finding holds only schema fields, so nothing a panelist adds on top
    reaches the report; `INTERNAL_FIELDS` already on it are carried through.
    """
    if not isinstance(finding, dict):
        return _rejected("finding must be a JSON object")
    category = finding.get("category")
    if not _present(category):
        return _rejected("missing category")
    reason = _unknown_category(category)
    if reason is None:
        missing = _missing_field(finding, category)
        reason = f"missing {missing}" if missing else _unknown_classification(finding)
    if reason is not None:
        return _rejected(reason)

    spans, reason = resolve_citations(finding["citations"], sources)
    if reason is not None:
        return _rejected(reason)
    if category == CONFLICT and not _has_distinct_pair(spans):
        return _rejected("conflict needs two distinct citations")
    rewrite, reason = _checked_rewrite(finding["suggested_rewrite"], sources)
    if reason is not None:
        return _rejected(reason)

    checked: dict[str, Any] = {
        "category": category,
        "issue": finding["issue"],
        "citations": [
            {"source": cite["source"], "quote": cite["quote"]}
            for cite in finding["citations"]
        ],
        "consequence": finding["consequence"],
        "classification": _checked_classification(finding["classification"]),
        "suggested_rewrite": rewrite,
    }
    if category in ALTERNATIVE_CATEGORIES:
        alternative = finding["alternative"]
        checked["alternative"] = {
            "text": alternative["text"],
            "ruled_out_by": _checked_ruled_out_by(alternative.get("ruled_out_by")),
        }
    for name in INTERNAL_FIELDS:
        if name in finding:
            checked[name] = finding[name]
    if not is_text_list(checked.get("notes", [])):
        del checked["notes"]
    if category in ALTERNATIVE_CATEGORIES:
        _apply_predictability(checked, finding["alternative"], sources)
    return Verdict(checked, None)
