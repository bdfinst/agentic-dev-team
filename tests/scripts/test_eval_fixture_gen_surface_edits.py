"""The edits and the site table behind the security-review and doc-review seeds.

Each test builds a tiny tree or table, so a failure names the rule that broke and
not a seed that happened to exercise it.
"""

from __future__ import annotations

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from eval_fixture_gen_lib.core import MutationError
from eval_fixture_gen_lib.mutations_code import surface
from eval_fixture_gen_lib.mutations_code.surface import (
    Defect,
    PlantEdit,
    RenameLocal,
    Site,
    defect_targets,
    parse_sites,
)

PATH = "mod.py"
LENS = surface.DOC
DEFECT = Defect("doc-test", LENS, "a test defect", "alpha|beta", ("error",), "Detect")


def apply(edit, text: str) -> str:
    tree = {PATH: text, "other.txt": "untouched\n"}
    edit.apply(tree)
    assert tree["other.txt"] == "untouched\n"
    return tree[PATH]


def test_a_plant_edit_replaces_its_one_occurrence():
    assert apply(PlantEdit(PATH, "b = 2", "b = 3"), "a = 1\nb = 2\nc = 3\n") == (
        "a = 1\nb = 3\nc = 3\n"
    )


@pytest.mark.parametrize(
    ("text", "found"), [("a = 1\n", 0), ("b = 2\nb = 2\n", 2)], ids=["absent", "twice"]
)
def test_a_plant_edit_refuses_a_site_that_is_not_there_exactly_once(text, found):
    with pytest.raises(MutationError, match=f"found {found}"):
        apply(PlantEdit(PATH, "b = 2", "b = 3"), text)


def test_a_plant_edit_refuses_a_mutant_that_differs_in_two_hunks():
    edit = PlantEdit(PATH, "x = 1\nsame\ny = 2", "x = 9\nsame\ny = 8")

    with pytest.raises(MutationError, match="2 hunks"):
        apply(edit, "x = 1\nsame\ny = 2\n")


LOCAL = """\
def total(items, rows):
    rows = [row for row in items]
    note = "rows"
    print(rows, note, items.rows, dict(rows=rows))
    return rows


def other():
    rows = 1
    return rows
"""


def test_a_local_rename_changes_only_names_inside_its_function():
    renamed = apply(RenameLocal(PATH, "other", "rows", "found"), LOCAL)

    assert renamed == LOCAL.replace(
        "    rows = 1\n    return rows\n", "    found = 1\n    return found\n"
    )


def test_a_local_rename_leaves_a_string_an_attribute_and_a_keyword_alone():
    source = (
        "def f(items):\n"
        "    rows = items\n"
        '    label = "rows"\n'
        "    return rows, items.rows, dict(rows=label)\n"
    )

    renamed = apply(RenameLocal(PATH, "f", "rows", "found"), source)

    assert renamed == (
        "def f(items):\n"
        "    found = items\n"
        '    label = "rows"\n'
        "    return found, items.rows, dict(rows=label)\n"
    )


@pytest.mark.parametrize(
    ("function", "old", "new", "reason"),
    [
        ("total", "items", "found", "not a plain local"),
        ("total", "missing", "found", "not a plain local"),
        ("other", "rows", "items", "already occurs"),
        ("nope", "rows", "found", "0 functions"),
    ],
)
def test_a_local_rename_refuses_what_is_not_a_plain_local(function, old, new, reason):
    with pytest.raises(MutationError, match=reason):
        apply(RenameLocal(PATH, function, old, new), LOCAL)


def test_a_local_rename_refuses_a_name_used_inside_an_f_string():
    source = 'def f():\n    rows = 1\n    return f"{rows} rows"\n'

    with pytest.raises(MutationError, match="f-string"):
        apply(RenameLocal(PATH, "f", "rows", "found"), source)


TABLE = r'''
## lv-doc-demo mod.py README.md
@ doc-wrong-return Returns: int => Returns: str
@ doc-wrong-raises
- raises A
-     raises B
+ raises C
@ doc-phantom-param [lines]
-     drop me
-     and me
@ doc-wrong-default x => y
! the doc is not unambiguously wrong
@ rename f old new
@ reword """Old.""" => """New."""
'''


def test_a_site_table_reads_fragments_blocks_whole_lines_blocked_sites_and_clean_kinds():
    (spec,) = parse_sites(TABLE)

    assert (spec.stem, spec.code, spec.readme) == ("lv-doc-demo", "mod.py", "README.md")
    assert spec.sites["doc-wrong-return"] == [Site("Returns: int", "Returns: str")]
    assert spec.sites["doc-wrong-raises"] == [
        Site("raises A\n    raises B", "raises C")
    ]
    assert spec.sites["doc-phantom-param"] == [Site("    drop me\n    and me\n", "")]
    assert spec.sites["doc-wrong-default"] == [
        Site("x", "y", "the doc is not unambiguously wrong")
    ]
    assert spec.rename == ("f", "old", "new")
    assert spec.reword == Site('"""Old."""', '"""New."""')


@pytest.mark.parametrize(
    "table",
    ["## s a.py\nnot a site line", "@ doc-wrong-return a => b"],
    ids=["unreadable-line", "site-before-seed"],
)
def test_a_malformed_site_table_is_refused(table):
    with pytest.raises(ValueError, match=r"unreadable|before any"):
        parse_sites(table)


def test_a_site_whose_text_left_the_seed_is_blocked_with_the_count_it_found():
    text = "one\ntwo\ntwo\n"

    gone, twice = defect_targets(
        DEFECT, PATH, text, [Site("three", "3"), Site("two", "2")]
    )

    assert "0 occurrences" in gone.blocked
    assert "2 occurrences" in twice.blocked


def test_a_finding_id_names_the_first_changed_line_not_the_kept_lines_before_it():
    text = "head\nkept\nold\ntail\n"

    (target,) = defect_targets(DEFECT, PATH, text, [Site("kept\nold", "kept\ntail")])

    assert target.finding_id == "doc-test-mod-line-3"


def test_two_sites_of_one_kind_on_a_line_get_distinct_ids():
    text = "a b\n"

    first, second = defect_targets(DEFECT, PATH, text, [Site("a", "x"), Site("b", "y")])

    assert (first.finding_id, second.finding_id) == (
        "doc-test-mod-line-1-1",
        "doc-test-mod-line-1-2",
    )
