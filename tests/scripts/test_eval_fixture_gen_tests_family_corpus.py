"""The real test-review and spec-compliance-review seeds and their generated corpus.

Every clean seed in `evals/fixtures` is a pass for its own tests and a clean case for
its lens; every usable site of every kind plants one hunk and leaves valid Python;
and the committed corpus meets the lens-validation minimums for both lenses.
"""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from _label_checks import (
    changed_files,
    contract_problems,
    label_problems,
    renamed_back,
    without_docstrings,
)

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
if str(REPO_ROOT / "scripts" / "lib") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import eval_fixture_coverage as coverage
from eval_fixture_gen_lib.core import SEEDS, generate
from eval_fixture_gen_lib.mutations_code import tests_family
from eval_fixture_gen_lib.mutations_code.tests_family import SeedSpec
from lens_validation.case_grading import grading_spec

REAL_FIXTURES = REPO_ROOT / "evals" / "fixtures"
REAL_EXPECTED = REPO_ROOT / "evals" / "expected"
LENSES = ("test-review", "spec-compliance-review")
# A seed's own tests take a second or two; a hung one must fail the run, not stall it.
SEED_TEST_TIMEOUT_SECONDS = 120


def seed_tree(spec: SeedSpec) -> dict[str, str]:
    return tests_family.load_tree(REAL_FIXTURES / spec.stem)


@pytest.mark.parametrize("spec", tests_family.SEED_SPECS, ids=lambda spec: spec.stem)
def test_every_usable_site_of_a_real_seed_changes_only_its_file_and_still_parses(
    spec: SeedSpec,
) -> None:
    seed = seed_tree(spec)
    for kind in tests_family.KINDS_BY_LENS[spec.lens]:
        for index, target in enumerate(SEEDS[spec.stem].targets[kind.name], start=1):
            if target.blocked:
                continue
            tree = generate(
                spec.stem, kind.name, index, REAL_FIXTURES, REAL_EXPECTED
            ).tree
            changed = [path for path in tree if tree[path] != seed[path]]
            assert changed == [spec.path], f"{kind.name} {index}"
            ast.parse(tree[spec.path])


def free_targets(spec: SeedSpec):
    for kind, targets in SEEDS[spec.stem].targets.items():
        for index, target in enumerate(targets, start=1):
            if not target.blocked:
                yield kind, index, target


@pytest.mark.parametrize("spec", tests_family.SEED_SPECS, ids=lambda spec: spec.stem)
def test_a_planted_label_names_a_line_the_edit_changes(spec: SeedSpec) -> None:
    seed = seed_tree(spec)
    problems = []
    for kind, index, target in free_targets(spec):
        if target.finding_id:
            tree = generate(spec.stem, kind, index, REAL_FIXTURES, REAL_EXPECTED).tree
            problems += label_problems(seed, tree, target.finding_id)

    assert problems == []


@pytest.mark.parametrize("spec", tests_family.SEED_SPECS, ids=lambda spec: spec.stem)
def test_a_planted_label_cites_the_contract_headings_its_lens_has(
    spec: SeedSpec,
) -> None:
    problems = [
        problem
        for _, _, target in free_targets(spec)
        if target.finding_id
        for problem in contract_problems(target.provenance, spec.lens)
    ]

    assert problems == []


@pytest.mark.parametrize("spec", tests_family.SEED_SPECS, ids=lambda spec: spec.stem)
def test_a_renamed_derivative_is_the_seed_renamed_and_a_docstring_adds_only_a_docstring(
    spec: SeedSpec,
) -> None:
    seed = seed_tree(spec)
    old, new = spec.rename
    problems = []
    compared = 0
    for kind, index, target in free_targets(spec):
        if target.finding_id or kind not in ("rename", "add-docstring"):
            continue
        number = None if kind == "rename" else index
        tree = generate(spec.stem, kind, number, REAL_FIXTURES, REAL_EXPECTED).tree
        for path in changed_files(seed, tree):
            compared += 1
            if kind == "rename":
                kept = renamed_back(tree[path], new, old) == seed[path]
            else:
                kept = without_docstrings(ast.parse(tree[path])) == without_docstrings(
                    ast.parse(seed[path])
                )
            if not kept:
                problems.append(f"{kind}:{index} changed more than it says in {path}")

    assert compared
    assert problems == []


@pytest.mark.parametrize("spec", tests_family.SEED_SPECS, ids=lambda spec: spec.stem)
def test_a_real_seed_is_a_clean_case_for_its_lens_and_its_own_tests_pass(
    spec: SeedSpec, tmp_path: Path
) -> None:
    entry = json.loads((REAL_EXPECTED / f"{spec.stem}.json").read_text("utf-8"))
    shutil.copytree(REAL_FIXTURES / spec.stem, tmp_path / "seed")

    run = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=tmp_path / "seed",
        capture_output=True,
        text=True,
        check=False,
        timeout=SEED_TEST_TIMEOUT_SECONDS,
    )

    assert entry["applicableAgents"] == [spec.lens]
    assert grading_spec(spec.lens, entry).expects_no_finding
    assert run.returncode == 0, run.stdout[-800:]


def test_the_committed_corpus_meets_the_lens_validation_minimums_for_both_lenses() -> (
    None
):
    rows = coverage.coverage(
        REPO_ROOT / "plugins" / "dev-team" / "agents",
        REAL_EXPECTED,
        REAL_FIXTURES,
        coverage.LENS_VALIDATION_PROFILE,
    )

    gaps = {
        row.agent: row.gap_lines(coverage.LENS_VALIDATION_PROFILE)
        for row in rows
        if row.agent in LENSES
    }

    assert gaps == {lens: [] for lens in LENSES}
