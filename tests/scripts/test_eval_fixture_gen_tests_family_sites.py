"""What the test-review and spec-compliance finders take as a site.

Each case gives a finder a small file and reads the changes it returns, so a
change that points at the wrong line or plants a doubtful defect is seen here.
"""

from __future__ import annotations

import ast
import sys

import ab_harness_path  # noqa: F401  (puts scripts/ on sys.path first)
import pytest

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_fixture_gen_lib.core import MutationError
from eval_fixture_gen_lib.mutations_code import tests_family
from eval_fixture_gen_lib.mutations_code._edit import replace_site

SPEC = "1. A visitor under 18 is refused.\n"


def line_text(text: str, line: int) -> str:
    return text.splitlines()[line - 1].strip()


def test_a_flipped_boundary_is_reported_on_the_line_of_its_operator():
    gate = "MIN_AGE = 18\n\n\ndef admit(age):\n    if (age\n            < MIN_AGE):\n        raise ValueError\n"

    (change,) = tests_family.find_flip_boundary(
        "src/gate.py", {"src/gate.py": gate, "docs/specs/gate.md": SPEC}
    )

    assert line_text(gate, change.line) == "< MIN_AGE):"
    assert f"at line {change.line}" in change.summary


def test_a_tautology_is_reported_on_the_line_of_the_value_it_replaces():
    tests = (
        "from calc import halve\n\n\n"
        "def test_halve_of_four_is_two():\n"
        "    result = halve(4)\n"
        "    assert result == (\n"
        "        2\n"
        "    )\n"
    )

    (change,) = tests_family.find_tautology("test_calc.py", {"test_calc.py": tests})

    assert change.blocked is None
    assert line_text(tests, change.line) == "2"


def test_a_tautology_takes_the_computed_value_from_the_nearest_earlier_assignment():
    tests = (
        "from calc import halve\n\n\n"
        "def test_halve_of_four_is_two():\n"
        "    result = halve(4)\n"
        "    result = 2\n"
        "    assert result == 2\n"
    )

    (change,) = tests_family.find_tautology("test_calc.py", {"test_calc.py": tests})

    assert "cannot be read" in change.blocked


def test_a_docstring_goes_above_the_decorators_of_a_decorated_first_statement():
    source = (
        "def build(registry):\n"
        "    @registry.register\n"
        "    def inner():\n"
        "        return 1\n"
        "    return inner\n"
    )

    (change,) = tests_family.find_add_docstring("calc.py", {"calc.py": source})
    mutant = ast.parse(replace_site(source, change, change.replacement))

    assert change.line == 2
    assert ast.get_docstring(mutant.body[0]) == "Build."
    assert mutant.body[0].body[1].decorator_list


def test_a_site_edit_refuses_a_tree_whose_site_moved_since_the_target_was_built():
    seed = "def test_a():\n    assert add(1, 2) == 3\n"
    kind = tests_family.KINDS["weaken-assert"]
    (target,) = tests_family.targets_for(kind, "test_calc.py", {"test_calc.py": seed})
    moved = {"test_calc.py": "\n" + seed}

    with pytest.raises(MutationError, match="moved"):
        target.edits[0].apply(moved)


def test_a_tautology_is_blocked_when_the_computed_value_comes_from_unpacking():
    tests = (
        "from calc import halve\n\n\n"
        "def test_halve_of_four_is_two():\n"
        "    result, rest = halve(4), 1\n"
        "    assert result == 2\n"
    )

    (change,) = tests_family.find_tautology("test_calc.py", {"test_calc.py": tests})

    assert "cannot be read" in change.blocked


def boundaries_of(body: str, constants: dict[str, int]) -> set[str]:
    function = ast.parse(f"def test_it():\n    {body}\n").body[0]
    return tests_family._boundaries(function, constants)


def test_the_count_of_a_repetition_is_a_boundary_but_a_sum_with_it_is_beside_it():
    assert boundaries_of("assert pad('x' * LIMIT)", {"LIMIT": 3}) == {"3"}
    assert boundaries_of("assert pad([0] * 3)", {"LIMIT": 3}) == {"3"}
    assert boundaries_of("assert pad(LIMIT + 1)", {"LIMIT": 3}) == set()
    assert boundaries_of("assert pad(LIMIT - 1)", {"LIMIT": 3}) == set()
    assert boundaries_of("assert pad(LIMIT * 2)", {"LIMIT": 3}) == set()


@pytest.mark.parametrize(
    "drift",
    [lambda spec: spec.replace("under 18", "under 21"), lambda spec: "\n" + spec],
    ids=["reworded", "moved down a line"],
)
def test_a_site_edit_refuses_a_spec_whose_tied_criterion_has_drifted(drift):
    gate = "MIN_AGE = 18\n\n\ndef admit(age):\n    if age < MIN_AGE:\n        raise ValueError\n"
    spec = "## Acceptance criteria\n" + SPEC
    files = {"src/gate.py": gate, "docs/specs/gate.md": spec}
    kind = tests_family.KINDS["flip-boundary"]
    (target,) = tests_family.targets_for(kind, "src/gate.py", files)
    drifted = {"src/gate.py": gate, "docs/specs/gate.md": drift(spec)}

    target.edits[0].apply(dict(files))
    with pytest.raises(MutationError, match="criterion 1"):
        target.edits[0].apply(drifted)
