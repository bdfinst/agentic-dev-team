"""The fixture generator turns a clean seed fixture into a labelled derivative.

`scripts/eval_fixture_gen.py` mutates a clean seed in `evals/fixtures` and writes
the derived fixture plus its `evals/expected` entry. These tests run the CLI on
temp-dir copies of three real clean seeds and never touch the real corpus.
"""

from __future__ import annotations

import ast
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

from eval_fixture_gen_lib.core import (
    PLANTED_FINDING_ALLOWANCE,
    DropLines,
    Generated,
    MutationError,
    RemoveBlock,
    RenameIdentifier,
    Replace,
    load_tree,
    write_generated,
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
SEEDS = (PAGINATION, LOCKOUT, SHIPPING)

PAGINATION_TESTS = "tests/test_history_pagination.py"
LOCKOUT_TEST_FILE = "tests/lockout.test.ts"
SHIPPING_FEATURE = "features/shipping_fee.feature"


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
}

# Findings a reviewer could report about something else entirely; each uses
# words a loose keyword label would take for a planted defect.
UNRELATED = {
    PAGINATION: "AC1.1: the page_size default is not documented",
    LOCKOUT: "step naming is inconsistent between the session setup and the reset helper",
    SHIPPING: "the Examples table generates near-duplicate rows; the threshold wording is vague; the negative column header is unclear; the country column is unlabeled",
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
)

RENAMES = {
    PAGINATION: ("MAX_PAGE_SIZE", "PAGE_SIZE_LIMIT"),
    LOCKOUT: ("MAX_FAILED_LOGINS", "LOCKOUT_THRESHOLD"),
    SHIPPING: ("RATES", "RATE_BY_COUNTRY"),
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


def test_remove_test_keeps_the_diff_hunk_count_consistent(corpus: Path) -> None:
    generate_ok(corpus, PAGINATION, "remove-test", 3)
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
    # The three copied seeds plus one derived entry per mutation run above.
    valid = len(SEEDS) + len(MUTATIONS_UNDER_TEST)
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
    assert planted["maxFindings"] == seed_cap + PLANTED_FINDING_ALLOWANCE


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

    with pytest.raises(MutationError, match="sub/blob.bin"):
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
