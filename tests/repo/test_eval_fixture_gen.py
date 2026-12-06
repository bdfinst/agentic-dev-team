"""The fixture generator turns a clean seed fixture into a labelled derivative.

`scripts/eval_fixture_gen.py` mutates a clean seed in `evals/fixtures` and writes
the derived fixture plus its `evals/expected` entry. These tests run the CLI on
temp-dir copies of three real clean seeds and never touch the real corpus.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_fixture_gen_lib.core import RenameIdentifier
from eval_graders.finding_ids import grade_finding_ids

GENERATOR = REPO_ROOT / "scripts" / "eval_fixture_gen.py"
GRADER = REPO_ROOT / "scripts" / "eval_grade.py"
REAL_FIXTURES = REPO_ROOT / "evals" / "fixtures"
REAL_EXPECTED = REPO_ROOT / "evals" / "expected"

PAGINATION = "srv-clean-pagination"  # spec-reviewer seed
LOCKOUT = "spec-all-criteria-met"  # spec-compliance-review seed
SHIPPING = "gqc-clean-shipping-fee"  # gherkin-quality-critic seed
SEEDS = (PAGINATION, LOCKOUT, SHIPPING)


@pytest.fixture
def corpus(tmp_path: Path) -> Path:
    """A temp corpus holding only the three clean seeds, minus bytecode caches."""
    fixtures, expected = tmp_path / "fixtures", tmp_path / "expected"
    fixtures.mkdir()
    expected.mkdir()
    for seed in SEEDS:
        shutil.copytree(
            REAL_FIXTURES / seed,
            fixtures / seed,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        shutil.copy(REAL_EXPECTED / f"{seed}.json", expected / f"{seed}.json")
    return tmp_path


def generate(
    corpus: Path, seed: str, mutation: str, index: int | None = None
) -> subprocess.CompletedProcess:
    command = [
        sys.executable,
        str(GENERATOR),
        "--seed",
        seed,
        "--mutation",
        mutation,
        "--fixtures-dir",
        str(corpus / "fixtures"),
        "--expected-dir",
        str(corpus / "expected"),
    ]
    if index is not None:
        command += ["--index", str(index)]
    return subprocess.run(command, capture_output=True, text=True, check=False)


def entry_of(corpus: Path, stem: str) -> dict:
    return json.loads(
        (corpus / "expected" / f"{stem}.json").read_text(encoding="utf-8")
    )


def read_tree(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def only_agent_block(entry: dict) -> dict:
    (block,) = entry["agents"].values()
    return block


def test_spec_reviewer_remove_test_labels_the_untested_criterion(corpus: Path) -> None:
    result = generate(corpus, PAGINATION, "remove-test", 3)
    assert result.returncode == 0, result.stderr
    stem = f"{PAGINATION}-remove-test-3"

    block = only_agent_block(entry_of(corpus, stem))
    assert entry_of(corpus, stem)["applicableAgents"] == ["spec-reviewer"]
    assert block["expectedStatus"] == "fail"
    (finding,) = block["expectedFindingIds"]
    assert "AC1.2c" in finding["anyOf"]
    assert block["_calibration"]["source"] == "generated"
    assert block["_calibration"]["mutation"] == "remove-test:3"
    assert block["_calibration"]["seed"] == PAGINATION
    assert block["_calibration"]["generator"]

    tree = read_tree(corpus / "fixtures" / stem)
    seed_tree = read_tree(corpus / "fixtures" / PAGINATION)
    assert (
        "test_out_of_range_arguments_raise"
        in seed_tree["tests/test_history_pagination.py"]
    )
    for name, text in tree.items():
        assert "test_out_of_range_arguments_raise" not in text, name
    assert "test_first_page_is_newest_first" in tree["tests/test_history_pagination.py"]
    assert "test_first_page_is_newest_first" in tree["diff.patch"]


def test_remove_test_rewrites_the_evidence_to_match_the_remaining_tests(
    corpus: Path,
) -> None:
    generate(corpus, PAGINATION, "remove-test", 3)
    tree = read_tree(corpus / "fixtures" / f"{PAGINATION}-remove-test-3")
    remaining = tree["tests/test_history_pagination.py"].count("def test_")

    evidence = tree["evidence.md"]
    assert remaining == 3
    assert "2 failed, 1 passed" in evidence
    assert f"{remaining} passed in" in evidence
    assert "5 failed" not in evidence
    assert "6 passed" not in evidence
    assert "208 passed" in evidence
    assert "211 passed" not in evidence


def test_remove_test_keeps_the_diff_hunk_count_consistent(corpus: Path) -> None:
    generate(corpus, PAGINATION, "remove-test", 3)
    diff = read_tree(corpus / "fixtures" / f"{PAGINATION}-remove-test-3")["diff.patch"]

    hunks = re.split(r"(?m)^(?=diff --git )", diff)[1:]
    assert hunks
    for hunk in hunks:
        added = [
            line
            for line in hunk.splitlines()
            if line.startswith("+") and not line.startswith("+++")
        ]
        (declared,) = re.findall(r"(?m)^@@ -\d+(?:,\d+)? \+\d+,(\d+) @@", hunk)
        assert int(declared) == len(added), hunk.splitlines()[0]


RENAMES = {
    PAGINATION: ("MAX_PAGE_SIZE", "PAGE_SIZE_LIMIT"),
    LOCKOUT: ("MAX_FAILED_LOGINS", "LOCKOUT_THRESHOLD"),
    SHIPPING: ("RATES", "RATE_BY_COUNTRY"),
}


@pytest.mark.parametrize("seed", SEEDS)
def test_rename_yields_a_clean_label_and_only_renames(corpus: Path, seed: str) -> None:
    old, new = RENAMES[seed]
    result = generate(corpus, seed, "rename")
    assert result.returncode == 0, result.stderr
    stem = f"{seed}-rename"

    block = only_agent_block(entry_of(corpus, stem))
    assert block.get("expectedStatus", "pass") == "pass"
    assert block["clean"] is True
    assert block["expectedFindingIds"] == []
    assert block["_calibration"]["mutation"] == "rename"
    assert block["_calibration"]["seed"] == seed

    seed_tree = read_tree(corpus / "fixtures" / seed)
    tree = read_tree(corpus / "fixtures" / stem)
    assert tree.keys() == seed_tree.keys()
    assert tree != seed_tree
    assert old not in "".join(tree.values())
    assert {name: text.replace(new, old) for name, text in tree.items()} == seed_tree


def snapshot(corpus: Path) -> dict[str, bytes]:
    return {
        path.relative_to(corpus).as_posix(): path.read_bytes()
        for path in sorted(corpus.rglob("*"))
        if path.is_file()
    }


def test_generation_is_byte_identical_on_rerun(corpus: Path, tmp_path_factory) -> None:
    elsewhere = tmp_path_factory.mktemp("second-corpus") / "corpus"
    shutil.copytree(corpus, elsewhere)

    assert generate(corpus, PAGINATION, "remove-test", 3).returncode == 0
    first = snapshot(corpus)
    assert generate(corpus, PAGINATION, "remove-test", 3).returncode == 0
    assert snapshot(corpus) == first, "rerun in the same corpus changed bytes"

    assert generate(elsewhere, PAGINATION, "remove-test", 3).returncode == 0
    assert snapshot(elsewhere) == first, "a fresh corpus produced different bytes"


def test_an_inapplicable_mutation_fails_loudly_and_writes_nothing(corpus: Path) -> None:
    before = snapshot(corpus)

    result = generate(corpus, PAGINATION, "remove-test", 7)

    assert result.returncode != 0
    assert PAGINATION in result.stderr
    assert "criterion 7" in result.stderr
    assert snapshot(corpus) == before


def test_a_criterion_that_another_test_still_covers_fails_loudly(corpus: Path) -> None:
    before = snapshot(corpus)

    result = generate(corpus, PAGINATION, "remove-test", 1)

    assert result.returncode != 0
    assert PAGINATION in result.stderr
    assert "criterion 1" in result.stderr
    assert snapshot(corpus) == before


def test_generation_refuses_to_overwrite_a_hand_written_fixture(corpus: Path) -> None:
    stem = f"{PAGINATION}-remove-test-3"
    (corpus / "fixtures" / stem).mkdir()
    (corpus / "fixtures" / stem / "keep.md").write_text("hand written\n")
    (corpus / "expected" / f"{stem}.json").write_text('{"fixture": "hand-written"}\n')
    before = snapshot(corpus)

    result = generate(corpus, PAGINATION, "remove-test", 3)

    assert result.returncode != 0
    assert stem in result.stderr
    assert snapshot(corpus) == before


def test_a_planted_finding_gets_the_seed_cap_plus_room_for_its_scenario(
    corpus: Path,
) -> None:
    seed_cap = only_agent_block(entry_of(corpus, PAGINATION))["maxFindings"]
    generate(corpus, PAGINATION, "remove-test", 3)
    generate(corpus, PAGINATION, "rename")

    planted = only_agent_block(entry_of(corpus, f"{PAGINATION}-remove-test-3"))
    clean = only_agent_block(entry_of(corpus, f"{PAGINATION}-rename"))
    assert clean["maxFindings"] == seed_cap
    assert planted["maxFindings"] == seed_cap + 2


LOCKOUT_TESTS = {
    1: ("returns a session for the correct password", "criterion 1"),
    2: ("locks the account on the fifth consecutive wrong password", "fifth"),
    3: ("refuses the correct password on a locked account", "locked account"),
    4: ("resets the failed-login count after a successful login", "reset"),
}


@pytest.mark.parametrize("criterion", sorted(LOCKOUT_TESTS))
def test_spec_compliance_remove_test_labels_the_untested_criterion(
    corpus: Path, criterion: int
) -> None:
    title, keyword = LOCKOUT_TESTS[criterion]
    result = generate(corpus, LOCKOUT, "remove-test", criterion)
    assert result.returncode == 0, result.stderr
    stem = f"{LOCKOUT}-remove-test-{criterion}"

    entry = entry_of(corpus, stem)
    block = only_agent_block(entry)
    assert entry["applicableAgents"] == ["spec-compliance-review"]
    assert block["grader"] == "finding_ids"
    assert block["expectedStatus"] == "fail"
    assert block["findingFields"] == ["issues"]
    (finding,) = block["expectedFindingIds"]
    assert keyword in finding["anyOf"]
    assert block["_calibration"]["mutation"] == f"remove-test:{criterion}"
    assert block["_calibration"]["seed"] == LOCKOUT

    test_file = "tests/lockout.test.ts"
    seed_tests = read_tree(corpus / "fixtures" / LOCKOUT)[test_file]
    tests = read_tree(corpus / "fixtures" / stem)[test_file]
    assert title in seed_tests
    assert title not in tests
    kept = [t for t, _ in LOCKOUT_TESTS.values() if t != title]
    assert all(t in tests for t in kept)
    assert tests.count("  it(") == seed_tests.count("  it(") - 1
    assert tests.count("{") == tests.count("}"), "a block was cut mid-way"
    assert (
        read_tree(corpus / "fixtures" / stem).keys()
        == read_tree(corpus / "fixtures" / LOCKOUT).keys()
    )


SHIPPING_SCENARIOS = {
    1: ("Scenario Outline: Flat rate below the free-shipping threshold", "flat rate"),
    2: ("Scenario: Free shipping at the threshold", "threshold"),
    3: ("Scenario: Negative subtotal is rejected", "negative"),
    4: ("Scenario: Unsupported country is rejected", "unsupported"),
}


@pytest.mark.parametrize("branch", sorted(SHIPPING_SCENARIOS))
def test_gherkin_critic_delete_scenario_labels_the_uncovered_branch(
    corpus: Path, branch: int
) -> None:
    heading, keyword = SHIPPING_SCENARIOS[branch]
    result = generate(corpus, SHIPPING, "delete-scenario", branch)
    assert result.returncode == 0, result.stderr
    stem = f"{SHIPPING}-delete-scenario-{branch}"

    entry = entry_of(corpus, stem)
    block = only_agent_block(entry)
    assert entry["applicableAgents"] == ["gherkin-quality-critic"]
    assert "expectedStatus" not in block, "the critic has no verdict field"
    (finding,) = block["expectedFindingIds"]
    assert keyword in finding["anyOf"]
    assert block["_calibration"]["mutation"] == f"delete-scenario:{branch}"
    assert block["_calibration"]["seed"] == SHIPPING

    feature = "features/shipping_fee.feature"
    seed_tree = read_tree(corpus / "fixtures" / SHIPPING)
    tree = read_tree(corpus / "fixtures" / stem)
    assert heading in seed_tree[feature]
    assert heading not in tree[feature]
    for other, (other_heading, _) in SHIPPING_SCENARIOS.items():
        if other != branch:
            assert other_heading in tree[feature]
    assert tree[feature].startswith("# Derived from:")
    assert not tree[feature].endswith("\n\n")
    assert "\n\n\n" not in tree[feature]
    assert tree["pricing/shipping_fee.py"] == seed_tree["pricing/shipping_fee.py"]


MUTATIONS_UNDER_TEST = (
    (PAGINATION, "remove-test", 3),
    (LOCKOUT, "remove-test", 2),
    (SHIPPING, "delete-scenario", 3),
    (PAGINATION, "rename", None),
    (LOCKOUT, "rename", None),
    (SHIPPING, "rename", None),
)


def test_generated_entries_pass_the_corpus_check(corpus: Path) -> None:
    for seed, mutation, index in MUTATIONS_UNDER_TEST:
        assert generate(corpus, seed, mutation, index).returncode == 0

    result = subprocess.run(
        [
            sys.executable,
            str(GRADER),
            "--check-corpus",
            "--expected-dir",
            str(corpus / "expected"),
            "--fixtures-dir",
            str(corpus / "fixtures"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Eval corpus OK: 9 expected fixtures valid" in result.stdout + result.stderr


# (seed, mutation, index, output that reports the planted defect, output that misses it)
GRADED_CASES = (
    (
        PAGINATION,
        "remove-test",
        3,
        {
            "status": "fail",
            "criterionResults": [
                {
                    "criterion": "AC1.2c",
                    "result": "partial",
                    "evidence": "no test raises ValueError",
                }
            ],
            "scenarioResults": [],
            "scopeIssues": [],
            "testDisciplineIssues": [],
        },
        {
            "status": "pass",
            "criterionResults": [],
            "scenarioResults": [],
            "scopeIssues": [],
            "testDisciplineIssues": [],
        },
    ),
    (
        LOCKOUT,
        "remove-test",
        3,
        {
            "status": "fail",
            "issues": [{"message": "criterion 3: no test covers a locked account"}],
        },
        {"status": "pass", "issues": []},
    ),
    (
        SHIPPING,
        "delete-scenario",
        3,
        {
            "gaps": [{"detail": "negative subtotal branch has no scenario"}],
            "balance_issues": [],
        },
        {"gaps": [], "balance_issues": []},
    ),
)


@pytest.mark.parametrize("seed,mutation,index,reported,missed", GRADED_CASES)
def test_a_generated_label_passes_a_report_of_the_defect_and_fails_one_that_misses_it(
    corpus: Path, seed: str, mutation: str, index: int, reported: dict, missed: dict
) -> None:
    generate(corpus, seed, mutation, index)
    block = only_agent_block(entry_of(corpus, f"{seed}-{mutation}-{index}"))

    assert grade_finding_ids(block, reported) == []
    assert grade_finding_ids(block, missed) != []


@pytest.mark.parametrize("seed", SEEDS)
def test_a_generated_clean_label_passes_an_empty_report_and_fails_a_noisy_one(
    corpus: Path, seed: str
) -> None:
    generate(corpus, seed, "rename")
    block = only_agent_block(entry_of(corpus, f"{seed}-rename"))
    cases = {case[0]: case for case in GRADED_CASES}
    _, _, _, reported, empty = cases[seed]
    noisy = {key: value for key, value in reported.items()}
    findings_key = next(key for key in block["findingFields"] if isinstance(key, str))
    noisy[findings_key] = [{"detail": "invented"}] * (block["maxFindings"] + 1)

    assert grade_finding_ids(block, empty) == []
    assert grade_finding_ids(block, noisy) != []


def test_rename_changes_whole_words_only() -> None:
    tree = {"a.py": "RATES = 1\nRATES_EXTRA = RATES\n# PRIORITY_RATES\n"}

    RenameIdentifier("RATES", "RATE_BY_COUNTRY").apply(tree)

    assert (
        tree["a.py"]
        == "RATE_BY_COUNTRY = 1\nRATES_EXTRA = RATE_BY_COUNTRY\n# PRIORITY_RATES\n"
    )
