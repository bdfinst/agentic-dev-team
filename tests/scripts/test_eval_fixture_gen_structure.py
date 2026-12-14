"""Families build their targets through the site kernel and keep no copy of its rules."""

from __future__ import annotations

import ast
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from eval_fixture_gen_lib.mutations_code import (
    _targets,
    reactivity,
    refactor_family,
    sql_family,
    surface,
    token_family,
)
from eval_fixture_gen_lib.mutations_code._site_table import TableSite
from eval_fixture_gen_lib.mutations_code._targets import Defect

MUTATIONS_DIR = Path(_targets.__file__).parent
SINGLE_FILE_FAMILIES = (
    "a11y_family",
    "provenance_family",
    "reactivity",
    "sql_family",
    "surface",
    "refactor_family",
    "token_family",
)
OWN_TARGET_LOOP_CALLS = {"make_target", "finding_ids"}


def _copies_of_the_kernel_rules(source: str) -> list[str]:
    """Where a family counts a site's old text or loops over sites to build targets."""
    tree = ast.parse(source)
    found = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "count"
            and node.args
            and isinstance(node.args[0], ast.Attribute)
            and node.args[0].attr == "old"
        ):
            found.append(f"line {node.lineno}: counts the old text of a site")
        if isinstance(node, ast.FunctionDef) and node.name == "defect_targets":
            for inner in ast.walk(node):
                if isinstance(inner, ast.For):
                    found.append(
                        f"line {inner.lineno}: defect_targets loops over sites"
                    )
                if (
                    isinstance(inner, ast.Call)
                    and isinstance(inner.func, ast.Name)
                    and inner.func.id in OWN_TARGET_LOOP_CALLS
                ):
                    found.append(
                        f"line {inner.lineno}: defect_targets calls {inner.func.id}"
                    )
    return found


@pytest.mark.parametrize("module", SINGLE_FILE_FAMILIES)
def test_a_single_file_family_keeps_no_copy_of_the_occurrence_rule(module):
    source = (MUTATIONS_DIR / f"{module}.py").read_text(encoding="utf-8")

    assert _copies_of_the_kernel_rules(source) == []


def test_the_scan_finds_a_copy_of_the_occurrence_rule():
    copy = (
        "def defect_targets(defect, path, text, sites):\n"
        "    for site in sites:\n"
        "        found = text.count(site.old)\n"
    )

    assert len(_copies_of_the_kernel_rules(copy)) == 2


# --- each family's hook reaches the names of its targets ---


def test_reactivity_names_are_the_scope_above_each_site():
    text = "function Counter() {\n  go(a);\n}\nfunction Total() {\n  go(b);\n}\n"
    sites = [TableSite("go(a)", "stop(a)"), TableSite("go(b)", "stop(b)")]
    defect = reactivity.DEFECT_BY_NAME["react-missing-dep"]

    first, second = reactivity.defect_targets(defect, "Seed.tsx", text, sites)

    assert first.near.names == reactivity.scope_names(text, 2) != ()
    assert second.near.names == reactivity.scope_names(text, 5) != ()
    assert first.near.names != second.near.names


def test_sql_names_are_the_table_of_the_statement_holding_each_site():
    text = (
        "UPDATE orders SET status = 'x'\n"
        "WHERE id = 1;\n"
        "\n"
        "DELETE FROM refunds\n"
        "WHERE id = 2;\n"
    )
    sites = [TableSite("id = 1", "id = 3"), TableSite("id = 2", "id = 4")]
    defect = sql_family.DEFECT_BY_NAME["sql-select-star"]

    first, second = sql_family.defect_targets(defect, "seed.sql", text, sites)

    assert first.near.names == sql_family.statement_tables(text, 2) != ()
    assert second.near.names == sql_family.statement_tables(text, 5) != ()
    assert first.near.names != second.near.names


TWO_FUNCTIONS = (
    "def alpha(rows):\n    return sum(rows)\n\ndef beta(rows):\n    return len(rows)\n"
)
TWO_SITES = [
    TableSite("sum(rows)", "max(rows)"),
    TableSite("len(rows)", "min(rows)"),
]


def test_surface_names_are_the_function_holding_each_site_in_a_python_file():
    defect = Defect(
        "doc-test", surface.DOC, "a test defect", "kernel", ("error",), "Detect"
    )

    first, second = surface.defect_targets(defect, "mod.py", TWO_FUNCTIONS, TWO_SITES)

    assert (
        first.near.names
        == surface.site_names("mod.py", TWO_FUNCTIONS, TWO_SITES[0], 2)
        != ()
    )
    assert (
        second.near.names
        == surface.site_names("mod.py", TWO_FUNCTIONS, TWO_SITES[1], 5)
        != ()
    )
    assert first.near.names != second.near.names


def test_surface_names_in_a_readme_are_the_functions_the_site_calls():
    defect = Defect(
        "doc-test", surface.DOC, "a test defect", "kernel", ("error",), "Detect"
    )
    text = "Call fetch_rows(page) to read a page.\n"
    site = TableSite("fetch_rows(page)", "fetch_all(page)")

    (target,) = surface.defect_targets(defect, "README.md", text, [site])

    assert target.near.names == surface.site_names("README.md", text, site, 1) != ()


def test_surface_blocks_a_python_mutant_that_does_not_parse_but_not_a_readme_one():
    defect = Defect(
        "doc-test", surface.DOC, "a test defect", "kernel", ("error",), "Detect"
    )
    text = "x = sum(rows)\n"
    site = TableSite("sum(rows)", "sum(rows")

    (python,) = surface.defect_targets(defect, "mod.py", text, [site])
    (readme,) = surface.defect_targets(defect, "README.md", text, [site])

    assert "does not parse" in python.blocked
    assert readme.blocked is None


def test_refactor_names_are_the_function_holding_each_site():
    defect = refactor_family.DEFECT_BY_NAME["ro-reinvented-sum"]

    first, second = refactor_family.defect_targets(
        defect, "seed.py", TWO_FUNCTIONS, TWO_SITES
    )

    assert (
        first.near.names
        == surface.site_names("seed.py", TWO_FUNCTIONS, TWO_SITES[0], 2)
        != ()
    )
    assert (
        second.near.names
        == surface.site_names("seed.py", TWO_FUNCTIONS, TWO_SITES[1], 5)
        != ()
    )
    assert first.near.names != second.near.names


def test_token_finding_id_uses_the_diff_line_not_the_kernel_default():
    # A repeated line makes the diff place the hunk one line above where the
    # kernel's default rule puts it, so the id shows which rule ran.
    text = "head\na\na\nb\ntail\n"
    site = TableSite("a\na\nb", "a\nb")
    defect = token_family.DEFECT_BY_NAME["te-filler"]
    assert _targets.changed_line(text, site) == 3

    (target,) = token_family.defect_targets(defect, "x.md", text, [site])

    assert target.finding_id == "te-filler-x-line-2"
    assert token_family._first_changed_line(text, site) == 2
