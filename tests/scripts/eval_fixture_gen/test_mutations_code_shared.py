"""The plumbing every code-defect family shares: finding ids, targets and edits.

Each test builds the smallest input that shows one rule, so a failure names the
rule that broke and not a seed that happened to exercise it.
"""

from __future__ import annotations

from eval_fixture_gen_lib.mutations_code._edit import finding_ids, make_target


def test_one_path_serves_every_line_and_a_shared_line_gains_its_place():
    assert finding_ids("kind", "pkg/x.py", [1, 2, 2]) == [
        "kind-x-line-1",
        "kind-x-line-2-1",
        "kind-x-line-2-2",
    ]


def test_two_files_that_share_a_stem_and_a_line_get_distinct_ids():
    ids = finding_ids("kind", ["a/x.py", "b/x.py", "a/y.py"], [3, 3, 3])

    assert ids == ["kind-x-line-3-1", "kind-x-line-3-2", "kind-y-line-3"]


LABEL = {
    "keywords": ("alpha",),
    "severities": ("error",),
    "fields": ("issues",),
    "provenance": "Contract: agents/x.md § Detect.",
}


def test_a_planted_target_carries_its_whole_label():
    target = make_target("plant", ("edit",), finding_id="kind-x-line-1", **LABEL)

    assert target.edits == ("edit",)
    assert target.finding_id == "kind-x-line-1"
    assert target.keywords == ("alpha",)
    assert target.match == {
        "fields": ["issues"],
        "severityAnyOf": ["error"],
        "textFields": ["message", "suggestedFix"],
    }
    assert target.provenance == "Contract: agents/x.md § Detect."


def test_a_clean_target_keeps_its_edits_and_none_of_the_label():
    target = make_target("clean", ("edit",), **LABEL)

    assert target.edits == ("edit",)
    assert (target.finding_id, target.keywords, target.match, target.provenance) == (
        None,
        (),
        {},
        "",
    )


def test_a_blocked_target_keeps_its_reason_and_neither_edits_nor_label():
    target = make_target(
        "blocked", ("edit",), blocked="why", finding_id="kind-1", **LABEL
    )

    assert target.blocked == "why"
    assert target.edits == ()
    assert (target.finding_id, target.keywords, target.match, target.provenance) == (
        None,
        (),
        {},
        "",
    )
