"""The plumbing every code-defect family shares: finding ids, targets and edits.

Each test builds the smallest input that shows one rule, so a failure names the
rule that broke and not a seed that happened to exercise it.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

import pytest
from eval_fixture_gen_lib.core import MutationError
from eval_fixture_gen_lib.mutations_code import _sites
from eval_fixture_gen_lib.mutations_code._edit import (
    ExactReplace,
    OperatorSwap,
    finding_ids,
    make_target,
    mutant_hazard,
    splice_site,
)
from eval_fixture_gen_lib.mutations_code._sites import (
    fstring_interior,
    line_of,
    parse_or_none,
    statement_blocks,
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
    line: int = 1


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


def test_splice_site_refuses_a_site_that_moved_since_its_target_was_built():
    sites = [FakeSite(10, 11, "9", line=2)]

    assert (
        splice_site(PATH, SEED, sites, 1, "edit needs site", expect=(2, "2"))
        == "a = 1\nb = 9\nc = 3\n"
    )
    with pytest.raises(
        MutationError, match="moved: expected '2' at line 3, found '2' at line 2"
    ):
        splice_site(PATH, SEED, sites, 1, "edit needs site", expect=(3, "2"))
    with pytest.raises(MutationError, match="moved: expected '5' at line 2, found '2'"):
        splice_site(PATH, SEED, sites, 1, "edit needs site", expect=(2, "5"))


def test_an_operator_swap_refuses_a_tree_where_its_comparison_moved():
    swap = OperatorSwap(PATH, 1, ast.Lt, "<=", 1, "<")
    tree = {PATH: "\nif a < b:\n    pass\n"}

    with pytest.raises(MutationError, match="moved"):
        swap.apply(tree)

    assert tree == {PATH: "\nif a < b:\n    pass\n"}


def test_a_mutant_that_does_not_parse_is_a_hazard_but_a_seed_that_does_not_is_not():
    assert "does not parse" in mutant_hazard("x = 1\n", "x = (\n")
    assert mutant_hazard("x = (\n", "x = (\n") is None
    assert mutant_hazard("x = 1\n", "x = 2\n") is None


def test_splice_site_refuses_two_hunks_unless_the_caller_opts_out():
    two_hunks = FakeSite(0, len(SEED), "x = 1\nb = 2\ny = 3\n")

    with pytest.raises(MutationError, match="2 hunks"):
        splice_site(PATH, SEED, [two_hunks], 1, "edit needs site")
    assert splice_site(
        PATH, SEED, [two_hunks], 1, "edit needs site", one_hunk=False
    ) == ("x = 1\nb = 2\ny = 3\n")


@pytest.mark.parametrize("text", ["def broken(:\n", "x = 1\x00\n"])
def test_text_that_does_not_parse_has_no_tree(text: str):
    assert parse_or_none(text) is None


@pytest.mark.parametrize("error", [RecursionError, ValueError])
def test_text_the_parser_cannot_take_has_no_tree(
    monkeypatch: pytest.MonkeyPatch, error: type[Exception]
):
    """A null byte raises ValueError before Python 3.12, and deep nesting RecursionError."""

    def refuse(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(_sites.ast, "parse", refuse)

    assert parse_or_none("x = 1\n") is None


def test_parseable_text_has_its_tree():
    assert ast.dump(parse_or_none("x = 1\n")) == ast.dump(ast.parse("x = 1\n"))


def names_in(tree: ast.AST, ids: set[int]) -> set[str]:
    return {
        node.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and id(node) in ids
    }


def test_the_f_string_interior_holds_what_is_inside_even_a_nested_f_string():
    tree = ast.parse("out = f\"{inner < 3} {f'{deep}'}\"\nafter = outside\n")

    interior = fstring_interior(tree)

    assert names_in(tree, interior) == {"inner", "deep"}
    outer = next(node for node in ast.walk(tree) if isinstance(node, ast.JoinedStr))
    assert id(outer) not in interior


FUNCTION = ast.parse(
    "def f():\n"
    "    if a:\n"
    "        x = 1\n"
    "    else:\n"
    "        y = 2\n"
    "    try:\n"
    "        z = 3\n"
    "    finally:\n"
    "        w = 4\n"
).body[0]


def first_lines(blocks) -> list[int]:
    return sorted(block[0].lineno for block in blocks)


def test_statement_blocks_walks_the_body_the_else_and_the_finally_by_default():
    assert first_lines(statement_blocks(FUNCTION)) == [2, 3, 5, 7, 9]


def test_statement_blocks_walks_only_the_fields_it_is_asked_for():
    assert first_lines(statement_blocks(FUNCTION, ("body", "finalbody"))) == [
        2,
        3,
        7,
        9,
    ]


def test_line_of_counts_from_one_and_falls_back_to_the_first_line():
    text = "a = 1\nb = 2\nc = 3\n"

    assert line_of(text, "c = 3") == 3
    assert line_of(text, "missing") == 1
