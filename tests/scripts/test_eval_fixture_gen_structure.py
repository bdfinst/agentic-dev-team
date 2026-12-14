"""Families build their targets through the site kernel and keep no copy of its rules."""

from __future__ import annotations

import ast
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from eval_fixture_gen_lib.mutations_code import _targets, reactivity, sql_family
from eval_fixture_gen_lib.mutations_code._site_table import TableSite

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
