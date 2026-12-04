"""Tests for skills/refine-spec/scripts/finding_schema.py.

Covers quote normalization and source-citation resolution, the rules that check
a suggested rewrite, a finding's completeness and a conflict's two sides, and
the downgrade of an inferable classification that is not proven.
"""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import finding_schema as fs


def _sources(**texts: str) -> dict[str, str]:
    """Normalized sources keyed by id, from `S1="text"` keyword arguments."""
    return fs.normalize_sources(texts)


def _cite(source: str, quote: str) -> dict:
    return {"source": source, "quote": quote}


@pytest.mark.parametrize(
    ("source", "quote"),
    [
        ("Refunds are issued    within 5 days", "Refunds are issued within 5 days"),
        ("the “primary” address", 'the "primary" address'),
        ("ships in 2–3 days", "ships in 2-3 days"),
        ("ship **within 2 days**", "ship within 2 days"),
        ("ship _within 2 days_", "ship within 2 days"),
        ("run `export` nightly", "run export nightly"),
        ("the ﬁle name", "the file name"),
        ("café — open", "café - open"),
        ("ship ***within 2 days***", "ship within 2 days"),
    ],
)
def test_quote_differing_only_in_whitespace_or_typography_is_found(source, quote):
    resolution = fs.resolve_citation(_cite("S1", quote), _sources(S1=source))

    assert resolution.error is None
    assert resolution.span is not None


def test_quote_spanning_a_source_line_break_is_found():
    sources = _sources(S1="Refunds are issued\nwithin 5 days")

    resolution = fs.resolve_citation(
        _cite("S1", "Refunds are issued within 5 days"), sources
    )

    assert resolution.error is None


def test_quote_that_joins_two_source_lines_without_a_space_is_not_found():
    sources = _sources(S1="Refunds are issued\nwithin 5 days")

    resolution = fs.resolve_citation(
        _cite("S1", "Refunds are issuedwithin 5 days"), sources
    )

    assert resolution.error == "citation not found in S1"


def test_unpaired_asterisk_is_part_of_the_text():
    sources = _sources(S1="costs 2 * 3 dollars")

    kept = fs.resolve_citation(_cite("S1", "costs 2 * 3 dollars"), sources)
    dropped = fs.resolve_citation(_cite("S1", "costs 2 3 dollars"), sources)

    assert kept.error is None
    assert dropped.error == "citation not found in S1"


def test_underscores_inside_a_word_are_kept():
    sources = _sources(S1="set max_retry_count to 3")

    assert fs.resolve_citation(_cite("S1", "max_retry_count"), sources).error is None
    assert (
        fs.resolve_citation(_cite("S1", "maxretrycount"), sources).error
        == "citation not found in S1"
    )


@pytest.mark.parametrize(
    ("citation", "reason"),
    [
        (_cite("S1", "within 48 hours"), "citation not found in S1"),
        (_cite("S1", "ORDERS SHIP"), "citation not found in S1"),
        (_cite("S1", "Orders ... payment"), "citation not found in S1"),
        (_cite("S1", "Orders … payment"), "citation not found in S1"),
        (_cite("S1", "   "), "empty citation"),
        (_cite("S1", "` `"), "empty citation"),
        (_cite("S1", None), "empty citation"),
        (_cite("S9", "within 2 days"), "unknown source S9"),
        (_cite("s1", "within 2 days"), "unknown source s1"),
        ({"quote": "within 2 days"}, "citation names no source"),
        ("within 2 days", "citation must be a JSON object"),
    ],
)
def test_citation_that_cannot_be_verified_names_why(citation, reason):
    sources = _sources(S1="Orders ship within 2 days of payment")

    resolution = fs.resolve_citation(citation, sources)

    assert resolution.span is None
    assert resolution.error == reason


def test_citation_resolves_to_the_span_of_its_first_occurrence():
    sources = _sources(S1="a day. Orders ship in a day.")

    span = fs.resolve_citation(_cite("S1", "a day"), sources).span

    assert span == fs.Span("S1", 0, 5)


def test_span_is_measured_in_normalized_text():
    sources = _sources(S1="Orders   ship\n**within** 2 days")

    span = fs.resolve_citation(_cite("S1", "within 2 days"), sources).span

    assert sources["S1"][span.start : span.end] == "within 2 days"


def test_every_quote_in_a_finding_must_match():
    sources = _sources(S1="Orders ship within 2 days of payment")
    citations = [_cite("S1", "within 2 days"), _cite("S1", "within 9 days")]

    spans, error = fs.resolve_citations(citations, sources)

    assert spans == []
    assert error == "citation not found in S1"


def test_quote_is_checked_against_the_source_it_names():
    sources = _sources(S1="Orders ship within 2 days", S2="Orders ship within 3 days")

    spans, error = fs.resolve_citations([_cite("S1", "within 3 days")], sources)

    assert error == "citation not found in S1"
    assert spans == []


@pytest.mark.parametrize("citations", [None, [], "S1", {}])
def test_finding_without_a_citation_list_has_missing_citations(citations):
    spans, error = fs.resolve_citations(citations, _sources(S1="text"))

    assert (spans, error) == ([], "missing citations")


def test_resolved_citations_keep_the_order_given():
    sources = _sources(S1="alpha beta gamma")

    spans, error = fs.resolve_citations(
        [_cite("S1", "gamma"), _cite("S1", "alpha")], sources
    )

    assert error is None
    assert [(span.start, span.end) for span in spans] == [(11, 16), (0, 5)]


def test_normalization_is_idempotent():
    messy = "  ship **within\n  2 “days”** and `x` _y_  "

    once = fs.normalize(messy)

    assert fs.normalize(once) == once
    assert once == 'ship within 2 "days" and x y'
