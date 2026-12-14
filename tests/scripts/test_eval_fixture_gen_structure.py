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
    token_sites,
)
from eval_fixture_gen_lib.mutations_code._site_table import TableSite
from eval_fixture_gen_lib.mutations_code._targets import Defect

MUTATIONS_DIR = Path(_targets.__file__).parent
PACKAGE = "eval_fixture_gen_lib"
DOC_DEFECT = Defect(
    "doc-test", surface.DOC, "a test defect", "kernel", ("error",), "Detect"
)
# Modules that do not build targets through `site_targets`, each with the reason.
EXEMPT = {
    "__init__": "imports the families so they register; builds no target",
    "_edit": "defines the edit types; its own count rechecks one edit when it applies",
    "_site_table": "holds the table types only; builds no target",
    "_sites": "finds sites in a parse tree; builds no target",
    "_targets": "is the kernel: the one place that counts a site's old text",
    "comparison": "swaps operators with `operator_swap_targets`; has no site table",
    "design": "walks an AST; its row finder blocks a row whose old text does not occur once, a gate of its own",
    "runtime": "builds targets from a finder's rewrites with `make_target`",
    "smell": "builds targets from a finder's changes, as `tests_family` does",
    "tests_family": "builds targets from a finder's changes with `make_target`",
    "token_family": "registers the token kinds and seeds; `token_sites` builds their targets",
}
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


def _takes_site_targets(source: str) -> bool:
    return any(
        isinstance(node, ast.ImportFrom)
        and any(alias.name == "site_targets" for alias in node.names)
        for node in ast.walk(ast.parse(source))
    )


def _modules_by_use_of_the_kernel() -> tuple[list[str], list[str]]:
    users, others = [], []
    for path in sorted(MUTATIONS_DIR.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        (users if _takes_site_targets(source) else others).append(path.stem)
    return users, others


KERNEL_USERS, NON_USERS = _modules_by_use_of_the_kernel()


@pytest.mark.parametrize("module", KERNEL_USERS)
def test_a_family_built_on_the_kernel_keeps_no_copy_of_the_occurrence_rule(module):
    source = (MUTATIONS_DIR / f"{module}.py").read_text(encoding="utf-8")

    assert _copies_of_the_kernel_rules(source) == []


@pytest.mark.parametrize("module", NON_USERS)
def test_a_module_that_skips_the_kernel_is_named_in_the_exempt_set(module):
    assert module in EXEMPT, f"{module} builds no targets through site_targets"


def test_every_exempt_module_exists_and_skips_the_kernel():
    assert sorted(EXEMPT) == NON_USERS


def test_the_scan_finds_a_count_copy_and_a_loop_over_sites():
    copy = (
        "def defect_targets(defect, path, text, sites):\n"
        "    for site in sites:\n"
        "        found = text.count(site.old)\n"
    )

    found = _copies_of_the_kernel_rules(copy)

    assert "line 3: counts the old text of a site" in found
    assert "line 2: defect_targets loops over sites" in found


# --- the kernel's modules import in one direction only ---

KERNEL_MAY_IMPORT = {"core", "_edit", "_sites", "_site_table"}


def _package_modules_imported(source: str) -> set[str]:
    """The package modules a source imports, by module name, relative or absolute."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.ImportFrom):
            continue
        parts = (node.module or "").split(".") if node.module else []
        if node.level == 0:
            if parts[:1] != [PACKAGE]:
                continue
            parts = parts[1:]
            if parts[:1] == ["mutations_code"]:
                parts = parts[1:]
        found.update(parts[:1] or [alias.name for alias in node.names])
    return found


def _kernel_module(name: str) -> str:
    return (MUTATIONS_DIR / f"{name}.py").read_text(encoding="utf-8")


def test_the_site_table_imports_nothing_from_the_package():
    assert _package_modules_imported(_kernel_module("_site_table")) == set()


@pytest.mark.parametrize("module", ["_targets", "_edit"])
def test_the_kernel_imports_no_family_module(module):
    imported = _package_modules_imported(_kernel_module(module))

    assert imported - KERNEL_MAY_IMPORT == set()


def test_the_import_scan_names_a_family_a_kernel_module_reaches_for():
    offending = (
        "from ..core import Target\n"
        "from ._sites import line_of\n"
        "from .surface import Defect\n"
        "from . import reactivity\n"
        "from eval_fixture_gen_lib.mutations_code.sql_family import DEFECTS\n"
        "from eval_fixture_gen_lib.core import MutationError\n"
        "from pathlib import Path\n"
    )

    imported = _package_modules_imported(offending)

    assert imported - KERNEL_MAY_IMPORT == {"surface", "reactivity", "sql_family"}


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


def test_site_names_are_the_function_around_a_python_line_or_the_call_in_a_readme():
    readme_site = TableSite("fetch_rows(page)", "fetch_all(page)")
    readme = "Call fetch_rows(page) to read a page.\n"

    assert surface.site_names("mod.py", TWO_FUNCTIONS, TWO_SITES[0], 2) == ("alpha",)
    assert surface.site_names("mod.py", TWO_FUNCTIONS, TWO_SITES[1], 5) == ("beta",)
    assert surface.site_names("README.md", readme, readme_site, 1) == (
        "fetch_rows",
        "fetch_all",
    )


def test_surface_names_are_the_function_holding_each_site_in_a_python_file():
    first, second = surface.defect_targets(
        DOC_DEFECT, "mod.py", TWO_FUNCTIONS, TWO_SITES
    )

    assert first.near.names == ("alpha",)
    assert second.near.names == ("beta",)


def test_surface_names_in_a_readme_are_the_functions_the_site_calls():
    text = "Call fetch_rows(page) to read a page.\n"
    site = TableSite("fetch_rows(page)", "fetch_all(page)")

    (target,) = surface.defect_targets(DOC_DEFECT, "README.md", text, [site])

    assert target.near.names == ("fetch_rows", "fetch_all")


def test_surface_blocks_a_python_mutant_that_does_not_parse_but_not_a_readme_one():
    text = "x = sum(rows)\n"
    site = TableSite("sum(rows)", "sum(rows")

    (python,) = surface.defect_targets(DOC_DEFECT, "mod.py", text, [site])
    (readme,) = surface.defect_targets(DOC_DEFECT, "README.md", text, [site])

    assert "does not parse" in python.blocked
    assert readme.blocked is None


def test_refactor_names_are_the_function_holding_each_site():
    defect = refactor_family.DEFECT_BY_NAME["ro-reinvented-sum"]

    first, second = refactor_family.defect_targets(
        defect, "seed.py", TWO_FUNCTIONS, TWO_SITES
    )

    assert first.near.names == ("alpha",)
    assert second.near.names == ("beta",)


def test_token_finding_id_uses_the_diff_line_not_the_kernel_default():
    # A repeated line makes the diff place the hunk one line above where the
    # kernel's default rule puts it, so the id shows which rule ran.
    text = "head\na\na\nb\ntail\n"
    site = TableSite("a\na\nb", "a\nb")
    (row,) = [row for row in token_sites.DEFECT_ROWS if row[0] == "te-filler"]
    defect = token_family._defect(*row)
    assert _targets.changed_line(text, site) == 3

    (target,) = token_sites.defect_targets(defect, "x.md", text, [site])

    assert target.finding_id == "te-filler-x-line-2"
    assert token_sites._first_changed_line(text, site) == 2


# --- families share public helpers, never each other's private names ---

FAMILY_MODULES = sorted(
    path.stem for path in MUTATIONS_DIR.glob("*.py") if not path.stem.startswith("_")
)
OLD_PRIVATE_HELPERS = {"_changed_line", "_rename_target"}


def _private_names_taken_from_a_family(source: str) -> list[str]:
    """Underscore names an import pulls from a family module, as `module._name`."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.ImportFrom):
            continue
        parts = (node.module or "").split(".") if node.module else []
        if node.level == 0:
            if parts[:1] != [PACKAGE]:
                continue
            parts = parts[1:]
        if parts[:1] == ["mutations_code"]:
            parts = parts[1:]
        if not parts or parts[0] not in FAMILY_MODULES:
            continue
        found.extend(
            f"{parts[0]}.{alias.name}"
            for alias in node.names
            if alias.name.startswith("_")
        )
    return found


def _defined_names(source: str) -> set[str]:
    names = set()
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


@pytest.mark.parametrize("module", FAMILY_MODULES)
def test_no_family_imports_an_underscore_name_from_a_sibling_family(module):
    source = (MUTATIONS_DIR / f"{module}.py").read_text(encoding="utf-8")

    assert _private_names_taken_from_a_family(source) == []


def test_the_private_import_scan_names_each_underscore_name_it_finds():
    offending = (
        "from .surface import _changed_line, parse_surface_sites\n"
        "from ..mutations_code.reactivity import _rename_target\n"
        "from eval_fixture_gen_lib.mutations_code.sql_family import _defect\n"
        "from ._targets import _private_kernel_name\n"
        "from ._edit import _private_edit_name\n"
    )

    assert _private_names_taken_from_a_family(offending) == [
        "surface._changed_line",
        "reactivity._rename_target",
        "sql_family._defect",
    ]


def test_the_shared_helpers_are_public_in_the_kernel_and_no_family_keeps_the_old_name():
    assert callable(_targets.changed_line)
    assert callable(_targets.rename_target)
    for module in FAMILY_MODULES:
        source = (MUTATIONS_DIR / f"{module}.py").read_text(encoding="utf-8")
        assert _defined_names(source) & OLD_PRIVATE_HELPERS == set(), module
