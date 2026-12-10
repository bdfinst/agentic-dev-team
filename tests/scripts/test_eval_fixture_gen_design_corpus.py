"""The 32 design-lens seeds: every site plants one parseable hunk, and the cases grade right.

These tests read the committed seeds under `evals/fixtures/lv-*`, so a seed edited
without its mutation rows, or a mutation that stops applying, fails here.
"""

from __future__ import annotations

import ast
import json
import sys
from collections import Counter

import pytest

from _repo_root import REPO_ROOT

for _path in (REPO_ROOT / "scripts", REPO_ROOT / "scripts" / "lib"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from eval_fixture_gen_lib.core import SEEDS, generate
from eval_fixture_gen_lib.mutations_code import design
from lens_validation.case_grading import grading_spec

FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
ALL_SEEDS = [stem for stems in design.SEED_STEMS.values() for stem in stems]


def _free_targets(stem: str):
    for kind, targets in SEEDS[stem].targets.items():
        for index, target in enumerate(targets, start=1):
            if not target.blocked:
                yield kind, index, target


@pytest.mark.parametrize("stem", ALL_SEEDS)
def test_every_site_of_a_seed_applies_as_one_hunk_that_still_parses(stem: str):
    problems = []
    for kind, index, _ in _free_targets(stem):
        try:
            generated = generate(stem, kind, index, FIXTURES, EXPECTED)
            for path, text in generated.tree.items():
                if path.endswith(".py"):
                    ast.parse(text)
        except Exception as error:  # noqa: BLE001  (every failure is reported together)
            problems.append(f"{kind}:{index}: {error}")

    assert problems == []


@pytest.mark.parametrize("stem", ALL_SEEDS)
def test_a_planted_site_grades_as_a_finding_case_and_a_derivative_as_clean(stem: str):
    lens = SEEDS[stem].agent
    problems = []
    for kind, index, target in _free_targets(stem):
        entry = generate(stem, kind, index, FIXTURES, EXPECTED).entry
        graded = grading_spec(lens, entry)
        if graded.expects_no_finding != (target.finding_id is None):
            problems.append(f"{kind}:{index} graded the wrong way")
        elif target.finding_id and (
            graded.spec["expectedFindingIds"][0]["id"] != target.finding_id
        ):
            problems.append(f"{kind}:{index} lost its finding id")

    assert problems == []


@pytest.mark.parametrize("lens", design.SEED_STEMS)
def test_each_lens_has_eight_clean_seeds_that_grade_as_clean(lens: str):
    stems = design.SEED_STEMS[lens]

    graded = [
        grading_spec(lens, json.loads((EXPECTED / f"{stem}.json").read_text()))
        for stem in stems
    ]

    assert len(stems) == 8
    assert all(case.expects_no_finding for case in graded)
    assert all((FIXTURES / stem).is_dir() for stem in stems)


@pytest.mark.parametrize("stem", ALL_SEEDS)
def test_a_seed_has_enough_free_sites_to_supply_eight_finding_cases(stem: str):
    planted = [t for _, _, t in _free_targets(stem) if t.finding_id]

    assert len(planted) >= 8
    ids = Counter(t.finding_id for t in planted)
    assert [name for name, count in ids.items() if count > 1] == []
