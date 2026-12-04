"""Tests for skills/refine-spec/scripts/finding_schema.py.

Covers quote normalization and source-citation resolution, the rules that check
a suggested rewrite, a finding's completeness and a conflict's two sides, and
the downgrade of an inferable classification that is not proven.
"""

from __future__ import annotations

import sys
import time

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import finding_schema as fs
from repo_reader import RepoRead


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


def test_the_content_fields_a_gap_leaves_for_completion_are_the_panelist_fields():
    assert fs.CONTENT_FIELDS == (
        "issue",
        "consequence",
        "alternative",
        "classification",
        "suggested_rewrite",
    )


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


def test_a_quote_is_located_in_the_first_source_that_holds_it():
    sources = _sources(S1="alpha", S2="beta gamma", S3="gamma")

    assert fs.locate_quote("gamma", sources) == fs.Span("S2", 5, 10)


@pytest.mark.parametrize("quote", ["delta", "GAMMA", "", "   ", None])
def test_a_quote_no_source_holds_is_not_located(quote):
    assert fs.locate_quote(quote, _sources(S1="alpha gamma")) is None


def test_normalization_is_idempotent():
    messy = "  ship **within\n  2 “days”** and `x` _y_  "

    once = fs.normalize(messy)

    assert fs.normalize(once) == once
    assert once == 'ship within 2 "days" and x y'


# --- rewrites, completeness, and conflict sides ----------------------------


def _stakeholder() -> dict:
    return {
        "class": "requires-stakeholder-input",
        "question": "Which days count?",
        "recommended_answer": "Business days",
    }


def _inferable() -> dict:
    return {"class": "inferable", "resolution": "Use UTC", "rationale": "Stated in S1"}


def _rewrite(**overrides) -> dict:
    rewrite = {
        "source": "S1",
        "target": "within 2 days",
        "action": "replace",
        "text": "within 2 business days",
    }
    rewrite.update(overrides)
    return {key: value for key, value in rewrite.items() if value is not ...}


def _finding(category: str = "gap", **overrides) -> dict:
    finding = {
        "category": category,
        "issue": "The delivery window is not defined",
        "citations": [_cite("S1", "within 2 days")],
        "consequence": "Support answers disputes inconsistently",
        "alternative": {"text": "calendar days", "ruled_out_by": None},
        "classification": _stakeholder(),
        "suggested_rewrite": _rewrite(),
    }
    if category in ("conflict", "scope-violation"):
        del finding["alternative"]
    finding.update(overrides)
    return {key: value for key, value in finding.items() if value is not ...}


ORDERS = "Orders ship within 2 days of payment"


def _check(finding, **texts: str) -> fs.Verdict:
    return fs.check_finding(finding, _sources(**(texts or {"S1": ORDERS})))


def test_complete_finding_is_accepted_with_its_content_fields():
    verdict = _check(_finding())

    assert verdict.reason is None
    assert verdict.finding == _finding()


def test_unknown_fields_do_not_reach_the_accepted_finding():
    verdict = _check(_finding(severity="high", extra={"a": 1}))

    assert verdict.reason is None
    assert verdict.finding == _finding()


def test_internal_fields_are_carried_through():
    verdict = _check(_finding(id="F7", raised_by=["plan-review-ux"]))

    assert verdict.finding["id"] == "F7"
    assert verdict.finding["raised_by"] == ["plan-review-ux"]


@pytest.mark.parametrize("finding", [None, [], "text", 3])
def test_finding_that_is_not_an_object_is_rejected(finding):
    assert _check(finding).reason == "finding must be a JSON object"


@pytest.mark.parametrize(
    ("rewrite", "reason"),
    [
        (_rewrite(), None),
        (_rewrite(action="delete", target="of payment", text=...), None),
        (_rewrite(action="delete", target="of payment", text="x"), None),
        (
            _rewrite(action="insert-after", target="of payment", text="excluding X"),
            None,
        ),
        (_rewrite(target="within 3 days"), "rewrite target not found in S1"),
        (
            _rewrite(action="insert-after", target="within 9 days", text="."),
            "rewrite target not found in S1",
        ),
        (_rewrite(text=...), "rewrite text required"),
        (_rewrite(text="   "), "rewrite text required"),
        (_rewrite(action="insert-after", text=...), "rewrite text required"),
        (_rewrite(action="rewrite", text="soon"), "invalid rewrite action rewrite"),
        (_rewrite(source="S9", text="soon"), "unknown source S9"),
        (_rewrite(target="WITHIN 2 DAYS"), "rewrite target not found in S1"),
        (_rewrite(target="` `"), "empty rewrite target"),
        (_rewrite(target="   "), "missing suggested_rewrite.target"),
        (_rewrite(source=...), "missing suggested_rewrite.source"),
        (_rewrite(target=...), "missing suggested_rewrite.target"),
        (_rewrite(action=...), "missing suggested_rewrite.action"),
    ],
)
def test_suggested_rewrite_must_name_a_real_target_and_a_valid_action(rewrite, reason):
    verdict = _check(_finding(suggested_rewrite=rewrite))

    assert verdict.reason == reason
    assert (verdict.finding is not None) == (reason is None)


def test_accepted_delete_rewrite_has_no_text():
    verdict = _check(_finding(suggested_rewrite=_rewrite(action="delete", text="x")))

    assert verdict.finding["suggested_rewrite"] == {
        "source": "S1",
        "target": "within 2 days",
        "action": "delete",
    }


_STAKEHOLDER_CLASS = "requires-stakeholder-input"


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"category": ...}, "category"),
        ({"category": ""}, "category"),
        ({"issue": ...}, "issue"),
        ({"issue": "   "}, "issue"),
        ({"citations": ...}, "citations"),
        ({"consequence": ...}, "consequence"),
        ({"consequence": " \n"}, "consequence"),
        ({"alternative": ...}, "alternative"),
        ({"alternative": {"ruled_out_by": None}}, "alternative.text"),
        ({"alternative": "calendar days"}, "alternative"),
        ({"suggested_rewrite": ...}, "suggested_rewrite"),
        ({"suggested_rewrite": "replace it"}, "suggested_rewrite"),
        ({"classification": ...}, "classification"),
        ({"classification": {"question": "q"}}, "classification.class"),
        (
            {"classification": {"class": _STAKEHOLDER_CLASS, "question": "q"}},
            "classification.recommended_answer",
        ),
        (
            {
                "classification": {
                    "class": _STAKEHOLDER_CLASS,
                    "recommended_answer": "a",
                }
            },
            "classification.question",
        ),
        (
            {"classification": {**_inferable(), "rationale": " "}},
            "classification.rationale",
        ),
        (
            {"classification": {"class": "inferable", "rationale": "r"}},
            "classification.resolution",
        ),
    ],
)
def test_finding_missing_a_field_its_panelist_owns_is_rejected(overrides, field):
    verdict = _check(_finding(**overrides))

    assert verdict.reason == f"missing {field}"
    assert verdict.finding is None


@pytest.mark.parametrize("wrong", [["text"], {"a": 1}, 7, True])
@pytest.mark.parametrize(
    ("build", "field"),
    [
        (lambda v: {"issue": v}, "issue"),
        (lambda v: {"consequence": v}, "consequence"),
        (
            lambda v: {"alternative": {"text": v, "ruled_out_by": None}},
            "alternative.text",
        ),
        (
            lambda v: {"classification": {**_stakeholder(), "question": v}},
            "classification.question",
        ),
        (
            lambda v: {"classification": {**_inferable(), "rationale": v}},
            "classification.rationale",
        ),
        (
            lambda v: {"suggested_rewrite": _rewrite(target=v)},
            "suggested_rewrite.target",
        ),
    ],
)
def test_a_text_field_that_is_not_text_is_rejected_not_a_crash(build, field, wrong):
    verdict = _check(_finding(**build(wrong)))

    assert verdict.finding is None
    assert verdict.reason == f"missing {field}"


@pytest.mark.parametrize("wrong", [["x"], {"a": 1}, 7])
def test_a_rewrite_text_that_is_not_text_is_rejected(wrong):
    verdict = _check(_finding(suggested_rewrite=_rewrite(text=wrong)))

    assert verdict.reason == "rewrite text required"


def test_conflict_and_scope_violation_need_no_alternative():
    assert _check(_finding("scope-violation")).reason is None


@pytest.mark.parametrize("category", ["risk", "Gap", "GAP", "scope_violation"])
def test_category_outside_the_four_is_rejected_listing_the_four(category):
    verdict = _check(_finding(category=category))

    assert verdict.finding is None
    assert verdict.reason == (
        f"unknown category {category}; expected gap, ambiguity, conflict, "
        "or scope-violation"
    )


def test_unknown_classification_is_rejected():
    verdict = _check(_finding(classification={"class": "maybe"}))

    assert verdict.reason == (
        "unknown classification maybe; expected inferable or requires-stakeholder-input"
    )


def test_unverifiable_citation_rejects_the_finding_with_its_reason():
    verdict = _check(_finding(citations=[_cite("S1", "within 48 hours")]))

    assert verdict.reason == "citation not found in S1"


CONFLICT_SOURCES = {
    "S1": "Orders ship within 2 days. Orders ship within 5 days.",
    "S2": "Orders ship within 5 days.",
}


def _conflict(*citations: dict) -> dict:
    return _finding("conflict", citations=list(citations))


@pytest.mark.parametrize(
    "citations",
    [
        [_cite("S1", "within 2 days"), _cite("S1", "within 5 days")],
        [_cite("S1", "within 2 days"), _cite("S2", "within 5 days")],
        [_cite("S1", "within 5 days"), _cite("S2", "within 5 days")],
        [
            _cite("S1", "within 2 days"),
            _cite("S1", "within 2 days"),
            _cite("S2", "within 5 days"),
        ],
    ],
)
def test_conflict_with_two_distinct_citations_is_accepted(citations):
    assert _check(_conflict(*citations), **CONFLICT_SOURCES).reason is None


@pytest.mark.parametrize(
    "citations",
    [
        [_cite("S1", "within 2 days")],
        [_cite("S1", "within 2 days"), _cite("S1", "within  2 days")],
        [_cite("S1", "within 2 days"), _cite("S1", "2 days")],
        [_cite("S1", "within 2 days"), _cite("S1", "Orders ship within 2 days")],
    ],
)
def test_conflict_without_two_distinct_citations_is_rejected(citations):
    verdict = _check(_conflict(*citations), **CONFLICT_SOURCES)

    assert verdict.reason == "conflict needs two distinct citations"


def test_other_categories_may_cite_one_passage_twice():
    citations = [_cite("S1", "within 2 days"), _cite("S1", "within 2 days")]

    assert _check(_finding(citations=citations), **CONFLICT_SOURCES).reason is None


# --- the predictability check ----------------------------------------------

REFUNDS = "Refunds are rounded to the nearest cent"


def _predictable(classification: dict, alternative: dict, category="ambiguity"):
    return _finding(
        category,
        citations=[_cite("S1", "Refunds are rounded")],
        suggested_rewrite=_rewrite(target="rounded", text="rounded half up"),
        classification=classification,
        alternative=alternative,
    )


def _ruled_out(quote, source="S1") -> dict:
    return {"text": "round down", "ruled_out_by": _cite(source, quote)}


@pytest.mark.parametrize(
    ("alternative", "final", "notes"),
    [
        (_ruled_out("rounded to the nearest cent"), "inferable", None),
        (
            {"text": fs.NO_ALTERNATIVE, "ruled_out_by": None},
            "inferable",
            None,
        ),
        (
            {"text": "round down", "ruled_out_by": None},
            "requires-stakeholder-input",
            None,
        ),
        (
            _ruled_out("rounded to the nearest dollar"),
            "requires-stakeholder-input",
            ["ruled-out quote not found in S1"],
        ),
        (
            _ruled_out("rounded to the nearest cent", source="S9"),
            "requires-stakeholder-input",
            ["unknown source S9"],
        ),
        (
            _ruled_out("   "),
            "requires-stakeholder-input",
            ["empty ruled-out quote"],
        ),
        (
            {"text": "round down", "ruled_out_by": "the spec says so"},
            "requires-stakeholder-input",
            ["ruled-out citation must be a JSON object"],
        ),
    ],
)
def test_predictability_check_decides_an_inferable_findings_final_class(
    alternative, final, notes
):
    verdict = _check(_predictable(_inferable(), alternative), S1=REFUNDS)

    assert verdict.reason is None
    assert verdict.finding["classification"]["class"] == final
    assert verdict.finding.get("notes") == notes


def test_sentinel_text_wins_over_an_unverifiable_ruled_out_quote():
    alternative = {"text": fs.NO_ALTERNATIVE, "ruled_out_by": _cite("S1", "nope")}

    verdict = _check(_predictable(_inferable(), alternative), S1=REFUNDS)

    assert verdict.finding["classification"]["class"] == "inferable"
    assert "notes" not in verdict.finding


def test_a_stakeholder_finding_stays_as_it_is_whatever_its_ruled_out_quote():
    stakeholder = _predictable(_stakeholder(), _ruled_out("nope"))

    verdict = _check(stakeholder, S1=REFUNDS)

    assert verdict.finding["classification"] == _stakeholder()
    assert "notes" not in verdict.finding


@pytest.mark.parametrize(
    "build",
    [
        lambda: _predictable(_stakeholder(), _ruled_out("nope")),
        lambda: _predictable(_inferable(), _ruled_out("nope")),
        lambda: _predictable(
            _inferable(),
            {"text": fs.NO_ALTERNATIVE, "ruled_out_by": _cite("S1", "nope")},
        ),
    ],
)
def test_an_unverified_ruled_out_quote_is_never_kept(build):
    verdict = _check(build(), S1=REFUNDS)

    assert verdict.finding["alternative"]["ruled_out_by"] is None


def test_a_verified_ruled_out_quote_is_kept():
    finding = _predictable(_stakeholder(), _ruled_out("rounded to the nearest cent"))

    verdict = _check(finding, S1=REFUNDS)

    assert verdict.finding["alternative"]["ruled_out_by"] == _cite(
        "S1", "rounded to the nearest cent"
    )


@pytest.mark.parametrize(
    "citation",
    [
        {"source": ["S1"], "quote": "rounded to the nearest cent"},
        {"source": "S1", "quote": ["rounded to the nearest cent"]},
        {"source": {"id": "S1"}, "quote": 3},
    ],
)
def test_a_ruled_out_citation_with_non_text_parts_downgrades_not_crashes(citation):
    alternative = {"text": "round down", "ruled_out_by": citation}

    verdict = _check(_predictable(_inferable(), alternative), S1=REFUNDS)

    assert verdict.finding["classification"]["class"] == "requires-stakeholder-input"
    assert verdict.finding["notes"] == [
        "ruled-out citation needs a text source and quote"
    ]
    assert verdict.finding["alternative"]["ruled_out_by"] is None


def test_a_long_emphasized_passage_is_still_stripped_of_its_markers():
    passage = " ".join(["word"] * 150)

    assert fs.normalize(f"**{passage}**") == passage.strip()


def _best_normalize_seconds(text: str) -> float:
    times = []
    for _ in range(3):
        started = time.perf_counter()
        fs.normalize(text)
        times.append(time.perf_counter() - started)
    return min(times)


def test_unclosed_emphasis_markers_normalize_in_linear_time():
    small, large = "*a " * 5000, "*a " * 20000

    assert fs.normalize(large) == large.strip()
    # Four times the input costs about four times as much when linear, and
    # sixteen times as much when each opener scans to the end of the text.
    assert _best_normalize_seconds(large) < 10 * _best_normalize_seconds(small)


def test_deep_nesting_does_not_multiply_the_cost_of_unclosed_markers():
    depth = 150
    nested = "".join(f"*a{i} " for i in range(depth)) + "".join(
        f"x{i}* " for i in range(depth)
    )
    unclosed = "*a " * 3000

    # Each extra pass rescans every unclosed opener, so unbounded passes cost
    # about `depth` times the unclosed-only run; the pass cap keeps it near 4.
    assert _best_normalize_seconds(nested + unclosed) < 20 * _best_normalize_seconds(
        unclosed
    )


def test_downgraded_finding_asks_about_the_open_alternative():
    classification = {
        "class": "inferable",
        "resolution": "round half up",
        "rationale": "Banks round half up",
    }
    alternative = {"text": "round down", "ruled_out_by": None}

    verdict = _check(_predictable(classification, alternative), S1=REFUNDS)

    downgraded = verdict.finding["classification"]
    assert set(downgraded) == {"class", "question", "recommended_answer"}
    assert downgraded["recommended_answer"] == "round half up"
    assert '"round down"' in downgraded["question"]
    assert "Banks round half up" in downgraded["question"]


def test_downgrading_twice_changes_nothing_more():
    alternative = _ruled_out("rounded to the nearest dollar")
    first = _check(_predictable(_inferable(), alternative), S1=REFUNDS).finding

    second = _check(first, S1=REFUNDS).finding

    assert second == first


def test_conflict_with_an_inferable_class_needs_no_alternative_proof():
    finding = _finding(
        "conflict",
        citations=[_cite("S1", "Refunds are rounded"), _cite("S1", "nearest cent")],
        suggested_rewrite=_rewrite(target="rounded", text="rounded half up"),
        classification=_inferable(),
        alternative={"text": "round down", "ruled_out_by": None},
    )

    verdict = _check(finding, S1=REFUNDS)

    assert verdict.finding["classification"]["class"] == "inferable"
    assert "alternative" not in verdict.finding


# --- repo citations ------------------------------------------------------------


def _fake_repo(files: dict[str, str]):
    """A repo reader over path -> text; any other path is not found."""

    def read(path):
        if path in files:
            return RepoRead(files[path], None)
        return RepoRead(None, f"repo file not found: {path}")

    return read


IDS_PY = "def new_id():\n    return uuid4().hex\n"
REPO = {"src/ids.py": IDS_PY, "src/db.py": "id INTEGER"}


def _repo_cite(path: str, quote: str, line: int | None = 3) -> dict:
    cite = {"path": path, "quote": quote}
    if line is not None:
        cite["line"] = line
    return cite


def test_a_repo_quote_resolves_to_a_span_named_for_its_file():
    resolution = fs.resolve_citation(
        _repo_cite("src/ids.py", "return uuid4().hex"), _sources(), _fake_repo(REPO)
    )

    assert resolution.error is None
    assert resolution.span == fs.Span("repo:src/ids.py", 14, 32)
    assert resolution.span.is_repo


def test_a_source_span_is_not_a_repo_span():
    resolution = fs.resolve_citation(_cite("S1", "within"), _sources(S1=ORDERS))

    assert not resolution.span.is_repo


def test_a_repo_quote_that_the_file_lacks_names_the_cited_path():
    resolution = fs.resolve_citation(
        _repo_cite("src/ids.py", "return 42"), _sources(), _fake_repo(REPO)
    )

    assert resolution.error == "citation not found in src/ids.py"


def test_a_repo_citation_passes_the_readers_reason_through():
    resolution = fs.resolve_citation(
        _repo_cite("src/missing.py", "x"), _sources(), _fake_repo(REPO)
    )

    assert resolution.error == "repo file not found: src/missing.py"


def test_a_repo_citation_without_a_reader_is_refused():
    resolution = fs.resolve_citation(_repo_cite("src/ids.py", "x"), _sources())

    assert resolution.error == "repo citations are not available"


def test_a_citation_naming_both_a_source_and_a_path_is_refused():
    both = {"source": "S1", "path": "src/ids.py", "quote": "x"}

    resolution = fs.resolve_citation(both, _sources(S1="x"), _fake_repo(REPO))

    assert resolution.error == "citation names both a source and a repo path"


def test_a_repo_quote_is_matched_after_normalization_and_may_be_non_ascii():
    reader = _fake_repo({"docs/naïve.md": "Le café   “ouvert”\nà 9h"})

    resolution = fs.resolve_citation(
        _repo_cite("docs/naïve.md", 'café "ouvert" à 9h'), _sources(), reader
    )

    assert resolution.error is None


def test_an_empty_repo_quote_is_refused():
    resolution = fs.resolve_citation(
        _repo_cite("src/ids.py", " \u00a0 "), {}, _fake_repo(REPO)
    )

    assert resolution.error == "empty citation"


def test_a_finding_keeps_repo_citations_with_only_their_schema_fields():
    finding = _finding(
        "conflict",
        citations=[
            _cite("S1", "within 2 days"),
            {**_repo_cite("src/ids.py", "return uuid4().hex"), "extra": "x"},
        ],
    )

    verdict = fs.check_finding(finding, _sources(S1=ORDERS), _fake_repo(REPO))

    assert verdict.reason is None
    assert verdict.finding["citations"] == [
        _cite("S1", "within 2 days"),
        _repo_cite("src/ids.py", "return uuid4().hex"),
    ]
    assert [span.source for span in verdict.spans] == ["S1", "repo:src/ids.py"]


@pytest.mark.parametrize("line", ["3", True, None])
def test_a_line_that_is_not_a_number_is_dropped_from_the_accepted_citation(line):
    cite = {"path": "src/ids.py", "quote": "return uuid4().hex", "line": line}

    verdict = fs.check_finding(
        _finding(citations=[cite]), _sources(S1=ORDERS), _fake_repo(REPO)
    )

    assert verdict.finding["citations"] == [
        {"path": "src/ids.py", "quote": "return uuid4().hex"}
    ]


@pytest.mark.parametrize(
    ("citations", "reason"),
    [
        (
            [_cite("S1", "IDs are integers"), _repo_cite("src/ids.py", "uuid4")],
            None,
        ),
        (
            [
                _cite("S1", "IDs are integers"),
                _repo_cite("src/ids.py", "uuid4"),
                _repo_cite("src/db.py", "INTEGER"),
            ],
            None,
        ),
        (
            [_repo_cite("src/ids.py", "uuid4"), _repo_cite("src/db.py", "INTEGER")],
            "conflict needs an input citation",
        ),
        (
            [_repo_cite("src/ids.py", "uuid4"), _repo_cite("src/ids.py", "uuid4")],
            "conflict needs two distinct citations",
        ),
        (
            [_cite("S1", "IDs are integers"), _cite("S1", "IDs are integers")],
            "conflict needs two distinct citations",
        ),
    ],
)
def test_a_conflict_needs_two_distinct_citations_and_at_least_one_from_an_input(
    citations, reason
):
    verdict = fs.check_finding(
        _finding(
            "conflict",
            citations=citations,
            suggested_rewrite=_rewrite(target="IDs are integers"),
        ),
        _sources(S1="IDs are integers"),
        _fake_repo(REPO),
    )

    assert verdict.reason == reason


def test_a_non_conflict_may_cite_only_repo_files():
    verdict = fs.check_finding(
        _finding("gap", citations=[_repo_cite("src/ids.py", "uuid4")]),
        _sources(S1=ORDERS),
        _fake_repo(REPO),
    )

    assert verdict.reason is None


def test_a_repo_citation_can_rule_out_an_alternative():
    ruled_out_by = _repo_cite("src/ids.py", "uuid4().hex")
    finding = _finding(
        "ambiguity",
        alternative={"text": "integer ids", "ruled_out_by": ruled_out_by},
        classification=_inferable(),
    )

    verdict = fs.check_finding(finding, _sources(S1=ORDERS), _fake_repo(REPO))

    assert verdict.finding["classification"]["class"] == "inferable"
    assert verdict.finding["alternative"]["ruled_out_by"] == ruled_out_by


def test_a_repo_ruled_out_quote_the_file_lacks_downgrades_the_class():
    finding = _finding(
        "ambiguity",
        alternative={
            "text": "integer ids",
            "ruled_out_by": _repo_cite("src/ids.py", "return 42"),
        },
        classification=_inferable(),
    )

    verdict = fs.check_finding(finding, _sources(S1=ORDERS), _fake_repo(REPO))

    assert verdict.finding["classification"]["class"] == "requires-stakeholder-input"
    assert verdict.finding["alternative"]["ruled_out_by"] is None
    assert verdict.finding["notes"] == ["ruled-out quote not found in src/ids.py"]


# --- overlap groups ------------------------------------------------------------

PAYMENT = "Orders ship within 2 days of payment"


def _raised(
    finding_id: str, category: str, panelist: str, quote: str, source: str = "S1"
):
    """A checked finding with its spans, as `overlap_groups` takes it."""
    sources = _sources(S1=PAYMENT, S2="Orders ship within 2 days")
    finding = _finding(
        category,
        id=finding_id,
        raised_by=[panelist],
        citations=[_cite(source, quote)],
        suggested_rewrite=_rewrite(source=source, target=quote),
    )
    verdict = fs.check_finding(finding, sources)
    assert verdict.reason is None
    return verdict.finding, verdict.spans


ACCEPTANCE = "plan-review-acceptance"
STRATEGIC = "plan-review-strategic"


@pytest.mark.parametrize(
    ("first", "second", "groups"),
    [
        (
            ("ambiguity", ACCEPTANCE, "within 2 days", "S1"),
            ("ambiguity", STRATEGIC, "ship within 2", "S1"),
            [["F1", "F2"]],
        ),
        (
            ("ambiguity", ACCEPTANCE, "within 2 days", "S1"),
            ("gap", STRATEGIC, "ship within 2", "S1"),
            [],
        ),
        (
            ("ambiguity", ACCEPTANCE, "within 2 days", "S1"),
            ("ambiguity", STRATEGIC, "of payment", "S1"),
            [],
        ),
        (
            ("ambiguity", ACCEPTANCE, "within 2 days", "S1"),
            ("ambiguity", STRATEGIC, "within 2 days", "S2"),
            [],
        ),
        (
            ("ambiguity", ACCEPTANCE, "within 2 days", "S1"),
            ("ambiguity", ACCEPTANCE, "ship within 2", "S1"),
            [],
        ),
        (
            ("gap", "gherkin-quality-critic-1", "within 2 days", "S1"),
            ("gap", "gherkin-quality-critic-2", "ship within 2", "S1"),
            [["F1", "F2"]],
        ),
        (
            ("ambiguity", ACCEPTANCE, "ship within", "S1"),
            ("ambiguity", STRATEGIC, "within 2", "S1"),
            [["F1", "F2"]],
        ),
        (
            ("ambiguity", ACCEPTANCE, "ship within", "S1"),
            ("ambiguity", STRATEGIC, "2 days", "S1"),
            [],
        ),
    ],
)
def test_only_same_category_findings_from_different_panelists_overlapping_in_one_source_group(
    first, second, groups
):
    members = [
        _raised("F1", first[0], first[1], first[2], first[3]),
        _raised("F2", second[0], second[1], second[2], second[3]),
    ]

    assert fs.overlap_groups(members) == groups


def test_a_chain_of_overlaps_is_one_group_though_its_ends_do_not_overlap():
    members = [
        _raised("F10", "ambiguity", "plan-review-design", "of payment"),
        _raised("F2", "ambiguity", ACCEPTANCE, "ship within 2 days of"),
        _raised("F3", "ambiguity", STRATEGIC, "Orders ship within"),
    ]

    assert fs.overlap_groups(members) == [["F2", "F3", "F10"]]


def test_two_separate_overlaps_make_two_groups_ordered_by_their_first_id():
    members = [
        _raised("F1", "ambiguity", ACCEPTANCE, "within 2 days"),
        _raised("F2", "gap", ACCEPTANCE, "of payment"),
        _raised("F3", "ambiguity", STRATEGIC, "ship within 2"),
        _raised("F4", "gap", STRATEGIC, "payment"),
    ]

    assert fs.overlap_groups(members) == [["F1", "F3"], ["F2", "F4"]]


def test_a_finding_overlapping_nothing_is_in_no_group():
    members = [_raised("F1", "gap", ACCEPTANCE, "within 2 days")]

    assert fs.overlap_groups(members) == []


def test_a_finding_with_no_spans_joins_no_group():
    finding, _ = _raised("F1", "gap", ACCEPTANCE, "within 2 days")
    other, spans = _raised("F2", "gap", STRATEGIC, "within 2 days")

    assert fs.overlap_groups([(finding, ()), (other, spans)]) == []


def test_a_finding_that_overlaps_two_unrelated_findings_joins_them_all():
    members = [
        _raised("F1", "ambiguity", ACCEPTANCE, "Orders ship within"),
        _raised("F2", "ambiguity", STRATEGIC, "of payment"),
        _raised("F3", "ambiguity", "plan-review-design", "ship within 2 days of"),
    ]

    assert fs.overlap_groups(members) == [["F1", "F2", "F3"]]


def test_normalizing_without_markdown_keeps_markers_and_still_folds_typography():
    text = "ship **within\n 2 “days”** and `x` _y_"

    assert fs.normalize(text, markdown=False) == 'ship **within 2 "days"** and `x` _y_'


def test_a_repo_quote_is_matched_with_its_markdown_markers_as_written():
    reader = _fake_repo({"README.md": "Use **bold** and `code`; call f(**kwargs)."})

    for quote in ("**bold** and `code`", "f(**kwargs)", "bold", "code"):
        resolution = fs.resolve_citation(
            _repo_cite("README.md", quote), _sources(), reader
        )
        assert resolution.error is None, quote


def test_a_repo_file_of_unclosed_markers_resolves_in_bounded_time():
    adversarial = "**x " * (1 << 18)
    reader = _fake_repo({"data/noise.txt": adversarial})

    started = time.perf_counter()
    resolution = fs.resolve_citation(
        _repo_cite("data/noise.txt", "x **x"), _sources(), reader
    )
    elapsed = time.perf_counter() - started

    assert resolution.error is None
    assert elapsed < 5
