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

    gaps = [
        line
        for row in rows
        if row.agent in LENSES
        for line in row.gap_lines(coverage.LENS_VALIDATION_PROFILE)
    ]

    assert gaps == []
