"""Pure rules for /refine-spec findings; no file or process I/O.

This module owns the finding vocabulary (categories, classifications, rewrite
actions), the text normalization every quote check shares, and the checks that
decide whether a panelist's finding can be trusted. Callers load the source
texts, pass them through `normalize_sources` once, and hand the result to the
checks.

A source citation is `{"source": "S1", "quote": "..."}`. A repo citation is
`{"path": "src/ids.py", "line": 3, "quote": "..."}`; an injected reader supplies
the file's text, so the checks here stay free of I/O. A quote is found when its
normalized form occurs, case-sensitively, in the normalized text of the source
or file it names. An ellipsis is not expanded.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, NamedTuple

CATEGORIES = ("gap", "ambiguity", "conflict", "scope-violation")
CLASSIFICATIONS = ("inferable", "requires-stakeholder-input")
REWRITE_ACTIONS = ("replace", "insert-after", "delete")
NO_ALTERNATIVE = "no plausible alternative"

INFERABLE, STAKEHOLDER_INPUT = CLASSIFICATIONS
GAP = "gap"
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

# Fields only scripts set; a panelist never supplies them. `needs_completion`
# marks an adapted gherkin-critic finding that consolidation has yet to complete.
INTERNAL_FIELDS = ("id", "raised_by", "notes", "needs_completion")

# A repo citation's span names its file as `repo:<path>`; a source id never
# starts with it.
REPO_PREFIX = "repo:"

# The fields consolidation supplies when it completes an adapted finding; the
# category and citations stay as adapted.
CONTENT_FIELDS = tuple(
    name for name in PANELIST_FIELDS[GAP] if name not in ("category", "citations")
)

# Fields a classification holds, per class.
_CLASSIFICATION_FIELDS = {
    INFERABLE: ("resolution", "rationale"),
    STAKEHOLDER_INPUT: ("question", "recommended_answer"),
}
_REWRITE_FIELDS = ("source", "target", "action")
_OBJECT_FIELDS = ("alternative", "classification", "suggested_rewrite")

_TYPOGRAPHY = str.maketrans(
    {
        "\u201c": '"',  # LEFT DOUBLE QUOTATION MARK
        "\u201d": '"',  # RIGHT DOUBLE QUOTATION MARK
        "\u201e": '"',  # DOUBLE LOW-9 QUOTATION MARK
        "\u201f": '"',  # DOUBLE HIGH-REVERSED-9 QUOTATION MARK
        "\u2018": "'",  # LEFT SINGLE QUOTATION MARK
        "\u2019": "'",  # RIGHT SINGLE QUOTATION MARK
        "\u201a": "'",  # SINGLE LOW-9 QUOTATION MARK
        "\u201b": "'",  # SINGLE HIGH-REVERSED-9 QUOTATION MARK
        "\u2010": "-",  # HYPHEN
        "\u2011": "-",  # NON-BREAKING HYPHEN
        "\u2012": "-",  # FIGURE DASH
        "\u2013": "-",  # EN DASH
        "\u2014": "-",  # EM DASH
        "\u2015": "-",  # HORIZONTAL BAR
        "\u2212": "-",  # MINUS SIGN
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


def normalize(text: Any, markdown: bool = True) -> str:
    """Return `text` in the form quotes are compared in.

    Applies Unicode compatibility folding, maps curly quotes and dashes to
    ASCII, collapses whitespace and line breaks, and, when `markdown` is true,
    removes paired Markdown emphasis (spans up to 1000 characters, nested up to
    4 deep) and inline-code markers. A non-string normalizes to "".
    """
    if not isinstance(text, str):
        return ""
    folded = _collapse(unicodedata.normalize("NFKC", text).translate(_TYPOGRAPHY))
    if not markdown:
        return folded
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
    """A half-open character range in one source's or repo file's normalized text."""

    source: str
    start: int
    end: int

    @property
    def is_repo(self) -> bool:
        return self.source.startswith(REPO_PREFIX)


# Reads a repo citation's path: returns an object with `text` (the file's
# text, or None) and `error` (why it cannot be cited, or None).
RepoReader = Callable[[Any], Any]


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


def is_repo_citation(citation: Any) -> bool:
    """Return whether `citation` names a repo file rather than a source."""
    return isinstance(citation, dict) and "path" in citation


@functools.lru_cache(maxsize=16)
def _normalized_repo_text(text: str) -> str:
    """Normalize a repo file's text; a file cited again is not normalized twice.

    Repo text and its quotes keep their Markdown markers: a repo file can reach
    1 MiB, and stripping paired emphasis from that much text takes minutes on
    adversarial input. Code and prose in a repo are quoted as written.
    """
    return normalize(text, markdown=False)


def _resolve_repo_citation(
    citation: dict[str, Any], repo_reader: RepoReader | None, noun: str
) -> Resolution:
    if "source" in citation:
        return Resolution(None, f"{noun} names both a source and a repo path")
    if repo_reader is None:
        return Resolution(None, "repo citations are not available")
    path = citation["path"]
    read = repo_reader(path)
    if read.error is not None:
        return Resolution(None, read.error)
    wanted = normalize(citation.get("quote"), markdown=False)
    if not wanted:
        return Resolution(None, f"empty {noun}")
    start = _normalized_repo_text(read.text).find(wanted)
    if start < 0:
        return Resolution(None, f"{noun} not found in {path}")
    return Resolution(Span(f"{REPO_PREFIX}{path}", start, start + len(wanted)), None)


def resolve_citation(
    citation: Any,
    sources: Mapping[str, str],
    repo_reader: RepoReader | None = None,
    noun: str = "citation",
) -> Resolution:
    """Resolve one citation, to a source's span or to a repo file's span.

    A source citation is `{"source", "quote"}`; a repo citation is `{"path",
    "line", "quote"}` and needs `repo_reader`. The line is informational.
    """
    if not isinstance(citation, dict):
        return Resolution(None, f"{noun} must be a JSON object")
    if "path" in citation:
        return _resolve_repo_citation(citation, repo_reader, noun)
    return resolve_quote(citation.get("source"), citation.get("quote"), sources, noun)


def resolve_citations(
    citations: Any,
    sources: Mapping[str, str],
    repo_reader: RepoReader | None = None,
) -> tuple[list[Span], str | None]:
    """Resolve every citation of a finding, in order.

    Returns the spans and None, or no spans and the first failure's reason.
    """
    if not isinstance(citations, list) or not citations:
        return [], "missing citations"
    spans: list[Span] = []
    for citation in citations:
        resolution = resolve_citation(citation, sources, repo_reader)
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


def empty_content() -> dict[str, Any]:
    """Return every content field, empty: text for a text field, `{}` otherwise."""
    return {name: {} if name in _OBJECT_FIELDS else "" for name in CONTENT_FIELDS}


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


def _has_distinct_pair(spans: Sequence[Span]) -> bool:
    return any(
        not _overlap(first, second)
        for index, first in enumerate(spans)
        for second in spans[index + 1 :]
    )


def _conflict_defect(spans: Sequence[Span]) -> str | None:
    """Return why a conflict's citations are not two sides of it, or None.

    The sides are two distinct citations, at least one from an input.
    """
    if not _has_distinct_pair(spans):
        return "conflict needs two distinct citations"
    if all(span.is_repo for span in spans):
        return "conflict needs an input citation"
    return None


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


def _checked_citation(citation: dict[str, Any]) -> dict[str, Any]:
    """Return a citation holding only its schema fields."""
    if "path" not in citation:
        return {"source": citation.get("source"), "quote": citation.get("quote")}
    checked = {"path": citation["path"], "quote": citation.get("quote")}
    line = citation.get("line")
    if isinstance(line, int) and not isinstance(line, bool):
        checked["line"] = line
    return checked


def _checked_ruled_out_by(citation: Any) -> dict[str, Any] | None:
    return _checked_citation(citation) if isinstance(citation, dict) else None


def _ruled_out_check(
    alternative: dict[str, Any],
    sources: Mapping[str, str],
    repo_reader: RepoReader | None,
) -> tuple[bool, str | None]:
    """Return whether the ruled-out quote is verified, and a note when it is not.

    A missing citation is unverified and carries no note.
    """
    citation = alternative.get("ruled_out_by")
    if citation is None:
        return False, None
    if not isinstance(citation, dict):
        return False, "ruled-out citation must be a JSON object"
    if is_repo_citation(citation):
        resolution = resolve_citation(citation, sources, repo_reader, "ruled-out quote")
        return resolution.span is not None, resolution.error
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
    repo_reader: RepoReader | None,
) -> None:
    """Drop an unverified ruled-out quote; downgrade an unproven inferable class.

    An inferable class is proven when the alternative is the sentinel or a
    verified quote of the source rules the alternative out.
    """
    verified, note = _ruled_out_check(raw_alternative, sources, repo_reader)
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
    """An accepted finding in its checked form, or the reason it was rejected.

    `spans` are the finding's resolved citations, in order; they are empty for
    a rejected finding.
    """

    finding: dict[str, Any] | None
    reason: str | None
    spans: tuple[Span, ...] = ()


def _rejected(reason: str | None) -> Verdict:
    return Verdict(None, reason)


def check_finding(
    finding: Any,
    sources: Mapping[str, str],
    repo_reader: RepoReader | None = None,
) -> Verdict:
    """Check one finding against the normalized `sources` and the repository.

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

    spans, reason = resolve_citations(finding["citations"], sources, repo_reader)
    if reason is not None:
        return _rejected(reason)
    reason = _conflict_defect(spans) if category == CONFLICT else None
    if reason is not None:
        return _rejected(reason)
    rewrite, reason = _checked_rewrite(finding["suggested_rewrite"], sources)
    if reason is not None:
        return _rejected(reason)

    checked: dict[str, Any] = {
        "category": category,
        "issue": finding["issue"],
        "citations": [_checked_citation(cite) for cite in finding["citations"]],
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
        _apply_predictability(checked, finding["alternative"], sources, repo_reader)
    return Verdict(checked, None, tuple(spans))


def finding_number(finding: dict[str, Any]) -> int:
    """Return the number in a finding id of the form `F<n>`."""
    return int(finding["id"][1:])


def _same_problem_candidates(first: dict[str, Any], second: dict[str, Any]) -> bool:
    """Return whether two findings are in one category and have no raiser in common."""
    return first["category"] == second["category"] and not (
        set(first["raised_by"]) & set(second["raised_by"])
    )


def overlap_groups(
    members: Sequence[tuple[dict[str, Any], Sequence[Span]]],
) -> list[list[str]]:
    """Group findings that may describe one problem.

    Each member is a checked finding with its resolved citation spans. Two
    findings are joined when they share a category, have no raiser in common,
    and quote overlapping passages of one source or one repository file;
    joins carry across findings,
    so a chain of overlaps is one group. Returns only groups of two or more
    ids, each sorted by finding number, ordered by their first id.
    """
    parent = list(range(len(members)))

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for first_index, (first, first_spans) in enumerate(members):
        for offset, (second, second_spans) in enumerate(
            members[first_index + 1 :], start=first_index + 1
        ):
            if _same_problem_candidates(first, second) and any(
                _overlap(a, b) for a in first_spans for b in second_spans
            ):
                parent[root(offset)] = root(first_index)
    grouped: dict[int, list[dict[str, Any]]] = {}
    for index, (finding, _) in enumerate(members):
        grouped.setdefault(root(index), []).append(finding)
    groups = [
        sorted(map(finding_number, findings))
        for findings in grouped.values()
        if len(findings) > 1
    ]
    return [[f"F{number}" for number in group] for group in sorted(groups)]
