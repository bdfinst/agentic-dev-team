"""The fixture generator turns a clean seed fixture into a labelled derivative.

`scripts/eval_fixture_gen.py` mutates a clean seed in `evals/fixtures` and writes
the derived fixture plus its `evals/expected` entry. These tests run the CLI on
temp-dir copies of the real clean seeds and never touch the real corpus; the
last section reads the real corpus to prove its generated fixtures still match
the generator.
"""

from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_fixture_coverage import TARGET_AGENTS
from eval_fixture_gen import main as generator_main
from eval_fixture_gen_lib.core import (
    SEEDS as PROFILES,
)
from eval_fixture_gen_lib.core import (
    DropLines,
    Generated,
    MutationError,
    RemoveBlock,
    RenameIdentifier,
    Replace,
    SeedProfile,
    Target,
    build_entry,
    load_tree,
    regenerate_derived_files,
    write_generated,
)
from eval_fixture_gen_lib.core import generate as generate_fixture
from eval_fixture_gen_lib.mutations_code import (
    a11y_family,
    design,
    js_design,
    provenance_family,
    reactivity,
    refactor_family,
    runtime,
    setup_family,
    smell,
    sql_family,
    surface,
    tests_family,
    token_sites,
)
from eval_graders.finding_ids import grade_finding_ids

GENERATOR = REPO_ROOT / "scripts" / "eval_fixture_gen.py"
GENERATOR_NAME = "scripts/eval_fixture_gen.py"
GRADER = REPO_ROOT / "scripts" / "eval_grade.py"
REAL_FIXTURES = REPO_ROOT / "evals" / "fixtures"
REAL_EXPECTED = REPO_ROOT / "evals" / "expected"

PAGINATION = "srv-clean-pagination"  # spec-reviewer seed
LOCKOUT = "spec-all-criteria-met"  # spec-compliance-review seed
SHIPPING = "gqc-clean-shipping-fee"  # gherkin-quality-critic seed
RESERVATION = "srv-clean-stock-reservation"  # second spec-reviewer seed
LOYALTY = "gqc-clean-loyalty-redemption"  # second gherkin-quality-critic seed
SEEDS = (PAGINATION, LOCKOUT, SHIPPING, RESERVATION, LOYALTY)

# The plan-critic seeds; none has a `rename`, so they stay out of SEEDS.
USERNAME = "pra-clean-username-rules"  # plan-review-acceptance
WAVES = "prp-clean-independent-waves"  # plan-review-parallelization
PRUNING = "pru-clean-partition-pruning"  # plan-review-ux
PORTS = "prd-clean-follows-ports"  # plan-review-design
WEBHOOK = "prs-clean-webhook-retry"  # plan-review-strategic
USAGE = "prp-clean-usage-report"  # second plan-review-parallelization seed
CARDS = "prp-clean-notification-cards"  # third plan-review-parallelization seed
GIFT = "prd-clean-gift-card-ports"  # second plan-review-design seed
CATALOG = "prs-clean-catalog-cache"  # second plan-review-strategic seed
PLAN_SEEDS = (USERNAME, WAVES, PRUNING, PORTS, WEBHOOK, USAGE, CARDS, GIFT, CATALOG)

PAGINATION_TESTS = "tests/test_history_pagination.py"
LOCKOUT_TEST_FILE = "tests/lockout.test.ts"
SHIPPING_FEATURE = "features/shipping_fee.feature"
RESERVATION_TESTS = "tests/test_reservations.py"
REDEMPTION_FEATURE = "features/redemption.feature"


@pytest.fixture
def corpus(tmp_path: Path) -> Path:
    """A temp corpus holding only the clean seeds, minus bytecode caches."""
    fixtures, expected = tmp_path / "fixtures", tmp_path / "expected"
    fixtures.mkdir()
    expected.mkdir()
    for seed in SEEDS + PLAN_SEEDS:
        shutil.copytree(
            REAL_FIXTURES / seed,
            fixtures / seed,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        shutil.copy(REAL_EXPECTED / f"{seed}.json", expected / f"{seed}.json")
    return tmp_path


def _generator_argv(
    corpus: Path, seed: str, mutation: str, index: int | None
) -> list[str]:
    argv = [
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
        argv += ["--index", str(index)]
    return argv


def generate(
    corpus: Path, seed: str, mutation: str, index: int | None = None
) -> subprocess.CompletedProcess:
    """Run the generator's `main` in this process.

    A fresh interpreter pays seconds of import-time site analysis per run, and
    this module already imports the generator, so the import is paid once per
    worker. `generate_in_fresh_process` keeps one real-process check.
    """
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = generator_main(_generator_argv(corpus, seed, mutation, index))
        except SystemExit as exit_request:
            code = exit_request.code if isinstance(exit_request.code, int) else 1
    return subprocess.CompletedProcess(
        ["eval_fixture_gen", seed, mutation], code, out.getvalue(), err.getvalue()
    )


def generate_in_fresh_process(
    corpus: Path,
    seed: str,
    mutation: str,
    index: int | None = None,
    hash_seed: str = "0",
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            str(GENERATOR),
            *_generator_argv(corpus, seed, mutation, index),
        ],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PYTHONHASHSEED": hash_seed},
    )


def generate_ok(
    corpus: Path, seed: str, mutation: str, index: int | None = None
) -> subprocess.CompletedProcess:
    result = generate(corpus, seed, mutation, index)
    assert result.returncode == 0, f"{seed} {mutation} {index} failed:\n{result.stderr}"
    return result


def snapshot(corpus: Path) -> dict[str, bytes]:
    return {
        path.relative_to(corpus).as_posix(): path.read_bytes()
        for path in sorted(corpus.rglob("*"))
        if path.is_file()
    }


def expect_failure(
    corpus: Path,
    seed: str,
    mutation: str,
    index: int | None,
    *fragments: str,
    returncode: int = 1,
) -> subprocess.CompletedProcess:
    """Run the generator, expect a clean refusal, and check it wrote nothing."""
    before = snapshot(corpus)

    result = generate(corpus, seed, mutation, index)

    assert result.returncode == returncode, result.stdout + result.stderr
    assert "Traceback" not in result.stderr
    if returncode == 1:
        assert result.stderr.startswith("eval_fixture_gen:"), result.stderr
    for fragment in fragments:
        assert fragment in result.stderr, f"{fragment!r} not in {result.stderr!r}"
    assert result.stdout == ""
    assert snapshot(corpus) == before, "a failed run changed the corpus"
    return result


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


def stem_of(seed: str, mutation: str, index: int | None) -> str:
    return f"{seed}-{mutation}-{index}" if index is not None else f"{seed}-{mutation}"


def assert_valid_python(tree: dict[str, str]) -> None:
    for path, text in tree.items():
        if path.endswith(".py"):
            ast.parse(text, filename=path)


def assert_no_blank_runs(path: str, text: str) -> None:
    assert text.endswith("\n"), path
    assert not text.endswith("\n\n"), f"{path} ends in a blank line"
    assert "\n\n\n\n" not in text, f"{path} has three blank lines in a row"


class Planted(NamedTuple):
    finding_id: str
    locator: str  # the text a mutation removes from the seed
    report: str  # what a reviewer reports when it finds the defect


# seed -> (mutation, {index: the defect that mutation plants})
PLANTED = {
    PAGINATION: (
        "remove-test",
        {
            3: Planted(
                "ac1-2c-out-of-range-untested",
                "test_out_of_range_arguments_raise",
                "AC1.2c: no test raises ValueError for an out-of-range page or page_size",
            ),
        },
    ),
    LOCKOUT: (
        "remove-test",
        {
            1: Planted(
                "session-on-correct-password-untested",
                "returns a session for the correct password",
                "criterion 1: no test shows that the correct password returns a session",
            ),
            2: Planted(
                "fifth-failure-lock-untested",
                "locks the account on the fifth consecutive wrong password",
                "criterion 2: no test that the fifth consecutive wrong password locks the account",
            ),
            3: Planted(
                "locked-account-refusal-untested",
                "refuses the correct password on a locked account",
                "criterion 3: no test that a locked account refuses the correct password",
            ),
            4: Planted(
                "failed-login-reset-untested",
                "resets the failed-login count after a successful login",
                "criterion 4: no test that a successful login resets the failed-login count to zero",
            ),
        },
    ),
    SHIPPING: (
        "delete-scenario",
        {
            1: Planted(
                "flat-rate-branch-uncovered",
                "Scenario Outline: Flat rate below the free-shipping threshold",
                "no scenario covers the flat rate below the free-shipping threshold",
            ),
            2: Planted(
                "free-shipping-threshold-uncovered",
                "Scenario: Free shipping at the threshold",
                "no scenario shows a subtotal exactly at the threshold getting free shipping",
            ),
            3: Planted(
                "negative-subtotal-uncovered",
                "Scenario: Negative subtotal is rejected",
                "no scenario rejects a negative subtotal (subtotal < 0 raises)",
            ),
            4: Planted(
                "unsupported-country-uncovered",
                "Scenario: Unsupported country is rejected",
                "no scenario rejects an unsupported country (not in RATES raises UnsupportedCountry)",
            ),
        },
    ),
    RESERVATION: (
        "remove-test",
        {
            1: Planted(
                "ac2-1a-stock-reduction-untested",
                "test_reservation_reduces_available_stock",
                "AC2.1a: no test shows that a reservation of 3 leaves 7 units available",
            ),
            2: Planted(
                "ac2-1b-oversized-reservation-untested",
                "test_reservation_larger_than_stock_is_refused",
                "AC2.1b: no test shows that reserving 11 of 10 raises InsufficientStock",
            ),
            3: Planted(
                "ac2-1c-minimum-quantity-untested",
                "test_zero_quantity_is_refused",
                "AC2.1c: no test raises ValueError for a zero quantity",
            ),
        },
    ),
    LOYALTY: (
        "delete-scenario",
        {
            1: Planted(
                "discount-cap-uncovered",
                "Scenario: Discount is capped at the order total",
                "no scenario shows the discount capped at the order total when more points are redeemed than the order costs",
            ),
            2: Planted(
                "below-minimum-redemption-uncovered",
                "Scenario: Redemption below the minimum is rejected",
                "no scenario rejects a redemption below the minimum (points < MIN_REDEMPTION_POINTS raises ValueError)",
            ),
            3: Planted(
                "insufficient-points-uncovered",
                "Scenario: Redemption above the balance is rejected",
                "no scenario rejects redeeming more points than the balance (points > balance raises InsufficientPoints)",
            ),
        },
    ),
}

# Findings a reviewer could report about something else entirely; each uses
# words a loose keyword label would take for a planted defect.
UNRELATED = {
    PAGINATION: "AC1.1: the page_size default is not documented",
    LOCKOUT: "step naming is inconsistent between the session setup and the reset helper",
    SHIPPING: "the Examples table generates near-duplicate rows; the threshold wording is vague; the negative column header is unclear; the country column is unlabeled",
    RESERVATION: "AC2.1: the Reservation dataclass is not documented",
    LOYALTY: "the scenario titles are vague and the new-balance wording is unclear",
}


def _pagination_report(findings: list[str], status: str) -> dict:
    return {
        "status": status,
        "criterionResults": [
            {"result": "partial", "evidence": text} for text in findings
        ],
        "scenarioResults": [],
        "scopeIssues": [],
        "testDisciplineIssues": [],
    }


def _lockout_report(findings: list[str], status: str) -> dict:
    return {"status": status, "issues": [{"message": text} for text in findings]}


def _shipping_report(findings: list[str], status: str) -> dict:
    # The critic has no verdict field, so `status` has nothing to say here.
    del status
    return {"gaps": [{"detail": text} for text in findings], "balance_issues": []}


REPORT = {
    PAGINATION: _pagination_report,
    LOCKOUT: _lockout_report,
    SHIPPING: _shipping_report,
    RESERVATION: _pagination_report,
    LOYALTY: _shipping_report,
}

# Every (seed, index) a mutation can label, and those with a sibling label.
LABELLED = [(seed, index) for seed, (_, cases) in PLANTED.items() for index in cases]
HAS_SIBLING = [(seed, index) for seed, index in LABELLED if len(PLANTED[seed][1]) > 1]

MUTATIONS_UNDER_TEST = (
    (PAGINATION, "remove-test", 3),
    (LOCKOUT, "remove-test", 2),
    (SHIPPING, "delete-scenario", 3),
    (PAGINATION, "rename", None),
    (LOCKOUT, "rename", None),
    (SHIPPING, "rename", None),
    (RESERVATION, "remove-test", 2),
    (RESERVATION, "rename", None),
    (LOYALTY, "delete-scenario", 2),
    (LOYALTY, "rename", None),
    (USERNAME, "vague-criterion", 1),
    (WAVES, "same-wave-file", 1),
    (WAVES, "same-wave-file", 2),
    (USAGE, "same-wave-file", 1),
    (USAGE, "same-wave-file", 2),
    (CARDS, "same-wave-file", 1),
    (CARDS, "same-wave-file", 2),
    (PRUNING, "destructive-no-confirm", None),
    (PORTS, "cross-layer-step", None),
    (GIFT, "cross-layer-step", None),
    (WEBHOOK, "unrelated-slice", None),
    (CATALOG, "unrelated-slice", None),
)

RENAMES = {
    PAGINATION: ("MAX_PAGE_SIZE", "PAGE_SIZE_LIMIT"),
    LOCKOUT: ("MAX_FAILED_LOGINS", "LOCKOUT_THRESHOLD"),
    SHIPPING: ("RATES", "RATE_BY_COUNTRY"),
    RESERVATION: ("MIN_RESERVATION_QTY", "MINIMUM_QUANTITY"),
    LOYALTY: ("MIN_REDEMPTION_POINTS", "MINIMUM_REDEMPTION"),
}


# --- the derived fixtures ------------------------------------------------------


def test_spec_reviewer_remove_test_labels_the_untested_criterion(corpus: Path) -> None:
    result = generate_ok(corpus, PAGINATION, "remove-test", 3)
    stem = f"{PAGINATION}-remove-test-3"
    planted = PLANTED[PAGINATION][1][3]

    assert result.stdout.strip() == stem
    entry = entry_of(corpus, stem)
    block = only_agent_block(entry)
    assert entry["fixture"] == stem
    assert entry["applicableAgents"] == ["spec-reviewer"]
    assert block["expectedStatus"] == "fail"
    (finding,) = block["expectedFindingIds"]
    assert finding["id"] == planted.finding_id
    assert "AC1.2c" in finding["anyOf"]
    assert block["_calibration"]["source"] == "generated"
    assert block["_calibration"]["generator"] == GENERATOR_NAME
    assert block["_calibration"]["mutation"] == "remove-test:3"
    assert block["_calibration"]["seed"] == PAGINATION

    tree = read_tree(corpus / "fixtures" / stem)
    seed_tree = read_tree(corpus / "fixtures" / PAGINATION)
    assert planted.locator in seed_tree[PAGINATION_TESTS]
    assert tree.keys() == seed_tree.keys()
    for name, text in tree.items():
        assert planted.locator not in text, name
    assert "test_first_page_is_newest_first" in tree[PAGINATION_TESTS]
    assert "test_first_page_is_newest_first" in tree["diff.patch"]
    assert_valid_python({PAGINATION_TESTS: tree[PAGINATION_TESTS]})
    for path in (PAGINATION_TESTS, "diff.patch"):
        assert "parametrize" not in tree[path], path
        assert_no_blank_runs(path, tree[path])


def test_remove_test_rewrites_the_evidence_to_match_the_remaining_tests(
    corpus: Path,
) -> None:
    generate_ok(corpus, PAGINATION, "remove-test", 3)
    seed_evidence = read_tree(corpus / "fixtures" / PAGINATION)["evidence.md"]
    tree = read_tree(corpus / "fixtures" / f"{PAGINATION}-remove-test-3")
    evidence = tree["evidence.md"]

    # Removing the parametrized test drops one case per RED line that names it.
    dropped = seed_evidence.count(f"::{PLANTED[PAGINATION][1][3].locator}[")
    assert dropped > 0
    passed = lambda text: [int(n) for n in re.findall(r"(\d+) passed in", text)]
    failed = lambda text: [int(n) for n in re.findall(r"(\d+) failed", text)]
    # Seed passed counts, in file order: RED (1), GREEN (6), suite (211).
    red_passed, green_passed, suite_passed = passed(seed_evidence)
    (red_failed,) = failed(seed_evidence)

    assert failed(evidence) == [red_failed - dropped]
    assert passed(evidence) == [
        red_passed,
        green_passed - dropped,
        suite_passed - dropped,
    ]
    assert tree[PAGINATION_TESTS].count("def test_") == green_passed - dropped
    lines = evidence.splitlines()
    assert "FF." in lines and "..." in lines
    assert "FF.FFF" not in evidence
    assert "......" not in evidence
    assert PLANTED[PAGINATION][1][3].locator not in evidence


def assert_hunk_counts_match_added_lines(diff: str) -> None:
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


def test_remove_test_keeps_the_diff_hunk_count_consistent(corpus: Path) -> None:
    generate_ok(corpus, PAGINATION, "remove-test", 3)
    diff = read_tree(corpus / "fixtures" / f"{PAGINATION}-remove-test-3")["diff.patch"]

    assert_hunk_counts_match_added_lines(diff)


@pytest.mark.parametrize("seed", SEEDS)
def test_rename_yields_a_clean_label_and_only_renames(corpus: Path, seed: str) -> None:
    old, new = RENAMES[seed]
    result = generate_ok(corpus, seed, "rename")
    stem = f"{seed}-rename"

    assert result.stdout.strip() == stem
    entry = entry_of(corpus, stem)
    block = only_agent_block(entry)
    assert entry["fixture"] == stem
    assert block.get("expectedStatus", "pass") == "pass"
    assert block["clean"] is True
    assert block["expectedFindingIds"] == []
    assert block["_calibration"]["generator"] == GENERATOR_NAME
    assert block["_calibration"]["mutation"] == "rename"
    assert block["_calibration"]["seed"] == seed

    seed_tree = read_tree(corpus / "fixtures" / seed)
    tree = read_tree(corpus / "fixtures" / stem)
    assert tree.keys() == seed_tree.keys()
    assert tree != seed_tree
    assert old not in "".join(tree.values())
    assert {name: text.replace(new, old) for name, text in tree.items()} == seed_tree
    assert_valid_python(tree)


@pytest.mark.parametrize("criterion", sorted(PLANTED[LOCKOUT][1]))
def test_spec_compliance_remove_test_labels_the_untested_criterion(
    corpus: Path, criterion: int
) -> None:
    planted = PLANTED[LOCKOUT][1][criterion]
    result = generate_ok(corpus, LOCKOUT, "remove-test", criterion)
    stem = f"{LOCKOUT}-remove-test-{criterion}"

    assert result.stdout.strip() == stem
    entry = entry_of(corpus, stem)
    block = only_agent_block(entry)
    assert entry["fixture"] == stem
    assert entry["applicableAgents"] == ["spec-compliance-review"]
    assert block["grader"] == "finding_ids"
    assert block["expectedStatus"] == "fail"
    assert block["findingFields"] == ["issues"]
    (finding,) = block["expectedFindingIds"]
    assert finding["id"] == planted.finding_id
    assert block["_calibration"]["generator"] == GENERATOR_NAME
    assert block["_calibration"]["mutation"] == f"remove-test:{criterion}"
    assert block["_calibration"]["seed"] == LOCKOUT

    seed_tree = read_tree(corpus / "fixtures" / LOCKOUT)
    tree = read_tree(corpus / "fixtures" / stem)
    seed_tests, tests = seed_tree[LOCKOUT_TEST_FILE], tree[LOCKOUT_TEST_FILE]
    assert planted.locator in seed_tests
    assert planted.locator not in tests
    kept = [p.locator for p in PLANTED[LOCKOUT][1].values() if p is not planted]
    assert all(title in tests for title in kept)
    assert tests.count("  it(") == seed_tests.count("  it(") - 1
    assert tests.count("{") == tests.count("}"), "a block was cut mid-way"
    assert tree.keys() == seed_tree.keys()


@pytest.mark.parametrize("branch", sorted(PLANTED[SHIPPING][1]))
def test_gherkin_critic_delete_scenario_labels_the_uncovered_branch(
    corpus: Path, branch: int
) -> None:
    planted = PLANTED[SHIPPING][1][branch]
    result = generate_ok(corpus, SHIPPING, "delete-scenario", branch)
    stem = f"{SHIPPING}-delete-scenario-{branch}"

    assert result.stdout.strip() == stem
    entry = entry_of(corpus, stem)
    block = only_agent_block(entry)
    assert entry["fixture"] == stem
    assert entry["applicableAgents"] == ["gherkin-quality-critic"]
    assert "expectedStatus" not in block, "the critic has no verdict field"
    (finding,) = block["expectedFindingIds"]
    assert finding["id"] == planted.finding_id
    assert block["_calibration"]["generator"] == GENERATOR_NAME
    assert block["_calibration"]["mutation"] == f"delete-scenario:{branch}"
    assert block["_calibration"]["seed"] == SHIPPING

    seed_tree = read_tree(corpus / "fixtures" / SHIPPING)
    tree = read_tree(corpus / "fixtures" / stem)
    assert planted.locator in seed_tree[SHIPPING_FEATURE]
    assert planted.locator not in tree[SHIPPING_FEATURE]
    for other in PLANTED[SHIPPING][1].values():
        if other is not planted:
            assert other.locator in tree[SHIPPING_FEATURE]
    assert tree[SHIPPING_FEATURE].startswith("# Derived from:")
    assert_no_blank_runs(SHIPPING_FEATURE, tree[SHIPPING_FEATURE])
    assert tree["pricing/shipping_fee.py"] == seed_tree["pricing/shipping_fee.py"]
    assert_valid_python(tree)


@pytest.mark.parametrize("criterion", sorted(PLANTED[RESERVATION][1]))
def test_stock_reservation_remove_test_drops_the_test_from_every_file_and_recounts(
    corpus: Path, criterion: int
) -> None:
    planted = PLANTED[RESERVATION][1][criterion]
    generate_ok(corpus, RESERVATION, "remove-test", criterion)
    stem = f"{RESERVATION}-remove-test-{criterion}"

    entry = entry_of(corpus, stem)
    block = only_agent_block(entry)
    assert entry["applicableAgents"] == ["spec-reviewer"]
    assert block["expectedStatus"] == "fail"
    (finding,) = block["expectedFindingIds"]
    assert finding["id"] == planted.finding_id
    assert block["_calibration"]["mutation"] == f"remove-test:{criterion}"
    assert block["_calibration"]["seed"] == RESERVATION

    seed_tree = read_tree(corpus / "fixtures" / RESERVATION)
    tree = read_tree(corpus / "fixtures" / stem)
    assert tree.keys() == seed_tree.keys()
    assert planted.locator in seed_tree[RESERVATION_TESTS]
    for name, text in tree.items():
        assert planted.locator not in text, name
    kept = [p.locator for p in PLANTED[RESERVATION][1].values() if p is not planted]
    for locator in kept:
        for path in (RESERVATION_TESTS, "diff.patch"):
            assert locator in tree[path], (locator, path)
        assert f"::{locator} " in tree["evidence.md"]
    assert tree[RESERVATION_TESTS].count("def test_") == len(kept)
    assert_valid_python({RESERVATION_TESTS: tree[RESERVATION_TESTS]})
    assert_no_blank_runs(RESERVATION_TESTS, tree[RESERVATION_TESTS])
    assert_no_blank_runs("diff.patch", tree["diff.patch"])
    assert_hunk_counts_match_added_lines(tree["diff.patch"])
    evidence = tree["evidence.md"]
    assert "FF\n" in evidence and "FFF" not in evidence
    assert "2 failed in" in evidence and "3 failed" not in evidence
    assert "..\n2 passed in" in evidence and "3 passed in" not in evidence
    assert "186 passed" in evidence and "187 passed" not in evidence


@pytest.mark.parametrize("branch", sorted(PLANTED[LOYALTY][1]))
def test_loyalty_delete_scenario_removes_only_the_named_scenario(
    corpus: Path, branch: int
) -> None:
    planted = PLANTED[LOYALTY][1][branch]
    generate_ok(corpus, LOYALTY, "delete-scenario", branch)
    stem = f"{LOYALTY}-delete-scenario-{branch}"

    block = only_agent_block(entry_of(corpus, stem))
    (finding,) = block["expectedFindingIds"]
    assert finding["id"] == planted.finding_id
    assert block["_calibration"]["seed"] == LOYALTY

    seed_tree = read_tree(corpus / "fixtures" / LOYALTY)
    tree = read_tree(corpus / "fixtures" / stem)
    assert planted.locator in seed_tree[REDEMPTION_FEATURE]
    assert planted.locator not in tree[REDEMPTION_FEATURE]
    for other in PLANTED[LOYALTY][1].values():
        if other is not planted:
            assert other.locator in tree[REDEMPTION_FEATURE]
    assert "Scenario: Points are exchanged for a discount" in tree[REDEMPTION_FEATURE]
    assert tree[REDEMPTION_FEATURE].startswith("# Derived from:")
    assert_no_blank_runs(REDEMPTION_FEATURE, tree[REDEMPTION_FEATURE])
    assert tree["loyalty/redeem.py"] == seed_tree["loyalty/redeem.py"]


@pytest.mark.parametrize("seed,mutation,index", MUTATIONS_UNDER_TEST)
def test_generation_is_byte_identical_on_rerun_and_drops_stale_files(
    corpus: Path, tmp_path_factory, seed: str, mutation: str, index: int | None
) -> None:
    elsewhere = tmp_path_factory.mktemp("second-corpus") / "corpus"
    shutil.copytree(corpus, elsewhere)
    fixture_dir = corpus / "fixtures" / stem_of(seed, mutation, index)

    generate_ok(corpus, seed, mutation, index)
    first = snapshot(corpus)
    (fixture_dir / "stale.txt").write_text("left by an earlier run\n")
    generate_ok(corpus, seed, mutation, index)
    assert not (fixture_dir / "stale.txt").exists()
    assert snapshot(corpus) == first, "rerun in the same corpus changed bytes"

    generate_ok(elsewhere, seed, mutation, index)
    assert snapshot(elsewhere) == first, "a fresh corpus produced different bytes"


def test_two_fresh_processes_with_different_hash_seeds_write_the_same_bytes(
    tmp_path_factory, corpus: Path
) -> None:
    seed, mutation, index = MUTATIONS_UNDER_TEST[0]
    other = tmp_path_factory.mktemp("other-process-corpus") / "corpus"
    shutil.copytree(corpus, other)

    for target, hash_seed in ((corpus, "1"), (other, "2")):
        done = generate_in_fresh_process(target, seed, mutation, index, hash_seed)
        assert done.returncode == 0, done.stderr

    assert snapshot(corpus) == snapshot(other)


def test_generated_entries_pass_the_corpus_check(corpus: Path) -> None:
    for seed, mutation, index in MUTATIONS_UNDER_TEST:
        generate_ok(corpus, seed, mutation, index)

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
    # The copied seeds plus one derived entry per mutation run above.
    valid = len(SEEDS) + len(PLAN_SEEDS) + len(MUTATIONS_UNDER_TEST)
    assert f"Eval corpus OK: {valid} expected fixtures valid" in (
        result.stdout + result.stderr
    )


# --- what the generator refuses -------------------------------------------------

REFUSALS = (
    pytest.param(
        "no-such-seed", "remove-test", 1, 1, "no mutation profile", id="unknown-seed"
    ),
    pytest.param(
        PAGINATION,
        "delete-scenario",
        1,
        1,
        "not defined for this seed",
        id="mutation-not-defined-for-seed",
    ),
    pytest.param(
        PAGINATION,
        "remove-test",
        None,
        1,
        "needs --index",
        id="remove-test-without-index",
    ),
    pytest.param(
        PAGINATION, "rename", 1, 1, "takes no --index", id="rename-with-index"
    ),
    pytest.param(
        PAGINATION, "remove-test", 0, 1, "criterion 0 does not exist", id="index-zero"
    ),
    pytest.param(
        PAGINATION,
        "remove-test",
        -1,
        1,
        "criterion -1 does not exist",
        id="index-negative",
    ),
    pytest.param(
        PAGINATION,
        "remove-test",
        7,
        1,
        "criterion 7 does not exist",
        id="index-past-the-end",
    ),
    pytest.param(
        PAGINATION, "no-such-mutation", 1, 2, "invalid choice", id="unknown-mutation"
    ),
    pytest.param(
        PAGINATION,
        "remove-test",
        1,
        1,
        "another test still asserts this criterion",
        id="criterion-1-blocked",
    ),
    pytest.param(
        PAGINATION,
        "remove-test",
        2,
        1,
        "another test still asserts this criterion",
        id="criterion-2-blocked",
    ),
)


@pytest.mark.parametrize("seed,mutation,index,returncode,fragment", REFUSALS)
def test_a_bad_request_is_refused_cleanly_and_writes_nothing(
    corpus: Path,
    seed: str,
    mutation: str,
    index: int | None,
    returncode: int,
    fragment: str,
) -> None:
    result = expect_failure(
        corpus, seed, mutation, index, fragment, returncode=returncode
    )

    if returncode == 1 and seed in SEEDS:
        assert seed in result.stderr


@pytest.mark.parametrize(
    "damage",
    ["missing-dir", "missing-entry", "invalid-json", "list", "null-agent-block"],
)
def test_a_damaged_seed_is_refused_cleanly_and_writes_nothing(
    corpus: Path, damage: str
) -> None:
    if damage == "missing-dir":
        shutil.rmtree(corpus / "fixtures" / PAGINATION)
    elif damage == "missing-entry":
        (corpus / "expected" / f"{PAGINATION}.json").unlink()
    elif damage == "invalid-json":
        (corpus / "expected" / f"{PAGINATION}.json").write_text("{not json")
    elif damage == "list":
        (corpus / "expected" / f"{PAGINATION}.json").write_text("[]")
    else:
        (corpus / "expected" / f"{PAGINATION}.json").write_text(
            '{"agents": {"spec-reviewer": null}}'
        )

    expect_failure(corpus, PAGINATION, "remove-test", 1, PAGINATION)


def test_generation_refuses_to_overwrite_a_hand_written_fixture(corpus: Path) -> None:
    stem = f"{PAGINATION}-remove-test-3"
    (corpus / "fixtures" / stem).mkdir()
    (corpus / "fixtures" / stem / "keep.md").write_text("hand written\n")
    (corpus / "expected" / f"{stem}.json").write_text('{"fixture": "hand-written"}\n')

    expect_failure(corpus, PAGINATION, "remove-test", 3, stem, "was not generated")


def test_a_fixture_dir_without_an_entry_is_not_taken_for_generated_output(
    corpus: Path,
) -> None:
    stem = f"{PAGINATION}-remove-test-3"
    (corpus / "fixtures" / stem).mkdir()
    (corpus / "fixtures" / stem / "keep.md").write_text("hand written\n")

    expect_failure(corpus, PAGINATION, "remove-test", 3, stem, "was not generated")


# One seed edit cannot find its text any more: (seed, mutation, index, file, text, replacement, message).
DRIFT = (
    pytest.param(
        PAGINATION,
        "remove-test",
        3,
        PAGINATION_TESTS,
        '@pytest.mark.parametrize("page,size"',
        '@pytest.mark.parametrize("p,s"',
        "expected one line starting",
        id="pagination-test-block",
    ),
    pytest.param(
        PAGINATION,
        "remove-test",
        3,
        "diff.patch",
        '+@pytest.mark.parametrize("page,size"',
        '+@pytest.mark.parametrize("p,s"',
        "expected one line starting",
        id="pagination-diff-block",
    ),
    pytest.param(
        PAGINATION,
        "remove-test",
        3,
        "evidence.md",
        "test_out_of_range_arguments_raise",
        "test_other",
        "no line contains",
        id="pagination-evidence-lines",
    ),
    pytest.param(
        PAGINATION,
        "remove-test",
        3,
        "evidence.md",
        "FF.FFF",
        "FF.FFX",
        "expected one occurrence",
        id="pagination-evidence-dots",
    ),
    pytest.param(
        PAGINATION,
        "remove-test",
        3,
        "evidence.md",
        "5 failed, 1 passed",
        "5 failed, 2 passed",
        "expected one occurrence",
        id="pagination-evidence-counts",
    ),
    pytest.param(
        LOCKOUT,
        "remove-test",
        2,
        LOCKOUT_TEST_FILE,
        'it("locks the account on the fifth consecutive wrong password"',
        'it("locks the account on a wrong password"',
        "expected one line starting",
        id="lockout-test-block",
    ),
    pytest.param(
        SHIPPING,
        "delete-scenario",
        3,
        SHIPPING_FEATURE,
        "Scenario: Negative subtotal is rejected",
        "Scenario: Negative subtotal gets rejected",
        "expected one line starting",
        id="shipping-scenario",
    ),
    pytest.param(
        RESERVATION,
        "remove-test",
        2,
        "diff.patch",
        "+def test_reservation_larger_than_stock_is_refused(",
        "+def test_reservation_bigger_than_stock_is_refused(",
        "expected one line starting",
        id="reservation-diff-block",
    ),
    pytest.param(
        RESERVATION,
        "remove-test",
        2,
        "evidence.md",
        "3 failed in",
        "4 failed in",
        "expected one occurrence",
        id="reservation-evidence-counts",
    ),
    pytest.param(
        LOYALTY,
        "delete-scenario",
        1,
        REDEMPTION_FEATURE,
        "Scenario: Discount is capped at the order total",
        "Scenario: Discount gets capped at the order total",
        "expected one line starting",
        id="loyalty-scenario",
    ),
)


@pytest.mark.parametrize("seed,mutation,index,path,old,new,message", DRIFT)
def test_a_seed_that_drifted_fails_naming_the_seed_and_the_edit(
    corpus: Path,
    seed: str,
    mutation: str,
    index: int,
    path: str,
    old: str,
    new: str,
    message: str,
) -> None:
    seed_file = corpus / "fixtures" / seed / path
    text = seed_file.read_text(encoding="utf-8")
    assert old in text
    seed_file.write_text(text.replace(old, new), encoding="utf-8")

    expect_failure(corpus, seed, mutation, index, seed, path, message)


@pytest.mark.parametrize("seed", SEEDS)
def test_a_seed_that_no_longer_uses_the_renamed_identifier_fails(
    corpus: Path, seed: str
) -> None:
    old, _ = RENAMES[seed]
    for path in (corpus / "fixtures" / seed).rglob("*"):
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            path.write_text(
                re.sub(rf"\b{old}\b", "SOMETHING_ELSE", text), encoding="utf-8"
            )

    expect_failure(corpus, seed, "rename", None, seed, "no file uses the identifier")


@pytest.mark.parametrize(
    "damage",
    (
        pytest.param(lambda block: block.pop("issueCount"), id="no-issue-count"),
        pytest.param(
            lambda block: block["issueCount"].pop("max"), id="issue-count-without-max"
        ),
    ),
)
def test_a_seed_with_no_finding_cap_fails_naming_the_seed(corpus: Path, damage) -> None:
    seed_file = corpus / "expected" / f"{LOCKOUT}.json"
    entry = json.loads(seed_file.read_text(encoding="utf-8"))
    damage(only_agent_block(entry))
    seed_file.write_text(json.dumps(entry), encoding="utf-8")

    expect_failure(
        corpus, LOCKOUT, "remove-test", 2, LOCKOUT, "maxFindings", "issueCount"
    )


def test_a_non_text_file_in_the_seed_fails_naming_the_file(corpus: Path) -> None:
    blob = corpus / "fixtures" / PAGINATION / "assets" / "logo.bin"
    blob.parent.mkdir()
    blob.write_bytes(b"\xff\xfe\x00\x80")

    expect_failure(corpus, PAGINATION, "remove-test", 3, PAGINATION, "assets/logo.bin")


def test_bytecode_caches_and_hidden_files_in_the_seed_are_not_copied(
    corpus: Path,
) -> None:
    seed_dir = corpus / "fixtures" / PAGINATION
    (seed_dir / "tests" / "__pycache__").mkdir()
    (seed_dir / "tests" / "__pycache__" / "x.pyc").write_bytes(b"\xff\xfe\x00\x80")
    (seed_dir / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1\xff")
    planted = {"tests/__pycache__/x.pyc", ".DS_Store"}
    seed_files = {
        p.relative_to(seed_dir).as_posix() for p in seed_dir.rglob("*") if p.is_file()
    }

    generate_ok(corpus, PAGINATION, "remove-test", 3)

    derived = corpus / "fixtures" / f"{PAGINATION}-remove-test-3"
    derived_files = {
        p.relative_to(derived).as_posix() for p in derived.rglob("*") if p.is_file()
    }
    assert planted <= seed_files
    assert derived_files == seed_files - planted
    assert not any("__pycache__" in p or ".DS_Store" in p for p in derived_files)
    assert not (derived / "tests" / "__pycache__").exists()


# --- the labels grade the way their mutation says ---------------------------------


@pytest.mark.parametrize("seed,index", LABELLED)
def test_a_label_passes_a_report_of_the_defect_and_fails_one_that_misses_it(
    corpus: Path, seed: str, index: int
) -> None:
    mutation, cases = PLANTED[seed]
    generate_ok(corpus, seed, mutation, index)
    block = only_agent_block(entry_of(corpus, stem_of(seed, mutation, index)))
    report = REPORT[seed]

    assert grade_finding_ids(block, report([cases[index].report], "fail")) == []
    for missed in (report([UNRELATED[seed]], "fail"), report([], "fail")):
        fails = grade_finding_ids(block, missed)
        assert len(fails) == 1 and fails[0].startswith("expectedFindingIds"), fails
        assert cases[index].finding_id in fails[0]


@pytest.mark.parametrize("seed,index", HAS_SIBLING)
def test_a_label_does_not_accept_the_natural_report_of_a_sibling(
    corpus: Path, seed: str, index: int
) -> None:
    mutation, cases = PLANTED[seed]
    generate_ok(corpus, seed, mutation, index)
    block = only_agent_block(entry_of(corpus, stem_of(seed, mutation, index)))

    for other, planted in cases.items():
        if other == index:
            continue
        fails = grade_finding_ids(block, REPORT[seed]([planted.report], "fail"))
        assert len(fails) == 1 and fails[0].startswith("expectedFindingIds"), (
            f"label {index} accepts the report for {other}: {planted.report!r}"
        )


@pytest.mark.parametrize("seed", SEEDS)
def test_a_clean_label_passes_a_report_at_the_cap_and_fails_one_over_it(
    corpus: Path, seed: str
) -> None:
    generate_ok(corpus, seed, "rename")
    block = only_agent_block(entry_of(corpus, f"{seed}-rename"))
    report = REPORT[seed]
    cap = block["maxFindings"]

    assert grade_finding_ids(block, report([], "pass")) == []
    assert grade_finding_ids(block, report(["invented"] * cap, "pass")) == []
    fails = grade_finding_ids(block, report(["invented"] * (cap + 1), "pass"))
    assert len(fails) == 1 and fails[0].startswith("maxFindings"), fails


@pytest.mark.parametrize("seed,mutation,index", MUTATIONS_UNDER_TEST[:3])
def test_a_planted_finding_gets_the_seed_cap_plus_room_for_its_scenario(
    corpus: Path, seed: str, mutation: str, index: int
) -> None:
    seed_block = only_agent_block(entry_of(corpus, seed))
    seed_cap = (
        seed_block["maxFindings"]
        if "maxFindings" in seed_block
        else seed_block["issueCount"]["max"]
    )
    generate_ok(corpus, seed, mutation, index)
    generate_ok(corpus, seed, "rename")

    planted = only_agent_block(entry_of(corpus, stem_of(seed, mutation, index)))
    clean = only_agent_block(entry_of(corpus, f"{seed}-rename"))
    assert clean["maxFindings"] == seed_cap
    assert planted["maxFindings"] == seed_cap + 2


# --- the file-tree edits ---------------------------------------------------------


def test_rename_changes_whole_words_only() -> None:
    tree = {"a.py": "RATES = 1\nRATES_EXTRA = RATES\n# PRIORITY_RATES\n"}

    RenameIdentifier("RATES", "RATE_BY_COUNTRY").apply(tree)

    assert (
        tree["a.py"]
        == "RATE_BY_COUNTRY = 1\nRATES_EXTRA = RATE_BY_COUNTRY\n# PRIORITY_RATES\n"
    )


EDIT_FAILURES = (
    pytest.param(
        RemoveBlock("a.py", "def f"),
        {"a.py": "def f():\n    pass\n\ndef f2():\n    pass\n"},
        "found 2",
        id="remove-block-start-not-unique",
    ),
    pytest.param(
        RemoveBlock("a.py", "def g"),
        {"a.py": "def f():\n    pass\n"},
        "found 0",
        id="remove-block-start-absent",
    ),
    pytest.param(
        RemoveBlock("a.ts", 'it("x"', style="braces"),
        {"a.ts": 'it("x", () => {\n  body();\n'},
        "never closes",
        id="remove-block-never-closes",
    ),
    pytest.param(
        RemoveBlock("d.patch", 'it("x"', style="braces", prefix="+"),
        {"d.patch": '@@ -0,0 +1,2 @@\n+it("x", () => {\n+  body();\n}\n'},
        "never closes",
        id="remove-block-closes-outside-the-embedded-file",
    ),
    pytest.param(
        RemoveBlock("d.patch", "def f", prefix="+"),
        {"d.patch": "+def f():\n+    pass\n"},
        "no hunk header",
        id="remove-block-no-hunk-header",
    ),
    pytest.param(
        RemoveBlock("a.py", "def f"),
        {"a.py": "def f(\n    a,\n):\n    pass\n"},
        "multi-line signature",
        id="remove-block-multi-line-signature",
    ),
    pytest.param(
        RemoveBlock("gone.py", "def f"),
        {"a.py": "x\n"},
        "not in the fixture",
        id="remove-block-missing-file",
    ),
    pytest.param(
        DropLines("a.txt", "zzz"),
        {"a.txt": "a\n"},
        "no line contains",
        id="drop-lines-no-match",
    ),
    pytest.param(
        Replace("a.txt", "zzz", "y"), {"a.txt": "a\n"}, "found 0", id="replace-absent"
    ),
    pytest.param(
        Replace("a.txt", "x", "y"), {"a.txt": "x x\n"}, "found 2", id="replace-twice"
    ),
    pytest.param(
        RenameIdentifier("OLD", "NEW"),
        {"a.txt": "nothing\n"},
        "no file uses the identifier",
        id="rename-no-match",
    ),
)


@pytest.mark.parametrize("edit,tree,fragment", EDIT_FAILURES)
def test_an_edit_that_cannot_apply_raises_and_leaves_the_tree_alone(
    edit, tree: dict[str, str], fragment: str
) -> None:
    before = dict(tree)

    with pytest.raises(MutationError) as raised:
        edit.apply(tree)

    assert fragment in str(raised.value)
    assert tree == before


@pytest.mark.parametrize(
    "following",
    (
        pytest.param("diff --git a/o.py b/o.py", id="next-file"),
        pytest.param("@@ -9,0 +9,1 @@", id="next-hunk"),
        pytest.param(" def kept():", id="context-line"),
        pytest.param(" ", id="blank-context-line"),
    ),
)
def test_a_removed_diff_block_ends_where_the_embedded_file_ends(following: str) -> None:
    tree = {
        "d.patch": (
            "diff --git a/t.py b/t.py\n"
            "@@ -0,0 +1,6 @@\n"
            "+import pytest\n"
            "+\n"
            "+\n"
            '+@pytest.mark.parametrize("a", [1])\n'
            "+def test_x(a):\n"
            "+    assert a\n"
            f"{following}\n"
        )
    }

    RemoveBlock("d.patch", "@pytest.mark.parametrize", prefix="+").apply(tree)

    assert tree["d.patch"] == (
        "diff --git a/t.py b/t.py\n@@ -0,0 +1,1 @@\n+import pytest\n" + following + "\n"
    )


def test_load_tree_skips_hidden_files_and_bytecode_caches(tmp_path: Path) -> None:
    (tmp_path / "keep.txt").write_text("kept\n")
    (tmp_path / ".DS_Store").write_bytes(b"\x00\xff")
    (tmp_path / "sub" / "__pycache__").mkdir(parents=True)
    (tmp_path / "sub" / "__pycache__" / "m.pyc").write_bytes(b"\xff\xfe")
    (tmp_path / ".cache").mkdir()
    (tmp_path / ".cache" / "blob").write_bytes(b"\xff\xfe")

    assert load_tree(tmp_path) == {"keep.txt": "kept\n"}


def test_load_tree_names_a_file_that_is_not_text(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "blob.bin").write_bytes(b"\xff\xfe\x00")

    with pytest.raises(MutationError, match=r"sub/blob\.bin"):
        load_tree(tmp_path)


# --- writing the derived fixture -------------------------------------------------


def _generated(tree: dict[str, str]) -> Generated:
    entry = {"agents": {"a": {"_calibration": {"source": "generated"}}}}
    return Generated("x-rename", tree, entry)


@pytest.fixture
def dirs(tmp_path: Path) -> tuple[Path, Path]:
    fixtures, expected = tmp_path / "fixtures", tmp_path / "expected"
    fixtures.mkdir()
    expected.mkdir()
    return fixtures, expected


def test_a_partial_write_leaves_nothing_behind_to_wedge_the_next_run(
    dirs: tuple[Path, Path],
) -> None:
    fixtures, expected = dirs
    unwritable = {"a": "a file\n", "a/b": "under a file\n"}

    with pytest.raises(MutationError, match="x-rename"):
        write_generated(_generated(unwritable), fixtures, expected)

    assert list(fixtures.iterdir()) == []
    assert list(expected.iterdir()) == []
    write_generated(_generated({"f.txt": "one\n"}), fixtures, expected)
    assert (fixtures / "x-rename" / "f.txt").read_text() == "one\n"


def test_a_failed_entry_write_leaves_no_fixture_behind(tmp_path: Path) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()

    with pytest.raises(MutationError, match="x-rename"):
        write_generated(_generated({"f.txt": "one\n"}), fixtures, tmp_path / "missing")

    assert list(fixtures.iterdir()) == []


@pytest.mark.parametrize("step", ("replace", "rename"))
def test_a_write_that_fails_between_the_entry_and_the_directory_does_not_wedge_a_rerun(
    dirs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    """`replace` puts the entry in place and `rename` the directory; each may fail."""
    fixtures, expected = dirs

    def fail(*_args, **_kwargs):
        raise OSError("disk full")

    with monkeypatch.context() as patched:
        patched.setattr(Path, step, fail)
        with pytest.raises(MutationError, match="disk full"):
            write_generated(_generated({"f.txt": "one\n"}), fixtures, expected)

    write_generated(_generated({"f.txt": "two\n"}), fixtures, expected)
    assert read_tree(fixtures) == {"x-rename/f.txt": "two\n"}
    assert sorted(path.name for path in expected.iterdir()) == ["x-rename.json"]


def test_staging_left_by_a_killed_run_does_not_leak_into_the_fixture(
    dirs: tuple[Path, Path],
) -> None:
    fixtures, expected = dirs
    (fixtures / ".x-rename.staging").mkdir()
    (fixtures / ".x-rename.staging" / "junk.txt").write_text("junk\n")

    write_generated(_generated({"f.txt": "one\n"}), fixtures, expected)

    assert read_tree(fixtures) == {"x-rename/f.txt": "one\n"}


@pytest.mark.skipif(
    os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0,
    reason="needs a POSIX user whose permissions are enforced",
)
def test_an_earlier_output_that_cannot_be_removed_is_reported_not_ignored(
    dirs: tuple[Path, Path],
) -> None:
    fixtures, expected = dirs
    write_generated(_generated({"sub/f.txt": "old\n"}), fixtures, expected)
    locked = fixtures / "x-rename" / "sub"
    locked.chmod(0o500)

    try:
        with pytest.raises(MutationError, match="Permission denied"):
            write_generated(_generated({"f.txt": "new\n"}), fixtures, expected)
    finally:
        locked.chmod(0o700)

    assert sorted(path.name for path in fixtures.iterdir()) == ["x-rename"]
    assert sorted(path.name for path in expected.iterdir()) == ["x-rename.json"]
    assert (locked / "f.txt").read_text() == "old\n"


# --- plan-critic mutations ------------------------------------------------------
# The plan critics are judged on prose, so each label follows from a section of the
# agent's contract. The note names that section and carries the date the user
# confirmed the reading.

AGENTS_DIR = REPO_ROOT / "plugins" / "dev-team" / "agents"
PLAN_SCRIPTS = REPO_ROOT / "plugins" / "dev-team" / "scripts"
CONFIRMED = re.compile(r"Confirmed: \d{4}-\d{2}-\d{2}(?!\w)")


def assert_confirmed(note: str) -> None:
    assert CONFIRMED.search(note), "the note does not carry a Confirmed: <date> entry"


class PlanCase(NamedTuple):
    seed: str
    mutation: str
    index: int | None
    agent: str
    finding_id: str
    status: (
        str | None
    )  # the verdict the label demands; None when the contract fixes none
    blocker: bool  # whether the contract makes the finding a blocker
    keyword: str  # one the label accepts
    contract_heading: str  # a heading of the agent's contract file
    added: str  # text the mutated plan gains
    removed: str  # text the mutated plan loses ("" when it loses none)
    field: str  # the output list a reviewer reports the finding in
    report: str  # how a reviewer reports the planted defect
    unrelated: str  # a finding on the same plan that is not the planted defect
    echo: str  # a finding that uses the added text or a common word of the label
    # but describes a different defect


PLAN_CASES = (
    PlanCase(
        USERNAME,
        "vague-criterion",
        1,
        "plan-review-acceptance",
        "ac1-vague-accepted-username",
        "needs-revision",
        True,
        "created properly",
        "Acceptance Criteria Quality",
        "AC1: A valid username is accepted and the account is created properly.",
        "A username of 3 to 20 characters drawn only from",
        "criteria_issues",
        "AC1 says a valid username is accepted and the account is created properly; two people cannot agree on pass or fail",
        "AC2 and AC3 leave open which error code wins for a name that is both too short and has a bad character",
        "No criterion covers an invalid username that is null or not a string, and AC1 is silent on it",
    ),
    PlanCase(
        WAVES,
        "same-wave-file",
        1,
        "plan-review-parallelization",
        "init-py-same-wave-collision",
        "needs-revision",
        True,
        "__init__.py",
        "Same-wave file overlap (the deterministic signal)",
        "exported from `audit_log/__init__.py`",
        "",
        "issues",
        "Slices 1 and 2 both declare audit_log/__init__.py in wave 1, so concurrent worktrees clobber each other",
        "slice 3 wires the flags but its test does not cover the table output",
        "slice 1 says format_json is exported from audit_log/__init__.py, but no test imports it from the package",
    ),
    PlanCase(
        WAVES,
        "same-wave-file",
        2,
        "plan-review-parallelization",
        "conftest-same-wave-collision",
        "needs-revision",
        True,
        "conftest.py",
        "Same-wave file overlap (the deterministic signal)",
        "sample entries added to `tests/conftest.py`",
        "",
        "issues",
        "Slices 1 and 2 both declare tests/conftest.py in wave 1, so concurrent worktrees clobber each other",
        "slice 3 wires the flags but its test does not cover the table output",
        "slice 1's test builds sample entries in tests/conftest.py but never asserts an entry with a missing field",
    ),
    PlanCase(
        USAGE,
        "same-wave-file",
        1,
        "plan-review-parallelization",
        "usage-init-py-same-wave-collision",
        "needs-revision",
        True,
        "__init__.py",
        "Same-wave file overlap (the deterministic signal)",
        "exported from `usage/__init__.py`",
        "",
        "issues",
        "Slices 1 and 2 both declare usage/__init__.py in wave 1, so concurrent worktrees clobber each other",
        "slice 3 adds the flags but its test never runs the table output",
        "slice 1 says format_csv is exported from usage/__init__.py, but no test imports it from the package",
    ),
    PlanCase(
        USAGE,
        "same-wave-file",
        2,
        "plan-review-parallelization",
        "usage-schema-same-wave-collision",
        "needs-revision",
        True,
        "schema.py",
        "Same-wave file overlap (the deterministic signal)",
        "with the column names kept in `usage/schema.py`",
        "",
        "issues",
        "Slices 1 and 2 both declare usage/schema.py in wave 1, so concurrent worktrees clobber each other",
        "slice 3 adds the flags but its test never runs the table output",
        "slice 1's test reads the column names from usage/schema.py but never asserts a missing column",
    ),
    PlanCase(
        CARDS,
        "same-wave-file",
        1,
        "plan-review-parallelization",
        "styles-css-same-wave-collision",
        "needs-revision",
        True,
        "styles.css",
        "Same-wave file overlap (the deterministic signal)",
        "styled by the rules in `prefs/styles.css`",
        "",
        "issues",
        "Slices 1 and 2 both declare prefs/styles.css in wave 1, so concurrent worktrees clobber each other",
        "slice 3 composes the page but its test never checks the card order for a user with no push topics",
        "slice 1 says the email card is styled by prefs/styles.css, but no test checks a rendered class",
    ),
    PlanCase(
        CARDS,
        "same-wave-file",
        2,
        "plan-review-parallelization",
        "prefs-conftest-same-wave-collision",
        "needs-revision",
        True,
        "conftest.py",
        "Same-wave file overlap (the deterministic signal)",
        "with a user fixture added to `tests/prefs/conftest.py`",
        "",
        "issues",
        "Slices 1 and 2 both declare tests/prefs/conftest.py in wave 1, so concurrent worktrees clobber each other",
        "slice 3 composes the page but its test never checks the card order for a user with no push topics",
        "slice 2 adds a user fixture to tests/prefs/conftest.py but never tests a user with every push topic off",
    ),
    PlanCase(
        PRUNING,
        "destructive-no-confirm",
        None,
        "plan-review-ux",
        "now-drop-without-confirmation",
        "needs-revision",
        True,
        "confirmation prompt",
        "Interaction Quality",
        "with no confirmation prompt",
        "No API, UI, CLI, or customer-visible behavior changes.",
        "issues",
        "AC5: prune-partitions --now drops every expired partition at once with no confirmation prompt and no undo",
        "prune-partitions --now does not say what the operator sees when the database is unreachable",
        "AC5 says --now prints each row count but does not confirm that the printed count matches the rows dropped",
    ),
    PlanCase(
        PORTS,
        "cross-layer-step",
        None,
        "plan-review-design",
        "service-builds-pg-adapter",
        "needs-revision",
        True,
        "PgStockRepository",
        "Dependency Direction",
        "building a `PgStockRepository`",
        "using the injected `StockRepository` exactly as `reserve` does",
        "issues",
        "Step 1.2 has ReservationService.release build a PgStockRepository itself, bypassing the injected StockRepository port",
        "Step 1.1 adds release beside reserve but repeats the quantity check instead of sharing it",
        "Step 1.2 builds a PgStockRepository against a Postgres test database but never says how that database is seeded",
    ),
    PlanCase(
        GIFT,
        "cross-layer-step",
        None,
        "plan-review-design",
        "service-builds-pg-card-repo",
        "needs-revision",
        True,
        "PgGiftCardRepository",
        "Dependency Direction",
        "building a `PgGiftCardRepository`",
        "using the injected `GiftCardRepository` exactly as `redeem` does",
        "issues",
        "Step 1.2 has RedemptionService.top_up build a PgGiftCardRepository itself, bypassing the injected GiftCardRepository port",
        "Step 1.1 adds top_up beside redeem but repeats the amount check instead of sharing it",
        "Step 1.2 builds a PgGiftCardRepository against a Postgres test database but never says how that database is seeded",
    ),
    PlanCase(
        WEBHOOK,
        "unrelated-slice",
        None,
        "plan-review-strategic",
        "dark-theme-unrelated-to-retries",
        None,
        False,
        "dark theme",
        "Scope Assessment",
        "Slice 2: Dark theme for the merchant dashboard",
        "",
        "issues",
        "Slice 2 adds a dark theme to the merchant dashboard, which has nothing to do with retrying webhooks and should be its own plan",
        "the extra worker time per failing delivery is not tied to a measured worker budget",
        "Slice 2's dark theme test never checks that the theme class is removed when the preference changes",
    ),
    PlanCase(
        CATALOG,
        "unrelated-slice",
        None,
        "plan-review-strategic",
        "rating-banner-unrelated-to-caching",
        None,
        False,
        "Rate your delivery",
        "Scope Assessment",
        "Slice 2: Delivery-rating banner on the order confirmation page",
        "",
        "issues",
        "Slice 2 adds a delivery-rating banner to the order confirmation page, which has nothing to do with caching catalog lookups and should be its own plan",
        "the 300-second TTL is not tied to a measured staleness budget",
        "Slice 2's banner test never checks that the banner is hidden on a failed order",
    ),
)


def case_id(case: PlanCase) -> str:
    return stem_of(case.seed, case.mutation, case.index)


def plan_report(block: dict, case: PlanCase, planted: str | None) -> dict:
    """A reviewer output that meets every inherited label and, if given, the planted one."""
    findings: dict[str, list[dict]] = {name: [] for name in block["findingFields"]}
    for expected in block["expectedFindingIds"]:
        if expected["id"] == case.finding_id:
            continue
        groups = [g[0] if isinstance(g, list) else g for g in expected.get("allOf", [])]
        text = " ".join(groups + expected.get("anyOf", [])[:1])
        field = expected.get("fields", block["findingFields"])[0]
        severity = expected.get("severityAnyOf", ["warning"])[0]
        findings[field].append(
            {"issue": text, "description": text, "severity": severity}
        )
    if planted is not None:
        severity = "blocker" if case.blocker else "warning"
        findings[case.field].append(
            {"issue": planted, "description": planted, "severity": severity}
        )
    return {block["statusField"]: case.status or "needs-revision", **findings}


@pytest.mark.parametrize("case", PLAN_CASES, ids=case_id)
def test_a_plan_mutation_labels_the_planted_defect(
    corpus: Path, case: PlanCase
) -> None:
    result = generate_ok(corpus, case.seed, case.mutation, case.index)
    stem = case_id(case)

    assert result.stdout.strip() == stem
    entry = entry_of(corpus, stem)
    block = only_agent_block(entry)
    assert entry["fixture"] == stem
    assert entry["applicableAgents"] == [case.agent]
    assert block["grader"] == "finding_ids"
    if case.status is None:
        assert "expectedStatus" not in block, "the contract fixes no verdict here"
    else:
        assert block["expectedStatus"] == case.status
    assert "clean" not in block
    planted = block["expectedFindingIds"][-1]
    assert planted["id"] == case.finding_id
    assert case.keyword in planted["anyOf"]
    assert ("severityAnyOf" in planted) == case.blocker
    if case.blocker:
        assert planted["severityAnyOf"] == ["blocker"]
    calibration = block["_calibration"]
    assert calibration["source"] == "generated"
    assert calibration["generator"] == GENERATOR_NAME
    assert calibration["mutation"] == (
        f"{case.mutation}:{case.index}" if case.index is not None else case.mutation
    )
    assert calibration["seed"] == case.seed

    seed_plan = read_tree(corpus / "fixtures" / case.seed)["plan.md"]
    plan = read_tree(corpus / "fixtures" / stem)["plan.md"]
    assert case.added in plan and case.added not in seed_plan
    if case.removed:
        assert case.removed in seed_plan and case.removed not in plan


@pytest.mark.parametrize("case", PLAN_CASES, ids=case_id)
def test_a_plan_label_records_its_contract_section_and_confirmation(
    corpus: Path, case: PlanCase
) -> None:
    generate_ok(corpus, case.seed, case.mutation, case.index)
    note = only_agent_block(entry_of(corpus, case_id(case)))["_calibration"]["note"]

    contract = f"plugins/dev-team/agents/{case.agent}.md"
    assert f"Contract: {contract} § {case.contract_heading}." in note
    headings = (REPO_ROOT / contract).read_text(encoding="utf-8").splitlines()
    assert f"### {case.contract_heading}" in headings, "the cited section is not there"
    assert_confirmed(note)


@pytest.mark.parametrize(
    "note",
    (
        "Contract: a.md § B. Confirmed: PENDING.",
        "Contract: a.md § B.",
        "Contract: a.md § B. Confirmed 2026-12-06.",
        "Contract: a.md § B. Confirmed: 2026-12-06x.",
    ),
)
def test_the_confirmation_check_rejects_a_note_without_a_confirmation_date(
    note: str,
) -> None:
    with pytest.raises(AssertionError, match="Confirmed"):
        assert_confirmed(note)


def test_the_confirmation_check_accepts_a_dated_confirmation() -> None:
    assert_confirmed("Contract: a.md § B. Confirmed: 2026-12-06.")


@pytest.mark.parametrize("case", PLAN_CASES, ids=case_id)
def test_a_plan_label_passes_a_report_of_the_defect_and_fails_one_that_misses_it(
    corpus: Path, case: PlanCase
) -> None:
    generate_ok(corpus, case.seed, case.mutation, case.index)
    block = only_agent_block(entry_of(corpus, case_id(case)))

    assert grade_finding_ids(block, plan_report(block, case, case.report)) == []
    for missed in (
        plan_report(block, case, None),
        plan_report(block, case, case.unrelated),
    ):
        fails = grade_finding_ids(block, missed)
        assert len(fails) == 1 and fails[0].startswith("expectedFindingIds"), fails
        assert case.finding_id in fails[0]
    if case.status is None:
        approving = plan_report(block, case, case.report)
        approving[block["statusField"]] = "approve"
        assert grade_finding_ids(block, approving) == [], (
            "the contract fixes no verdict"
        )
    if case.blocker:
        weak = plan_report(block, case, case.report)
        weak[case.field][-1]["severity"] = "warning"
        fails = grade_finding_ids(block, weak)
        assert len(fails) == 1 and case.finding_id in fails[0], fails


def test_a_derivative_that_plants_nothing_cannot_come_from_a_seed_with_findings() -> (
    None
):
    profile = SeedProfile("seeded", "an-agent", targets={})
    seed_entry = {
        "agents": {
            "an-agent": {"expectedFindingIds": [{"id": "known", "anyOf": ["x"]}]}
        }
    }

    with pytest.raises(MutationError, match=r"seeded.*rename.*renames a name"):
        build_entry(
            profile, seed_entry, "seeded-rename", "rename", Target("renames a name")
        )


def test_a_seed_with_findings_keeps_them_beside_the_planted_one(corpus: Path) -> None:
    seed_ids = only_agent_block(entry_of(corpus, USERNAME))["expectedFindingIds"]
    assert len(seed_ids) == 3

    generate_ok(corpus, USERNAME, "vague-criterion", 1)

    block = only_agent_block(entry_of(corpus, f"{USERNAME}-vague-criterion-1"))
    assert block["expectedFindingIds"][:3] == seed_ids
    assert len(block["expectedFindingIds"]) == 4


@pytest.mark.parametrize("case", PLAN_CASES, ids=case_id)
def test_a_plan_label_fails_a_finding_that_only_echoes_the_added_text(
    corpus: Path, case: PlanCase
) -> None:
    generate_ok(corpus, case.seed, case.mutation, case.index)
    block = only_agent_block(entry_of(corpus, case_id(case)))
    echo = plan_report(block, case, case.echo)
    finding = echo[case.field][-1]
    finding["evidence"] = finding["criterion"] = (
        case.added
    )  # the plan's text, quoted back

    fails = grade_finding_ids(block, echo)

    assert len(fails) == 1 and case.finding_id in fails[0], fails


def test_the_vague_criterion_label_does_not_take_ac10_for_ac1(corpus: Path) -> None:
    case = next(c for c in PLAN_CASES if c.seed == USERNAME)
    generate_ok(corpus, case.seed, case.mutation, case.index)
    block = only_agent_block(entry_of(corpus, case_id(case)))

    report = plan_report(block, case, "AC10 is vague and two people cannot agree on it")

    fails = grade_finding_ids(block, report)
    assert len(fails) == 1 and case.finding_id in fails[0], fails


@pytest.mark.parametrize("criterion", (2, 3, 4))
def test_a_criterion_the_seed_already_labels_cannot_be_made_vague(
    corpus: Path, criterion: int
) -> None:
    expect_failure(
        corpus,
        USERNAME,
        "vague-criterion",
        criterion,
        USERNAME,
        f"criterion {criterion}",
        "already labels a finding",
    )


def test_a_vague_criterion_on_a_missing_criterion_fails_and_writes_nothing(
    corpus: Path,
) -> None:
    expect_failure(
        corpus, USERNAME, "vague-criterion", 7, USERNAME, "criterion 7 does not exist"
    )


def test_a_plan_that_drifted_fails_naming_the_seed_and_the_edit(corpus: Path) -> None:
    plan = corpus / "fixtures" / USERNAME / "plan.md"
    plan.write_text(
        plan.read_text(encoding="utf-8").replace("drawn only from", "drawn from"),
        encoding="utf-8",
    )

    expect_failure(
        corpus,
        USERNAME,
        "vague-criterion",
        1,
        USERNAME,
        "plan.md",
        "expected one occurrence",
    )


def run_plan_script(script: str, plan: Path) -> str:
    result = subprocess.run(
        [sys.executable, str(PLAN_SCRIPTS / script), str(plan)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


DERIVED_BY_SCRIPT = {
    "plan_falsifiers.json": "plan_falsifiers.py",
    "plan_waves.json": "plan_waves.py",
}


# The cases whose seed ships a file a plan script writes; the others have none to check.
DERIVED_CASES = [
    case
    for case in PLAN_CASES
    if any((REAL_FIXTURES / case.seed / name).is_file() for name in DERIVED_BY_SCRIPT)
]


def test_the_plan_cases_that_ship_derived_files_are_the_ones_expected() -> None:
    assert {(c.seed, c.index) for c in DERIVED_CASES} == {
        (USERNAME, 1),
        (WAVES, 1),
        (WAVES, 2),
        (USAGE, 1),
        (USAGE, 2),
        (CARDS, 1),
        (CARDS, 2),
    }


@pytest.mark.parametrize("case", DERIVED_CASES, ids=case_id)
def test_a_plan_fixture_derived_files_match_a_fresh_run_of_their_scripts(
    corpus: Path, case: PlanCase
) -> None:
    """Consistency only: the files equal what their scripts print for the mutated plan."""
    generate_ok(corpus, case.seed, case.mutation, case.index)
    seed_tree = read_tree(corpus / "fixtures" / case.seed)
    tree = read_tree(corpus / "fixtures" / case_id(case))
    derived = DERIVED_BY_SCRIPT.keys() & seed_tree.keys()

    assert derived, "this case ships no derived file"
    assert tree.keys() == seed_tree.keys()
    for name in derived:
        assert tree[name].strip(), f"{name} is empty"
        assert tree[name] == run_plan_script(
            DERIVED_BY_SCRIPT[name], corpus / "fixtures" / case_id(case) / "plan.md"
        ), name
    unchanged = seed_tree.keys() - derived - {"plan.md"}
    assert {name: tree[name] for name in unchanged} == {
        name: seed_tree[name] for name in unchanged
    }


@pytest.mark.parametrize("case", DERIVED_CASES, ids=case_id)
def test_a_plan_fixture_derived_files_describe_the_mutated_plan(
    corpus: Path, case: PlanCase
) -> None:
    generate_ok(corpus, case.seed, case.mutation, case.index)
    tree = read_tree(corpus / "fixtures" / case_id(case))

    if "plan_falsifiers.json" in tree:
        falsifiers = json.loads(tree["plan_falsifiers.json"])
        scenarios = re.findall(
            r"(?m)^\s*Scenario(?: Outline)?: (.+?)\s*$", tree["plan.md"]
        )
        assert scenarios, "the mutated plan has no scenario"
        assert [item["scenario"] for item in falsifiers["scenarios"]] == scenarios
        assert falsifiers["missing"] == [] and falsifiers["error"] is None
    if "plan_waves.json" in tree:
        waves = json.loads(tree["plan_waves.json"])
        (collision,) = waves["collisions"]
        assert collision["slices"] == ["1", "2"] and collision["wave"] == 1
        assert collision["file"].endswith(case.keyword)
        assert waves["scope_mismatches"] == []


@pytest.mark.parametrize("case", PLAN_CASES, ids=case_id)
def test_a_mutated_plan_still_passes_the_plan_lint(
    corpus: Path, case: PlanCase
) -> None:
    generate_ok(corpus, case.seed, case.mutation, case.index)

    run_plan_script("plan_lint.py", corpus / "fixtures" / case_id(case) / "plan.md")


@pytest.mark.parametrize(
    "seed,index,shared",
    (
        (WAVES, 1, "audit_log/__init__.py"),
        (WAVES, 2, "tests/conftest.py"),
        (USAGE, 1, "usage/__init__.py"),
        (USAGE, 2, "usage/schema.py"),
        (CARDS, 1, "prefs/styles.css"),
        (CARDS, 2, "tests/prefs/conftest.py"),
    ),
)
def test_a_same_wave_file_mutation_makes_the_wave_script_report_the_collision(
    corpus: Path, seed: str, index: int, shared: str
) -> None:
    generate_ok(corpus, seed, "same-wave-file", index)

    waves = json.loads(
        (
            corpus / "fixtures" / f"{seed}-same-wave-file-{index}" / "plan_waves.json"
        ).read_text(encoding="utf-8")
    )

    assert waves["collisions"] == [{"wave": 1, "slices": ["1", "2"], "file": shared}]
    assert waves["scope_mismatches"] == []
    assert waves["waves"] == [["1", "2"], ["3"]], (
        "the mutation must not re-wave the plan"
    )
    seed_waves = json.loads(
        (corpus / "fixtures" / seed / "plan_waves.json").read_text(encoding="utf-8")
    )
    assert seed_waves["collisions"] == []


@pytest.mark.parametrize("seed", (WAVES, USAGE, CARDS))
def test_a_same_wave_label_does_not_accept_the_report_of_the_other_shared_file(
    corpus: Path, seed: str
) -> None:
    cases = [c for c in PLAN_CASES if c.seed == seed and c.mutation == "same-wave-file"]
    assert len(cases) == 2
    for case, other in ((cases[0], cases[1]), (cases[1], cases[0])):
        generate_ok(corpus, case.seed, case.mutation, case.index)
        block = only_agent_block(entry_of(corpus, case_id(case)))

        fails = grade_finding_ids(block, plan_report(block, case, other.report))

        assert len(fails) == 1 and case.finding_id in fails[0], fails


# --- the files a plan script writes ------------------------------------------------

UNFALSIFIED_PLAN = """### Slice 1: One

**Depends-on:** none
**Files:** `a.py`

```gherkin
Feature: F

  Scenario: Without a falsifier
    Given x
    Then y
```
"""


def test_the_files_a_plan_script_writes_are_rebuilt_from_the_mutated_plan() -> None:
    tree = {
        "plan.md": UNFALSIFIED_PLAN,
        "plan_falsifiers.json": "stale\n",
        "plan_waves.json": "stale\n",
        "notes.md": "kept\n",
    }

    regenerate_derived_files(tree)

    falsifiers = json.loads(tree["plan_falsifiers.json"])
    assert falsifiers["missing"] == [{"slice": "1", "scenario": "Without a falsifier"}]
    assert json.loads(tree["plan_waves.json"])["waves"] == [["1"]]
    assert tree["notes.md"] == "kept\n" and tree["plan.md"] == UNFALSIFIED_PLAN


def test_a_tree_without_a_script_output_file_is_left_alone() -> None:
    tree = {"src.py": "x = 1\n"}  # a spec fixture has no plan at all

    regenerate_derived_files(tree)

    assert tree == {"src.py": "x = 1\n"}


def test_a_plan_the_script_rejects_fails_naming_the_script_and_leaves_the_tree_alone() -> (
    None
):
    tree = {
        "plan.md": UNFALSIFIED_PLAN.replace("none", "9"),
        "plan_falsifiers.json": "stale\n",
        "plan_waves.json": "stale\n",
    }
    before = dict(tree)

    with pytest.raises(MutationError, match=r"plan_waves\.py.*unknown slice"):
        regenerate_derived_files(tree)

    assert tree == before


def test_a_script_output_file_without_a_plan_fails_naming_the_plan() -> None:
    tree = {"plan_waves.json": "stale\n"}

    with pytest.raises(MutationError, match=r"plan\.md: not in the fixture"):
        regenerate_derived_files(tree)

    assert tree == {"plan_waves.json": "stale\n"}


def test_a_seed_plan_the_wave_script_rejects_fails_the_run_and_writes_nothing(
    corpus: Path,
) -> None:
    plan = corpus / "fixtures" / WAVES / "plan.md"
    text = plan.read_text(encoding="utf-8")
    assert "**Depends-on:** none" in text
    plan.write_text(
        text.replace("**Depends-on:** none", "**Depends-on:** 9", 1), encoding="utf-8"
    )

    expect_failure(
        corpus, WAVES, "same-wave-file", 1, WAVES, "plan_waves.py", "unknown slice"
    )


@pytest.mark.parametrize("case", PLAN_CASES, ids=case_id)
def test_a_mutation_adds_no_defect_the_label_does_not_name(
    corpus: Path, case: PlanCase
) -> None:
    """Falsifiers, step coverage and the wave table all stay true to the plan."""
    generate_ok(corpus, case.seed, case.mutation, case.index)
    plan_path = corpus / "fixtures" / case_id(case) / "plan.md"
    plan = plan_path.read_text(encoding="utf-8")

    falsifiers = json.loads(run_plan_script("plan_falsifiers.py", plan_path))
    assert falsifiers["error"] is None and falsifiers["missing"] == []
    criteria = set(re.findall(r"(?m)^- \[ \] (AC\d+):", plan))
    covered = {
        ac
        for line in re.findall(r"(?m)^\*\*Covers\*\*: (.*)$", plan)
        for ac in re.findall(r"AC\d+", line)
    }
    assert criteria == covered
    table = [
        [slice_id.strip() for slice_id in row.split(",")]
        for row in re.findall(r"(?m)^\| \d+ \| ([\d, ]+) \|$", plan)
    ]
    assert table == json.loads(run_plan_script("plan_waves.py", plan_path))["waves"]


def seed_edits(case: PlanCase) -> tuple:
    return PROFILES[case.seed].targets[case.mutation][(case.index or 1) - 1].edits


# Pinned, so an edit deleted from a profile cannot silently drop its drift test.
EDIT_COUNTS = {
    "pra-clean-username-rules-vague-criterion-1": 1,
    "prp-clean-independent-waves-same-wave-file-1": 6,
    "prp-clean-independent-waves-same-wave-file-2": 6,
    "pru-clean-partition-pruning-destructive-no-confirm": 3,
    "prp-clean-usage-report-same-wave-file-1": 6,
    "prp-clean-usage-report-same-wave-file-2": 6,
    "prp-clean-notification-cards-same-wave-file-1": 6,
    "prp-clean-notification-cards-same-wave-file-2": 6,
    "prd-clean-follows-ports-cross-layer-step": 3,
    "prd-clean-gift-card-ports-cross-layer-step": 3,
    "prs-clean-webhook-retry-unrelated-slice": 2,
    "prs-clean-catalog-cache-unrelated-slice": 2,
}

DRIFTS = [
    pytest.param(case, position, id=f"{case_id(case)}-edit-{position}")
    for case in PLAN_CASES
    for position in range(EDIT_COUNTS[case_id(case)])
]


@pytest.mark.parametrize("case", PLAN_CASES, ids=case_id)
def test_every_edit_of_a_plan_mutation_has_a_drift_test(case: PlanCase) -> None:
    assert len(seed_edits(case)) == EDIT_COUNTS[case_id(case)]


@pytest.mark.parametrize("case,position", DRIFTS)
def test_a_plan_seed_that_drifted_fails_at_each_edit_and_writes_nothing(
    corpus: Path, case: PlanCase, position: int
) -> None:
    edit = seed_edits(case)[position]
    seed_file = corpus / "fixtures" / case.seed / edit.path
    text = seed_file.read_text(encoding="utf-8")
    assert text.count(edit.old) == 1, "the seed no longer matches the profile"
    seed_file.write_text(text.replace(edit.old, "DRIFTED"), encoding="utf-8")

    expect_failure(
        corpus,
        case.seed,
        case.mutation,
        case.index,
        case.seed,
        edit.path,
        f"expected one occurrence of {edit.old!r}, found 0",
    )


@pytest.mark.parametrize("case", PLAN_CASES, ids=case_id)
def test_a_planted_plan_finding_gets_the_seed_cap_plus_room_for_its_scenario(
    corpus: Path, case: PlanCase
) -> None:
    seed_cap = only_agent_block(entry_of(corpus, case.seed))["maxFindings"]

    generate_ok(corpus, case.seed, case.mutation, case.index)

    block = only_agent_block(entry_of(corpus, case_id(case)))
    target = PROFILES[case.seed].targets[case.mutation][(case.index or 1) - 1]
    room = 2 if target.cap_allowance is None else target.cap_allowance
    assert block["maxFindings"] == seed_cap + room, (
        "room for the finding and its scenario"
    )


def test_a_cap_raised_after_a_live_run_says_so_in_the_calibration_note(
    corpus: Path,
) -> None:
    generate_ok(corpus, PRUNING, "destructive-no-confirm")

    block = only_agent_block(entry_of(corpus, f"{PRUNING}-destructive-no-confirm"))

    assert block["maxFindings"] == 7
    note = block["_calibration"]["note"]
    assert "raised after a live run" in note
    assert "not measured against a live run" not in note


PLAN_REFUSALS = (
    pytest.param(
        WAVES, "same-wave-file", 3, "shared file 3 does not exist", id="no-third-file"
    ),
    pytest.param(
        WAVES, "same-wave-file", None, "needs --index", id="indexed-without-index"
    ),
    pytest.param(
        PRUNING,
        "destructive-no-confirm",
        1,
        "takes no --index",
        id="unindexed-with-index",
    ),
    pytest.param(
        PORTS, "vague-criterion", 1, "not defined for this seed", id="wrong-seed"
    ),
)


@pytest.mark.parametrize("seed,mutation,index,fragment", PLAN_REFUSALS)
def test_a_bad_plan_mutation_request_is_refused_naming_the_seed(
    corpus: Path, seed: str, mutation: str, index: int | None, fragment: str
) -> None:
    expect_failure(corpus, seed, mutation, index, seed, fragment)


# --- the real corpus -----------------------------------------------------------


def generated_stems() -> list[str]:
    """Stems of the real corpus's generated fixtures, found by `_calibration.source`."""
    return [
        path.stem
        for path in sorted(REAL_EXPECTED.glob("*.json"))
        if any(
            isinstance(block, dict)
            and block.get("_calibration", {}).get("source") == "generated"
            for block in json.loads(path.read_text(encoding="utf-8"))
            .get("agents", {})
            .values()
        )
    ]


def replay_from_calibration(stem: str, fixtures_dir: Path, expected_dir: Path) -> None:
    """Regenerate `stem` from the seed and mutation its own entry records."""
    block = only_agent_block(entry_of_real(stem))
    calibration = block["_calibration"]
    mutation, _, index = calibration["mutation"].partition(":")
    write_generated(
        generate_fixture(
            calibration["seed"],
            mutation,
            int(index) if index else None,
            REAL_FIXTURES,
            REAL_EXPECTED,
        ),
        fixtures_dir,
        expected_dir,
    )


def entry_of_real(stem: str) -> dict:
    return json.loads((REAL_EXPECTED / f"{stem}.json").read_text(encoding="utf-8"))


def bytes_under(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def test_the_real_corpus_holds_generated_fixtures_from_every_clean_seed() -> None:
    seeds = {
        only_agent_block(entry_of_real(stem))["_calibration"]["seed"]
        for stem in generated_stems()
    }

    # Code-family seeds (`lv-*`) come from each family's own seed table, not from
    # the registered profiles, so a seed a family forgot to register fails here.
    code_seeds = (
        {stem for stems in design.SEED_STEMS.values() for stem in stems}
        | {stem for stem, *_ in runtime._CORPUS}
        | {spec.stem for spec in tests_family.SEED_SPECS}
        | {spec.stem for spec in smell.SEED_SPECS}
        | {
            seed.stem
            for seeds in (js_design.JS_FP_SEEDS, js_design.COMPONENT_SEEDS)
            for seed in seeds
        }
        | {
            spec.stem
            for table in (surface._SECURITY_SITES, surface._DOC_SITES)
            for spec in surface.parse_surface_sites(table)
        }
        | {spec.stem for spec in surface.parse_surface_sites(a11y_family._A11Y_SITES)}
        | set(provenance_family.seed_specs(provenance_family._PROVENANCE_SITES))
        | {spec.stem for spec in surface.parse_surface_sites(token_sites.TOKEN_SITES)}
        | {
            spec.stem
            for table in (
                reactivity._REACT_SITES,
                reactivity._VUE_SITES,
                reactivity._ANGULAR_SITES,
            )
            for spec in reactivity.parse_reactivity_sites(table)
        }
        | {
            spec.stem
            for spec in sql_family.parse_reactivity_sites(sql_family._SQL_SITES)
        }
        | {
            spec.stem
            for spec in setup_family.parse_setup_sites(setup_family._SETUP_SITES)
        }
        | {
            spec.stem
            for spec in refactor_family.parse_surface_sites(
                refactor_family._REFACTOR_SITES
            )
        }
    )

    assert set(SEEDS) | set(PLAN_SEEDS) | code_seeds <= seeds
    assert set(PROFILES) == set(SEEDS) | set(PLAN_SEEDS) | code_seeds, (
        "a seed profile this file does not know has no test coverage"
    )


@pytest.mark.parametrize("stem", generated_stems())
def test_a_generated_fixture_in_the_real_corpus_matches_a_fresh_run_of_the_generator(
    stem: str, tmp_path: Path
) -> None:
    fixtures, expected = tmp_path / "fixtures", tmp_path / "expected"
    fixtures.mkdir()
    expected.mkdir()

    replay_from_calibration(stem, fixtures, expected)

    assert bytes_under(fixtures / stem) == bytes_under(REAL_FIXTURES / stem), (
        f"{stem}: regenerate it with scripts/eval_fixture_gen.py; never edit it by hand"
    )
    assert (expected / f"{stem}.json").read_bytes() == (
        REAL_EXPECTED / f"{stem}.json"
    ).read_bytes()


def hard_markers(agents) -> list[tuple[str, str, dict, dict]]:
    return [
        (path.stem, agent, block["hard"], block)
        for path in sorted(REAL_EXPECTED.glob("*.json"))
        for agent, block in entry_of_real(path.stem).get("agents", {}).items()
        if agent in agents and isinstance(block, dict) and block.get("hard")
    ]


@pytest.mark.parametrize("agent", TARGET_AGENTS)
def test_every_hard_marker_of_a_target_agent_names_a_reason_and_note(
    agent: str,
) -> None:
    hard = hard_markers({agent})

    assert hard, f"{agent} has no hard fixture"
    for stem, _, marker, _ in hard:
        assert marker.get("reason", "").strip(), f"{stem} {agent}: empty hard.reason"
        assert marker.get("note", "").strip(), f"{stem} {agent}: empty hard.note"


PLAN_AGENTS = TARGET_AGENTS[3:]


def test_every_hard_plan_critic_label_cites_a_contract_section_that_exists() -> None:
    hard = hard_markers(set(PLAN_AGENTS))

    assert len(hard) >= 2 * len(PLAN_AGENTS)
    for stem, agent, _, block in hard:
        calibration = block["_calibration"]
        assert calibration["source"] in {"estimated-by-analogy", "measured"}, stem
        match = re.search(
            rf"Contract: plugins/dev-team/agents/{agent}\.md § ([^.]+(?:\([^)]*\))?)",
            calibration["note"],
        )
        assert match, f"{stem}: the note carries no Contract: <section>"
        headings = (AGENTS_DIR / f"{agent}.md").read_text(encoding="utf-8").splitlines()
        assert f"### {match.group(1)}" in headings, f"{stem}: {match.group(1)!r}"


def test_the_files_a_plan_script_wrote_into_a_plan_fixture_match_a_fresh_run() -> None:
    checked = 0
    for plan in sorted(REAL_FIXTURES.glob("pr[adpsu]-*/plan.md")):
        for name, script in DERIVED_BY_SCRIPT.items():
            shipped = plan.parent / name
            if shipped.is_file():
                checked += 1
                assert shipped.read_text(encoding="utf-8") == run_plan_script(
                    script, plan
                ), f"{shipped.relative_to(REPO_ROOT)}: rerun {script} on its plan.md"

    assert checked >= 20, "the glob no longer finds the plan fixtures"


@pytest.mark.parametrize(
    "plan",
    sorted(REAL_FIXTURES.glob("pr[adpsu]-*/plan.md")),
    ids=lambda p: p.parent.name,
)
def test_a_plan_fixture_passes_the_plan_lint(plan: Path) -> None:
    run_plan_script("plan_lint.py", plan)


def test_no_bytecode_cache_sits_in_a_plan_critic_fixture() -> None:
    assert not list(REAL_FIXTURES.glob("pr[adpsu]-*/**/__pycache__"))
