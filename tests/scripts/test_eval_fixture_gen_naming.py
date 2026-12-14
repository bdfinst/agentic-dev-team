"""One naming scheme across the fixture-generator families."""

from __future__ import annotations

import importlib
import inspect
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from eval_fixture_gen_lib.mutations_code import _targets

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
