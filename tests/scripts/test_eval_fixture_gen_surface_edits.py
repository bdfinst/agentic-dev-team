"""The edits and the site table behind the security-review and doc-review seeds.

Each test builds a tiny tree or table, so a failure names the rule that broke and
not a seed that happened to exercise it.
"""

from __future__ import annotations

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from eval_fixture_gen_lib.core import MutationError
from eval_fixture_gen_lib.mutations_code import surface
from eval_fixture_gen_lib.mutations_code._site_table import TableSite
from eval_fixture_gen_lib.mutations_code._targets import Defect
from eval_fixture_gen_lib.mutations_code.surface import (
    RenameLocal,
    defect_targets,
    parse_surface_sites,
)

PATH = "mod.py"
LENS = surface.DOC
DEFECT = Defect("doc-test", LENS, "a test defect", "alpha|beta", ("error",), "Detect")


def apply(edit, text: str) -> str:
    tree = {PATH: text, "other.txt": "untouched\n"}
    edit.apply(tree)
    assert tree["other.txt"] == "untouched\n"
    return tree[PATH]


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


@pytest.mark.parametrize(
    ("source", "reason"),
    [
        pytest.param(
            "def f():\n    global rows\n    rows = 1\n    return rows\n",
            "not a plain local",
            id="a-global-name",
        ),
        pytest.param(
            "def f():\n    rows = 0\n\n    def g():\n        nonlocal rows\n"
            "        rows = 1\n\n    return g, rows\n",
            "not a plain local",
            id="a-nonlocal-name",
        ),
        pytest.param(
            "def f():\n    rows = 1\n    return rows\n\n\n"
            "class A:\n    def f(self):\n        rows = 2\n        return rows\n",
            "found 2 functions",
            id="two-functions-of-the-same-name",
        ),
        pytest.param(
            "def f():\n    rows = 1\n\n    def g(rows):\n        return rows\n\n"
            "    return g(rows)\n",
            "nested function or lambda binds",
            id="a-nested-function-parameter",
        ),
        pytest.param(
            "def f():\n    rows = 1\n    g = lambda rows: rows\n    return g(rows)\n",
            "nested function or lambda binds",
            id="a-lambda-parameter",
        ),
        pytest.param(
            "def f():\n    rows = 1\n\n    def g():\n        rows = 2\n"
            "        return rows\n\n    return g(), rows\n",
            "nested function or lambda binds",
            id="a-nested-function-local",
        ),
        pytest.param(
            "def f(:\n    rows = 1\n",
            "does not parse",
            id="a-file-that-does-not-parse",
        ),
    ],
)
def test_a_local_rename_refuses_a_name_it_cannot_prove_local_and_leaves_the_file(
    source: str, reason: str
):
    tree = {PATH: source}

    with pytest.raises(MutationError, match=reason):
        RenameLocal(PATH, "f", "rows", "found").apply(tree)

    assert tree == {PATH: source}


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
    (spec,) = parse_surface_sites(TABLE)

    assert (spec.stem, spec.code, spec.readme) == ("lv-doc-demo", "mod.py", "README.md")
    assert spec.sites["doc-wrong-return"] == [TableSite("Returns: int", "Returns: str")]
    assert spec.sites["doc-wrong-raises"] == [
        TableSite("raises A\n    raises B", "raises C")
    ]
    assert spec.sites["doc-phantom-param"] == [
        TableSite("    drop me\n    and me\n", "")
    ]
    assert spec.sites["doc-wrong-default"] == [
        TableSite("x", "y", "the doc is not unambiguously wrong")
    ]
    assert spec.rename == ("f", "old", "new")
    assert spec.reword == TableSite('"""Old."""', '"""New."""')


@pytest.mark.parametrize(
    "table",
    ["## s a.py\nnot a site line", "@ doc-wrong-return a => b"],
    ids=["unreadable-line", "site-before-seed"],
)
def test_a_malformed_site_table_is_refused(table):
    with pytest.raises(ValueError, match=r"unreadable|before any"):
        parse_surface_sites(table)


def test_a_site_whose_text_left_the_seed_is_blocked_with_the_count_it_found():
    text = "one\ntwo\ntwo\n"

    gone, twice = defect_targets(
        DEFECT, PATH, text, [TableSite("three", "3"), TableSite("two", "2")]
    )

    assert "0 occurrences" in gone.blocked
    assert "2 occurrences" in twice.blocked


def test_a_finding_id_names_the_first_changed_line_not_the_kept_lines_before_it():
    text = "head\nkept\nold\ntail\n"

    (target,) = defect_targets(
        DEFECT, PATH, text, [TableSite("kept\nold", "kept\ntail")]
    )

    assert target.finding_id == "doc-test-mod-line-3"


def test_two_sites_of_one_kind_on_a_line_get_distinct_ids():
    text = "a b\n"

    first, second = defect_targets(
        DEFECT, PATH, text, [TableSite("a", "x"), TableSite("b", "y")]
    )

    assert (first.finding_id, second.finding_id) == (
        "doc-test-mod-line-1-1",
        "doc-test-mod-line-1-2",
    )
