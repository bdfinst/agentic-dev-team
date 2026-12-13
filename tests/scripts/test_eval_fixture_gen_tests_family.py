"""The test-review and spec-compliance-review mutation families.

Each kind plants one defect in a clean seed. These tests build a small seed in a
temp corpus and register its profile for the test's duration, so the real seed
registry stays untouched. The real seeds are covered in
`test_eval_fixture_gen_tests_family_corpus.py`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from _cli_refusal import refuse_through_cli

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
if str(REPO_ROOT / "scripts" / "lib") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

from eval_fixture_gen import main as generator_main
from eval_fixture_gen_lib.core import SEEDS, MutationError, generate
from eval_fixture_gen_lib.mutations_code.tests_family import (
    SPEC_COMPLIANCE,
    TEST_REVIEW,
    SeedSpec,
    profile_for,
)
from eval_graders.finding_ids import grade_finding_ids
from lens_validation.case_grading import grading_spec

TR_SEED = "lv-tr-synthetic"
TR_MODULE = """\
LIMIT = 3


def add(a, b):
    return a + b


def halve(n):
    if n < 0:
        raise ValueError("negative input")
    return n / 2


def clamp(n):
    return min(n, LIMIT)
"""
TR_TESTS = """\
import pytest

from calc import LIMIT, add, clamp, halve

pytestmark = pytest.mark.filterwarnings("error")


def test_add_sums_two_numbers():
    assert add(2, 3) == 5


def test_halve_of_four_is_two():
    result = halve(4)
    assert result == 2


def test_add_checks_both_signs():
    assert add(1, -1) == 0
    assert add(-1, -1) == -2


def test_empty_clamp_of_zero_is_zero():
    assert clamp(0) == 0


def test_halve_rejects_a_negative_number():
    with pytest.raises(ValueError, match="negative input"):
        halve(-1)


def test_clamp_caps_at_the_limit():
    assert clamp(LIMIT + 5) == LIMIT
"""
TR_FILES = {"calc.py": TR_MODULE, "test_calc.py": TR_TESTS}
TR_SPEC = SeedSpec(TR_SEED, TEST_REVIEW, "test_calc.py", ("LIMIT", "CAP"))


def block_for(lens: str) -> dict:
    return {
        "grader": "finding_ids",
        "task": "Review `{fixture}/`.",
        "statusField": "status",
        "findingFields": ["issues"],
        "requiredFields": ["status", "issues"],
        "expectedStatus": "pass",
        "clean": True,
        "expectedFindingIds": [],
        "maxFindings": 0,
    }


def build_corpus(
    root: Path, monkeypatch: pytest.MonkeyPatch, spec: SeedSpec, files: dict[str, str]
) -> Path:
    """Write `files` as the seed under `root` and register its profile."""
    fixtures, expected = root / "fixtures", root / "expected"
    for name, text in files.items():
        path = fixtures / spec.stem / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    expected.mkdir()
    entry = {
        "fixture": spec.stem,
        "applicableAgents": [spec.lens],
        "agents": {spec.lens: block_for(spec.lens)},
    }
    (expected / f"{spec.stem}.json").write_text(json.dumps(entry), encoding="utf-8")
    monkeypatch.setitem(SEEDS, spec.stem, profile_for(spec, fixtures))
    return root


def derive(corpus: Path, seed: str, kind: str, index: int | None = None):
    return generate(seed, kind, index, corpus / "fixtures", corpus / "expected")


def refused_through_cli(
    corpus: Path,
    seed: str,
    kind: str,
    index: int,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, str, bool]:
    return refuse_through_cli(
        corpus / "fixtures", corpus / "expected", seed, kind, index, capsys
    )


@pytest.fixture
def tr_corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return build_corpus(tmp_path, monkeypatch, TR_SPEC, TR_FILES)


@pytest.mark.parametrize(
    ("kind", "index", "seed_text", "mutant_text"),
    [
        ("drop-assert", 1, "    assert add(2, 3) == 5\n", "    add(2, 3)\n"),
        ("drop-assert", 2, "    assert result == 2\n", ""),
        ("weaken-assert", 1, "assert add(2, 3) == 5", "assert add(2, 3) is not None"),
        ("weaken-assert", 2, "assert result == 2", "assert result is not None"),
        ("tautology", 1, "assert add(2, 3) == 5", "assert add(2, 3) == add(2, 3)"),
        ("tautology", 2, "assert result == 2", "assert result == halve(4)"),
        (
            "drop-error-test",
            1,
            (
                "def test_halve_rejects_a_negative_number():\n"
                '    with pytest.raises(ValueError, match="negative input"):\n'
                "        halve(-1)\n\n\n"
            ),
            "",
        ),
        (
            "drop-edge-test",
            1,
            "def test_empty_clamp_of_zero_is_zero():\n    assert clamp(0) == 0\n\n\n",
            "",
        ),
        (
            "broaden-raises",
            1,
            'pytest.raises(ValueError, match="negative input")',
            "pytest.raises(Exception)",
        ),
        (
            "vague-test-name",
            4,
            "test_empty_clamp_of_zero_is_zero",
            "test_case_4",
        ),
        (
            "add-docstring",
            1,
            "def test_add_sums_two_numbers():\n",
            'def test_add_sums_two_numbers():\n    """Add sums two numbers."""\n',
        ),
    ],
)
def test_a_test_review_mutant_is_the_seed_with_only_the_chosen_site_changed(
    tr_corpus: Path, kind: str, index: int, seed_text: str, mutant_text: str
) -> None:
    generated = derive(tr_corpus, TR_SEED, kind, index)

    assert generated.tree["test_calc.py"] == TR_TESTS.replace(seed_text, mutant_text, 1)
    assert generated.tree["calc.py"] == TR_MODULE


AMBIGUOUS_TESTS = (
    TR_TESTS
    + """

def test_a_bare_truth_check():
    assert LIMIT


def test_two_calls_compared():
    assert add(1, 1) == add(0, 2)


def test_a_missing_match_is_untied():
    with pytest.raises(KeyError):
        {}["missing"]
"""
)


@pytest.mark.parametrize(
    ("kind", "index", "reason"),
    [
        ("drop-assert", 3, "2 assertions"),
        ("weaken-assert", 4, "2 assertions"),
        ("tautology", 3, "2 assertions"),
        ("drop-assert", 7, "empty the test"),
        ("weaken-assert", 7, "not an equality"),
        ("tautology", 8, "already computed"),
        ("drop-error-test", 2, "no one raise site"),
    ],
)
def test_a_site_whose_mutant_would_be_ambiguous_is_refused_and_writes_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    kind: str,
    index: int,
    reason: str,
) -> None:
    files = {**TR_FILES, "test_calc.py": AMBIGUOUS_TESTS}
    corpus = build_corpus(tmp_path, monkeypatch, TR_SPEC, files)

    code, stderr, wrote = refused_through_cli(corpus, TR_SEED, kind, index, capsys)

    assert (code, reason in stderr, wrote) == (1, True, False)


def test_removing_the_only_test_that_uses_an_import_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tests = TR_TESTS.replace(
        "from calc import LIMIT, add, clamp, halve",
        "from calc import add, clamp, halve",
    )
    tests = tests[: tests.index("def test_clamp_caps_at_the_limit")].rstrip() + "\n"
    corpus = build_corpus(
        tmp_path, monkeypatch, TR_SPEC, {**TR_FILES, "test_calc.py": tests}
    )

    with pytest.raises(MutationError, match="import of clamp unused"):
        derive(corpus, TR_SEED, "drop-edge-test", 1)


def test_two_tests_that_name_the_same_edge_are_both_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    twin = "\n\ndef test_empty_clamp_of_one_is_one():\n    assert clamp(1) == 1\n"
    corpus = build_corpus(
        tmp_path, monkeypatch, TR_SPEC, {**TR_FILES, "test_calc.py": TR_TESTS + twin}
    )

    for index in (1, 3):
        with pytest.raises(MutationError, match="names the same edge"):
            derive(corpus, TR_SEED, "drop-edge-test", index)


BOUND_MODULE = """\
MAX = 40


def cap(n):
    if n > MAX:
        raise ValueError("too big")
    return n
"""
BOUND_TESTS = """\
import pytest

from bound import MAX, cap


def test_cap_accepts_exactly_the_maximum():
    assert cap(MAX) == MAX


"""
BOUND_SPEC = SeedSpec("lv-tr-bound", TEST_REVIEW, "test_bound.py", ("MAX", "CEILING"))
ONE_MORE = (
    "def test_cap_rejects_one_more():\n"
    '    with pytest.raises(ValueError, match="too big"):\n'
    "        cap(MAX + 1)\n"
)


def bound_corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, other: str) -> Path:
    files = {"bound.py": BOUND_MODULE, "test_bound.py": BOUND_TESTS + other}
    return build_corpus(tmp_path, monkeypatch, BOUND_SPEC, files)


@pytest.mark.parametrize(
    "other",
    [
        "def test_cap_keeps_the_bound():\n    assert cap(MAX) == MAX\n",
        "def test_cap_keeps_forty():\n    assert cap(40) == 40\n",
        (
            "@pytest.mark.parametrize('n', [1, MAX])\n"
            "def test_cap_keeps_a_value(n):\n    assert cap(n) == n\n"
        ),
    ],
    ids=["names the constant", "uses its value as a literal", "parametrized"],
)
def test_an_edge_test_whose_boundary_another_test_still_checks_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, other: str
) -> None:
    corpus = bound_corpus(tmp_path, monkeypatch, other)

    with pytest.raises(MutationError, match="also checks the boundary 40"):
        derive(corpus, "lv-tr-bound", "drop-edge-test", 1)


def test_an_edge_test_stays_when_other_tests_only_go_one_past_its_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    corpus = bound_corpus(tmp_path, monkeypatch, ONE_MORE)

    generated = derive(corpus, "lv-tr-bound", "drop-edge-test", 1)

    assert "test_cap_accepts_exactly_the_maximum" not in generated.tree["test_bound.py"]


def report(
    severity: str, message: str, status: str = "fail", place: dict | None = None
) -> dict:
    issue = {"severity": severity, "message": message, **(place or {})}
    return {"status": status, "issues": [issue]}


def test_a_planted_test_review_defect_converts_to_a_finding_case_with_its_id(
    tr_corpus: Path,
) -> None:
    line = TR_TESTS.splitlines().index("    assert add(2, 3) == 5") + 1

    grading = grading_spec(
        TEST_REVIEW, derive(tr_corpus, TR_SEED, "drop-assert", 1).entry
    )

    assert not grading.expects_no_finding
    assert [found["id"] for found in grading.spec["expectedFindingIds"]] == [
        f"drop-assert-test_calc-line-{line}"
    ]


def test_the_planted_label_passes_a_report_of_the_defect_and_fails_one_that_misses_it(
    tr_corpus: Path,
) -> None:
    spec = grading_spec(
        TEST_REVIEW, derive(tr_corpus, TR_SEED, "drop-assert", 1).entry
    ).spec

    planted = {"file": "test_calc.py", "line": 9}

    assert (
        grade_finding_ids(
            spec, report("error", "the test has no assertion", place=planted)
        )
        == []
    )
    assert (
        grade_finding_ids(
            spec, report("warning", "asserts nothing", "warn", place=planted)
        )
        == []
    )
    assert grade_finding_ids(spec, {"status": "pass", "issues": []}) != []
    assert (
        grade_finding_ids(
            spec, report("suggestion", "no assertion", "warn", place=planted)
        )
        != []
    )


def test_a_clean_derivative_converts_to_a_clean_case_that_fails_an_error_not_a_suggestion(
    tr_corpus: Path,
) -> None:
    entry = derive(tr_corpus, TR_SEED, "add-docstring", 1).entry

    grading = grading_spec(TEST_REVIEW, entry)

    assert grading.expects_no_finding
    assert grade_finding_ids(grading.spec, {"status": "pass", "issues": []}) == []
    assert (
        grade_finding_ids(grading.spec, report("suggestion", "reword", status="warn"))
        == []
    )
    assert grade_finding_ids(grading.spec, report("error", "reword")) == [
        "maxFindings: expected at most 0, got 1"
    ]


def test_the_cli_writes_a_labelled_test_review_fixture(
    tr_corpus: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = generator_main(
        [
            "--seed",
            TR_SEED,
            "--mutation",
            "weaken-assert",
            "--index",
            "1",
            "--fixtures-dir",
            str(tr_corpus / "fixtures"),
            "--expected-dir",
            str(tr_corpus / "expected"),
        ]
    )

    stem = f"{TR_SEED}-weaken-assert-1"
    entry = json.loads((tr_corpus / "expected" / f"{stem}.json").read_text("utf-8"))
    assert (code, capsys.readouterr().out.strip()) == (0, stem)
    assert entry["agents"][TEST_REVIEW]["_calibration"]["mutation"] == "weaken-assert:1"
    assert "is not None" in (tr_corpus / "fixtures" / stem / "test_calc.py").read_text()


HALVE_TEST = (
    "def test_halve_rejects_a_negative_number():\n"
    '    with pytest.raises(ValueError, match="negative input"):\n'
    "        halve(-1)\n"
)
INSPECTED_HALVE_TEST = (
    HALVE_TEST.replace('match="negative input"):', 'match="negative input") as caught:')
    + '    assert "negative" in str(caught.value)\n'
)
TWIN_HALVE_TEST = (
    "\n\ndef test_halve_rejects_minus_two():\n"
    '    with pytest.raises(ValueError, match="negative input"):\n'
    "        halve(-2)\n"
)
RAISES_NEGATIVE_TWICE = TR_MODULE.replace(
    "    return min(n, LIMIT)",
    '    if n < -9:\n        raise ValueError("negative input")\n    return min(n, LIMIT)',
)
ALIASED_TEST = "\n\nALIASED = test_add_sums_two_numbers\n"


@pytest.mark.parametrize(
    ("kind", "index", "files", "reason"),
    [
        pytest.param(
            "broaden-raises",
            1,
            {"test_calc.py": TR_TESTS.replace(HALVE_TEST, INSPECTED_HALVE_TEST)},
            "inspects the caught error",
            id="broaden-raises-of-a-test-that-reads-the-error",
        ),
        pytest.param(
            "vague-test-name",
            1,
            {"test_calc.py": TR_TESTS + ALIASED_TEST},
            "used somewhere else",
            id="vague-name-the-file-uses-again",
        ),
        pytest.param(
            "drop-error-test",
            1,
            {"calc.py": RAISES_NEGATIVE_TWICE},
            "does not identify one raise site",
            id="drop-error-test-whose-pattern-matches-two-raises",
        ),
        pytest.param(
            "drop-error-test",
            1,
            {"test_calc.py": TR_TESTS + TWIN_HALVE_TEST},
            "checks the same error",
            id="drop-error-test-another-test-checks-too",
        ),
    ],
)
def test_a_test_review_site_that_would_change_more_than_one_thing_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    kind: str,
    index: int,
    files: dict[str, str],
    reason: str,
) -> None:
    corpus = build_corpus(tmp_path, monkeypatch, TR_SPEC, {**TR_FILES, **files})

    code, stderr, wrote = refused_through_cli(corpus, TR_SEED, kind, index, capsys)

    assert (code, reason in stderr, wrote) == (1, True, False)


SC_SEED = "lv-sc-synthetic"
SC_SPEC_DOC = """\
# Spec: Gate

## Acceptance criteria

1. A visitor under 18 is refused with `GateError("too young")`.
2. A group of more than 4 visitors is refused with `GateError("group too large")`.
3. An admitted visitor gets status 200.
4. `refusal(reason)` returns status 403 with the reason as the error.
5. `welcome(name)` greets the visitor by name.
"""
SC_SOURCE = """\
MIN_AGE = 18
MAX_GROUP = 4
UNSPECIFIED_LIMIT = 77


class GateError(Exception):
    pass


def admit(age, group_size):
    if age < MIN_AGE:
        raise GateError("too young")
    if group_size > MAX_GROUP:
        raise GateError("group too large")
    return 200, {"admitted": True}


def refusal(reason):
    return 403, {"error": reason}


def welcome(name):
    return f"Welcome, {name}"
"""
SC_TESTS = """\
from src.gate import GateError, admit, refusal, welcome
"""
SC_FILES = {
    "docs/specs/gate.md": SC_SPEC_DOC,
    "src/gate.py": SC_SOURCE,
    "tests/test_gate.py": SC_TESTS,
}
SC_SPEC = SeedSpec(SC_SEED, SPEC_COMPLIANCE, "src/gate.py", ("MIN_AGE", "ADULT_AGE"))


@pytest.fixture
def sc_corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return build_corpus(tmp_path, monkeypatch, SC_SPEC, SC_FILES)


@pytest.mark.parametrize(
    ("kind", "index", "seed_text", "mutant_text"),
    [
        ("change-limit", 1, "MIN_AGE = 18", "MIN_AGE = 19"),
        ("change-limit", 2, "MAX_GROUP = 4", "MAX_GROUP = 5"),
        ("flip-boundary", 1, "if age < MIN_AGE:", "if age <= MIN_AGE:"),
        (
            "flip-boundary",
            2,
            "if group_size > MAX_GROUP:",
            "if group_size >= MAX_GROUP:",
        ),
        (
            "drop-validation",
            1,
            '    if age < MIN_AGE:\n        raise GateError("too young")\n',
            "",
        ),
        (
            "drop-validation",
            2,
            '    if group_size > MAX_GROUP:\n        raise GateError("group too large")\n',
            "",
        ),
        ("wrong-status", 1, "return 200,", "return 201,"),
        ("wrong-status", 2, "return 403,", "return 400,"),
        (
            "delete-function",
            2,
            'def refusal(reason):\n    return 403, {"error": reason}\n\n\n',
            "",
        ),
        (
            "delete-function",
            3,
            '\n\ndef welcome(name):\n    return f"Welcome, {name}"\n',
            "",
        ),
        (
            "add-docstring",
            2,
            "def refusal(reason):\n",
            'def refusal(reason):\n    """Refusal."""\n',
        ),
    ],
)
def test_a_spec_compliance_mutant_is_the_seed_with_only_the_chosen_site_changed(
    sc_corpus: Path, kind: str, index: int, seed_text: str, mutant_text: str
) -> None:
    generated = derive(sc_corpus, SC_SEED, kind, index)

    assert generated.tree["src/gate.py"] == SC_SOURCE.replace(seed_text, mutant_text, 1)
    assert generated.tree["docs/specs/gate.md"] == SC_SPEC_DOC


@pytest.mark.parametrize(
    ("kind", "index", "reason"),
    [
        ("change-limit", 3, "0 acceptance criteria name it"),
        ("delete-function", 1, "0 acceptance criteria name it"),
    ],
)
def test_a_site_no_criterion_names_is_refused_and_writes_nothing(
    sc_corpus: Path,
    capsys: pytest.CaptureFixture[str],
    kind: str,
    index: int,
    reason: str,
) -> None:
    code, stderr, wrote = refused_through_cli(sc_corpus, SC_SEED, kind, index, capsys)

    assert (code, reason in stderr, wrote) == (1, True, False)


def test_a_number_two_criteria_share_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc = SC_SPEC_DOC.replace(
        "2. A group of more than 4", "2. At 18 a group of more than 4"
    )
    files = {**SC_FILES, "docs/specs/gate.md": doc}
    corpus = build_corpus(tmp_path, monkeypatch, SC_SPEC, files)

    with pytest.raises(MutationError, match="2 acceptance criteria name it"):
        derive(corpus, SC_SEED, "change-limit", 1)


def test_a_function_that_other_code_calls_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = SC_SOURCE.replace(
        'return f"Welcome, {name}"', 'return f"Welcome, {name}" + str(refusal(name))'
    )
    files = {**SC_FILES, "src/gate.py": source}
    corpus = build_corpus(tmp_path, monkeypatch, SC_SPEC, files)

    with pytest.raises(MutationError, match="other code calls it"):
        derive(corpus, SC_SEED, "delete-function", 2)


def test_the_only_method_of_a_class_cannot_be_deleted_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = (
        SC_SOURCE + "\n\nclass Host:\n    def greet(self, name):\n        return name\n"
    )
    doc = SC_SPEC_DOC + "6. `greet(name)` returns the name.\n"
    files = {**SC_FILES, "src/gate.py": source, "docs/specs/gate.md": doc}
    corpus = build_corpus(tmp_path, monkeypatch, SC_SPEC, files)

    code, stderr, wrote = refused_through_cli(
        corpus, SC_SEED, "delete-function", 4, capsys
    )

    assert (code, "only member of its class" in stderr, wrote) == (1, True, False)


def test_a_guard_whose_message_the_spec_does_not_name_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = SC_SOURCE.replace('raise GateError("too young")', "raise GateError()")
    files = {**SC_FILES, "src/gate.py": source}
    corpus = build_corpus(tmp_path, monkeypatch, SC_SPEC, files)

    with pytest.raises(MutationError, match="carries no message"):
        derive(corpus, SC_SEED, "drop-validation", 1)


def test_an_unmet_criterion_converts_to_a_finding_case_that_expects_a_failed_review(
    sc_corpus: Path,
) -> None:
    generated = derive(sc_corpus, SC_SEED, "flip-boundary", 1)
    line = SC_SOURCE.splitlines().index("    if age < MIN_AGE:") + 1

    grading = grading_spec(SPEC_COMPLIANCE, generated.entry)

    assert not grading.expects_no_finding
    assert grading.spec["expectedStatus"] == "fail"
    assert [found["id"] for found in grading.spec["expectedFindingIds"]] == [
        f"flip-boundary-gate-line-{line}"
    ]
    assert "criterion 1" in generated.entry["description"]


def test_the_unmet_criterion_label_passes_an_error_and_fails_a_warning_or_a_pass(
    sc_corpus: Path,
) -> None:
    spec = grading_spec(
        SPEC_COMPLIANCE, derive(sc_corpus, SC_SEED, "flip-boundary", 1).entry
    ).spec
    issue = {
        "category": "unmet-criterion",
        "criterion": "1",
        "message": "boundary",
        "file": "src/gate.py",
        "line": 11,
    }

    assert (
        grade_finding_ids(
            spec, {"status": "fail", "issues": [{**issue, "severity": "error"}]}
        )
        == []
    )
    assert (
        grade_finding_ids(
            spec, {"status": "fail", "issues": [{**issue, "severity": "warning"}]}
        )
        != []
    )
    assert grade_finding_ids(spec, {"status": "pass", "issues": []}) != []


@pytest.mark.parametrize("kind", ["rename", "add-docstring"])
def test_a_behavior_preserving_spec_derivative_converts_to_a_clean_case(
    sc_corpus: Path, kind: str
) -> None:
    entry = derive(sc_corpus, SC_SEED, kind, None if kind == "rename" else 1).entry

    grading = grading_spec(SPEC_COMPLIANCE, entry)

    assert grading.expects_no_finding
    assert entry["agents"][SPEC_COMPLIANCE]["expectedStatus"] == "pass"


def test_a_seed_with_no_status_code_blocks_the_status_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = SC_SOURCE.replace("200", "True").replace("403", "False")
    corpus = build_corpus(
        tmp_path, monkeypatch, SC_SPEC, {**SC_FILES, "src/gate.py": source}
    )

    with pytest.raises(MutationError, match="no status code site"):
        derive(corpus, SC_SEED, "wrong-status", 1)
