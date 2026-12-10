"""The plumbing every code-defect family shares: finding ids, targets and edits.

Each test builds the smallest input that shows one rule, so a failure names the
rule that broke and not a seed that happened to exercise it.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from eval_fixture_gen_lib.core import MutationError
from eval_fixture_gen_lib.mutations_code._edit import (
    ExactReplace,
    finding_ids,
    make_target,
    splice_site,
)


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


PATH = "mod.py"


def apply(edit, text: str) -> str:
    tree = {PATH: text, "other.txt": "untouched\n"}
    edit.apply(tree)
    assert tree["other.txt"] == "untouched\n"
    return tree[PATH]


def test_an_exact_replace_changes_its_one_occurrence():
    assert apply(ExactReplace(PATH, "b = 2", "b = 3"), "a = 1\nb = 2\nc = 3\n") == (
        "a = 1\nb = 3\nc = 3\n"
    )


@pytest.mark.parametrize(
    ("text", "found"), [("a = 1\n", 0), ("b = 2\nb = 2\n", 2)], ids=["absent", "twice"]
)
def test_an_exact_replace_refuses_a_text_that_is_not_there_exactly_once(text, found):
    with pytest.raises(MutationError, match=f"found {found}"):
        apply(ExactReplace(PATH, "b = 2", "b = 3"), text)


def test_an_exact_replace_refuses_a_mutant_that_differs_in_two_hunks():
    edit = ExactReplace(PATH, "x = 1\nsame\ny = 2", "x = 9\nsame\ny = 8")

    with pytest.raises(MutationError, match="2 hunks"):
        apply(edit, "x = 1\nsame\ny = 2\n")


@dataclass(frozen=True)
class FakeSite:
    start: int
    end: int
    replacement: str = ""
    blocked: str | None = None


SEED = "a = 1\nb = 2\nc = 3\n"


def test_splice_site_replaces_the_chosen_site_and_nothing_else():
    sites = [FakeSite(4, 5, "9"), FakeSite(10, 11, "8")]

    assert (
        splice_site(PATH, SEED, sites, 2, "edit needs site") == "a = 1\nb = 8\nc = 3\n"
    )


def test_splice_site_prefers_a_replacement_the_caller_gives():
    assert splice_site(
        PATH, SEED, [FakeSite(4, 5)], 1, "edit needs site", replacement="7"
    ) == ("a = 7\nb = 2\nc = 3\n")


@pytest.mark.parametrize("index", [0, 3])
def test_splice_site_refuses_an_index_with_no_site_and_counts_the_sites(index):
    with pytest.raises(
        MutationError, match=rf"mod.py: edit needs site {index}, found 2 site"
    ):
        splice_site(
            PATH, SEED, [FakeSite(4, 5), FakeSite(10, 11)], index, "edit needs site"
        )


def test_splice_site_refuses_a_blocked_site_with_its_reason():
    sites = [FakeSite(4, 5, "9", blocked="the line is the only one of its block")]

    with pytest.raises(MutationError, match="only one of its block"):
        splice_site(PATH, SEED, sites, 1, "edit needs site")


def test_splice_site_refuses_two_hunks_unless_the_caller_opts_out():
    two_hunks = FakeSite(0, len(SEED), "x = 1\nb = 2\ny = 3\n")

    with pytest.raises(MutationError, match="2 hunks"):
        splice_site(PATH, SEED, [two_hunks], 1, "edit needs site")
    assert splice_site(
        PATH, SEED, [two_hunks], 1, "edit needs site", one_hunk=False
    ) == ("x = 1\nb = 2\ny = 3\n")
