"""The 32 design-lens seeds: every site applies to a parseable file, and the cases grade right.

These tests read the committed seeds under `evals/fixtures/lv-*`, so a seed edited
without its mutation rows, or a mutation that stops applying, fails here.
"""

from __future__ import annotations

import ast
import json
import sys
from collections import Counter

import pytest
from _label_checks import (
    changed_files,
    contract_problems,
    label_problems,
    without_docstrings,
)

from _repo_root import REPO_ROOT

for _path in (REPO_ROOT / "scripts", REPO_ROOT / "scripts" / "lib"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import eval_fixture_coverage as efc
from eval_fixture_gen_lib.core import SEEDS, generate, load_tree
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
def test_every_site_of_a_seed_applies_and_still_parses(stem: str):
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


@pytest.mark.parametrize("stem", ALL_SEEDS)
def test_a_planted_label_names_a_line_the_edit_changes(stem: str):
    seed = load_tree(FIXTURES / stem)
    problems = []
    for kind, index, target in _free_targets(stem):
        if target.finding_id:
            tree = generate(stem, kind, index, FIXTURES, EXPECTED).tree
            problems += label_problems(seed, tree, target.finding_id)

    assert problems == []


@pytest.mark.parametrize("stem", ALL_SEEDS)
def test_a_planted_label_cites_a_contract_heading_its_lens_has(stem: str):
    problems = [
        problem
        for _, _, target in _free_targets(stem)
        if target.finding_id
        for problem in contract_problems(target.provenance, SEEDS[stem].agent)
    ]

    assert problems == []


def strip_imports(module: ast.Module) -> str:
    module.body = [
        node
        for node in module.body
        if not isinstance(node, ast.Import | ast.ImportFrom)
    ]
    return ast.dump(module)


def import_count(module: ast.Module) -> int:
    return sum(isinstance(node, ast.Import | ast.ImportFrom) for node in module.body)


@pytest.mark.parametrize("stem", ALL_SEEDS)
def test_a_reworded_derivative_keeps_the_code_and_an_allowed_import_only_adds_the_import(
    stem: str,
):
    seed = load_tree(FIXTURES / stem)
    problems = []
    checked = 0
    for kind in ("design-comment-reword", "design-allowed-import"):
        for index, target in enumerate(SEEDS[stem].targets.get(kind, ()), start=1):
            if target.blocked:
                continue
            checked += 1
            tree = generate(stem, kind, index, FIXTURES, EXPECTED).tree
            for path in changed_files(seed, tree):
                before, after = ast.parse(seed[path]), ast.parse(tree[path])
                if kind == "design-comment-reword":
                    kept = without_docstrings(before) == without_docstrings(after)
                else:
                    kept = import_count(after) == import_count(
                        before
                    ) + 1 and strip_imports(before) == strip_imports(after)
                if not kept:
                    problems.append(f"{kind}:{index} changed the code of {path}")

    assert checked > 0
    assert problems == []


def test_the_corpus_leaves_the_four_design_lenses_with_no_coverage_gap():
    rows = efc.coverage(
        REPO_ROOT / "plugins" / "dev-team" / "agents",
        EXPECTED,
        FIXTURES,
        efc.LENS_VALIDATION_PROFILE,
        efc.benchmark_cases(REPO_ROOT / "evals" / "code-review-benchmark" / "fixtures"),
    )

    gaps = {
        row.agent: row.gap_lines(efc.LENS_VALIDATION_PROFILE)
        for row in rows
        if row.agent in design.SEED_STEMS
    }
    assert gaps == {lens: [] for lens in design.SEED_STEMS}
