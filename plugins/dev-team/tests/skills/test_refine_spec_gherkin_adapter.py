"""Tests for skills/refine-spec/scripts/gherkin_adapter.py.

Covers how a `gherkin-quality-critic`'s native `gaps` and `balance_issues` become
`gap` findings that cite a scenario title and await completion, which source a
title is cited from, and which native outputs the adapter recognizes.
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
import gherkin_adapter as ga

NOT_FOUND = "scenario title not found in any source"


def _sources(**texts: str) -> dict[str, str]:
    return fs.normalize_sources(texts)


def _item(title, rationale="Missing failure path", feature="specs/pay.feature"):
    return {"feature_file": feature, "title": title, "rationale": rationale}


def _native(gaps=(), balance_issues=()) -> dict:
    return {
        "reviewer": "gherkin-quality-critic",
        "gaps": list(gaps),
        "balance_issues": list(balance_issues),
        "summary": "Two concerns.",
    }


TRANSFER = "Scenario: Transfer succeeds"


def test_a_gap_and_a_balance_issue_become_two_gap_findings_awaiting_completion():
    adapted = ga.adapt(
        _native([_item("Transfer succeeds")], [_item("Transfer succeeds")]),
        _sources(S1=TRANSFER),
    )

    assert adapted.rejected == []
    assert (
        adapted.findings
        == [
            {
                "category": "gap",
                "citations": [{"source": "S1", "quote": "Transfer succeeds"}],
                "needs_completion": True,
                **fs.empty_content(),
            }
        ]
        * 2
    )


def test_every_content_field_is_empty_and_needs_completion_is_set():
    (finding,) = ga.adapt(
        _native([_item("Transfer succeeds")]), _sources(S1=TRANSFER)
    ).findings

    assert finding["needs_completion"] is True
    assert finding["issue"] == finding["consequence"] == ""
    assert finding["alternative"] == finding["classification"] == {}
    assert finding["suggested_rewrite"] == {}
    assert set(finding) == {
        "category",
        "citations",
        "needs_completion",
        *fs.CONTENT_FIELDS,
    }


def test_findings_keep_the_critics_order_gaps_before_balance_issues():
    sources = _sources(S1="Scenario: A\nScenario: B\nScenario: C\nScenario: D")

    adapted = ga.adapt(
        _native([_item("C"), _item("A")], [_item("D"), _item("B")]), sources
    )

    assert [f["citations"][0]["quote"] for f in adapted.findings] == [
        "C",
        "A",
        "D",
        "B",
    ]


@pytest.mark.parametrize(
    ("s1", "s2", "cited"),
    [
        ("Scenario: Transfer succeeds", "Scenario: Refund", "S1"),
        ("Scenario: Refund", "Scenario: Transfer succeeds", "S2"),
        ("Scenario: Transfer succeeds", "Scenario: Transfer succeeds", "S1"),
        ("Scenario: Refund", "Scenario: Refund fails", None),
        ("Scenario: transfer succeeds", "Scenario: TRANSFER SUCCEEDS", None),
    ],
)
def test_a_title_is_cited_from_the_first_source_that_holds_it(s1, s2, cited):
    adapted = ga.adapt(_native([_item("Transfer succeeds")]), _sources(S1=s1, S2=s2))

    if cited is None:
        assert adapted.findings == []
        assert [reason for _, reason in adapted.rejected] == [NOT_FOUND]
    else:
        (finding,) = adapted.findings
        assert finding["citations"] == [{"source": cited, "quote": "Transfer succeeds"}]
        assert adapted.rejected == []


def test_a_title_in_no_source_is_rejected_with_its_rationale_and_title_for_the_report():
    adapted = ga.adapt(
        _native([_item("Nowhere", rationale="No refund path")]), _sources(S1=TRANSFER)
    )

    ((raw, reason),) = adapted.rejected
    assert reason == NOT_FOUND
    assert fs.rejected_entry(raw, reason, ["gherkin-quality-critic-1"]) == {
        "raised_by": ["gherkin-quality-critic-1"],
        "reason": NOT_FOUND,
        "issue": "No refund path",
        "quotes": ["Nowhere"],
    }


def test_a_title_is_matched_after_normalization_and_may_be_non_ascii():
    sources = _sources(S1="Scenario:   Virement  “réussi”  café")

    (finding,) = ga.adapt(_native([_item('Virement "réussi" café')]), sources).findings

    assert finding["citations"][0]["source"] == "S1"


@pytest.mark.parametrize("title", [None, "", "   ", 3, ["Transfer succeeds"]])
def test_an_item_without_a_usable_title_is_rejected(title):
    adapted = ga.adapt(_native([_item(title)]), _sources(S1=TRANSFER))

    assert adapted.findings == []
    assert [reason for _, reason in adapted.rejected] == [NOT_FOUND]


@pytest.mark.parametrize("item", [None, "Transfer succeeds", ["x"], 3])
def test_an_item_that_is_not_an_object_is_rejected_not_raised(item):
    adapted = ga.adapt(_native([item]), _sources(S1=TRANSFER))

    assert adapted.findings == []
    assert [reason for _, reason in adapted.rejected] == [
        "gherkin finding must be a JSON object"
    ]


def test_one_unusable_item_does_not_drop_the_others():
    adapted = ga.adapt(
        _native([_item("Nowhere"), _item("Transfer succeeds")]), _sources(S1=TRANSFER)
    )

    assert len(adapted.findings) == 1
    assert len(adapted.rejected) == 1


def test_empty_arrays_adapt_to_nothing():
    adapted = ga.adapt(_native(), _sources(S1=TRANSFER))

    assert adapted == ga.Adapted([], [])


@pytest.mark.parametrize(
    ("output", "native"),
    [
        ({"gaps": [], "balance_issues": []}, True),
        ({"gaps": []}, True),
        ({"balance_issues": []}, True),
        ({"gaps": [], "findings": []}, False),
        ({"gaps": "none", "balance_issues": []}, False),
        ({"gaps": [], "balance_issues": {}}, False),
        ({"findings": []}, False),
        ({"skipped": True, "reason": "x"}, False),
        ({}, False),
        ([], False),
        (None, False),
        ("gaps", False),
    ],
)
def test_a_native_output_has_a_gaps_or_balance_issues_list_and_no_other_shape(
    output, native
):
    assert ga.is_native_output(output) is native
