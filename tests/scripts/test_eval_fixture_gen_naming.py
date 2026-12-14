"""One naming scheme across the fixture-generator families."""

from __future__ import annotations

import ast
import importlib
import inspect
from pathlib import Path
from unittest.mock import patch

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from eval_fixture_gen_lib import core
from eval_fixture_gen_lib.mutations_code import _targets, provenance_family

MUTATIONS_DIR = Path(_targets.__file__).parent
PACKAGE = "eval_fixture_gen_lib.mutations_code"
FAMILY_MODULES = sorted(
    path.stem for path in MUTATIONS_DIR.glob("*.py") if not path.stem.startswith("_")
)
DEFECT_FAMILIES = [
    "a11y_family",
    "provenance_family",
    "refactor_family",
    "setup_family",
    "token_family",
]
SEVERITY_CONSTANTS = {
    "ERROR_OR_WARNING": ("error", "warning"),
    "WARNING_OR_SUGGESTION": ("warning", "suggestion"),
    "WARNING": ("warning",),
    "ERROR": ("error",),
}
OLD_SEVERITY_NAMES = {
    "_ERROR_OR_WARNING",
    "_WARNING_OR_SUGGESTION",
    "_WARNING",
    "_ERROR",
    "_BOUNDARY_SEVERITIES",
    "_STRUCTURE_SEVERITIES",
    "_DOMAIN_SEVERITIES",
    "_SEVERITIES",
    "_ERROR_WARN",
}


def _family(stem: str):
    return importlib.import_module(f"{PACKAGE}.{stem}")


@pytest.mark.parametrize("stem", DEFECT_FAMILIES)
def test_a_family_defect_takes_section_before_severities(stem):
    names = list(inspect.signature(_family(stem)._defect).parameters)

    assert names[:5] == ["name", "summary", "keywords", "section", "severities"]


def test_the_sql_defect_keeps_its_rule_after_the_name_and_takes_no_section():
    names = list(inspect.signature(_family("sql_family")._defect).parameters)

    assert names[:5] == ["name", "rule", "summary", "keywords", "severities"]
    assert "section" not in names


@pytest.mark.parametrize(("name", "value"), SEVERITY_CONSTANTS.items())
def test_the_kernel_holds_each_severity_constant(name, value):
    assert getattr(_targets, name) == value


@pytest.mark.parametrize("stem", FAMILY_MODULES)
def test_no_family_keeps_a_local_severity_tuple(stem):
    module = _family(stem)

    assert [name for name in OLD_SEVERITY_NAMES if hasattr(module, name)] == []


def test_the_design_family_names_its_severities_with_the_kernel_constants():
    tree = ast.parse((MUTATIONS_DIR / "design.py").read_text(encoding="utf-8"))

    literals = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Tuple)
        and node.elts
        and all(
            isinstance(item, ast.Constant)
            and item.value in {"error", "warning", "suggestion"}
            for item in node.elts
        )
    ]

    assert literals == []


RENAMED = [
    ("refactor_family", "REFACTOR", "LENS"),
    ("refactor_family", "register_refactor", "register_lens"),
    ("refactor_family", "CLEAN_KINDS", None),
    ("provenance_family", "AI_PROVENANCE", "PROVENANCE"),
    ("token_family", "TOKEN_EFFICIENCY", "TOKEN"),
    ("js_design", "diffed_edit_line", "labelled_line"),
]


@pytest.mark.parametrize(("stem", "new", "old"), RENAMED)
def test_a_renamed_name_exists_and_its_old_spelling_does_not(stem, new, old):
    module = _family(stem)

    assert hasattr(module, new)
    assert old is None or not hasattr(module, old)


def test_the_refactor_clean_kinds_are_the_non_indexed_derivatives_it_registers():
    kinds = _family("refactor_family").CLEAN_KINDS

    assert isinstance(kinds, tuple) and kinds
    assert [core.MUTATIONS[kind].indexed for kind in kinds] == [False] * len(kinds)


ONE_ROW_TABLE = """
## lv-prov-shipping-rates shipping.py
@ prov-rationale-drop [lines]
-     # Rule R2: a started kilogram is billed in full, so round up and never round half.
"""


def test_register_provenance_registers_only_from_the_table_it_is_given():
    default = provenance_family.seed_specs(provenance_family._PROVENANCE_SITES)
    with (
        patch.dict(core.MUTATIONS, clear=True),
        patch.dict(core.SEEDS, clear=True),
        patch.dict(core._REGISTRANTS, clear=True),
    ):
        provenance_family.register_provenance(ONE_ROW_TABLE)

        assert len(default) > 1
        assert set(core.SEEDS) == {"lv-prov-shipping-rates"}
        assert set(core.SEEDS["lv-prov-shipping-rates"].targets) == {
            "prov-rationale-drop"
        }
