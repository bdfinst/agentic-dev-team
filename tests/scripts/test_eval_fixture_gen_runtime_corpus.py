"""The real `lv-cr-*`, `lv-cc-*` and `lv-pf-*` seeds and what the generator makes of them.

`test_eval_fixture_gen_runtime.py` pins each kind on a small inline seed; here the
real seeds under `evals/fixtures` are read and every one of their sites is applied.
The last test is the gate the corpus exists to pass: no gap line for the three lenses.
"""

from __future__ import annotations

import ast
import json
import re
import sys

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from lens_validation.case_grading import grading_spec

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import eval_fixture_coverage as efc
from eval_fixture_gen_lib.core import SEEDS, generate
from eval_fixture_gen_lib.mutations_code import runtime

FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
LENS_OF_PREFIX = {
    "lv-cr-": runtime.CORRECTNESS,
    "lv-cc-": runtime.CONCURRENCY,
    "lv-pf-": runtime.PERFORMANCE,
}
MINIMUM_SEEDS_PER_LENS = 8


def seed_stems() -> list[str]:
    return sorted(
        path.name
        for path in FIXTURES.iterdir()
        if path.is_dir()
        and path.name.startswith(tuple(LENS_OF_PREFIX))
        and (EXPECTED / f"{path.name}.json").is_file()
        and json.loads((EXPECTED / f"{path.name}.json").read_text())["agents"][
            LENS_OF_PREFIX[path.name[:6]]
        ]["_calibration"]["source"]
        != "generated"
    )


def seed_source(stem: str) -> tuple[str, str]:
    (path,) = FIXTURES.joinpath(stem).glob("*.py")
    return path.name, path.read_text(encoding="utf-8")


SEED_STEMS = seed_stems()


@pytest.mark.parametrize("prefix", LENS_OF_PREFIX)
def test_each_lens_has_at_least_the_seeds_the_gate_asks_for(prefix: str):
    assert len([s for s in SEED_STEMS if s.startswith(prefix)]) >= (
        MINIMUM_SEEDS_PER_LENS
    )


@pytest.mark.parametrize("stem", SEED_STEMS)
def test_a_seed_is_registered_for_its_lens_and_is_a_clean_case(stem: str):
    lens = LENS_OF_PREFIX[stem[:6]]
    entry = json.loads((EXPECTED / f"{stem}.json").read_text())

    assert SEEDS[stem].agent == lens
    assert entry["applicableAgents"] == [lens]
    assert grading_spec(lens, entry).expects_no_finding


@pytest.mark.parametrize("stem", SEED_STEMS)
def test_a_seed_gives_enough_sites_for_a_spread_of_labelled_cases(stem: str):
    targets = SEEDS[stem].targets

    planted = [
        t for ts in targets.values() for t in ts if t.finding_id and not t.blocked
    ]
    clean = [
        t for ts in targets.values() for t in ts if not t.finding_id and not t.blocked
    ]
    assert len({t.finding_id for t in planted}) == len(planted) >= 8
    assert len(clean) >= 2


@pytest.mark.parametrize("stem", SEED_STEMS)
def test_every_unblocked_site_of_a_seed_applies_as_one_parsing_hunk(stem: str):
    filename, _ = seed_source(stem)
    for kind, targets in SEEDS[stem].targets.items():
        for index, target in enumerate(targets, start=1):
            if target.blocked:
                continue
            generated = generate(stem, kind, index, FIXTURES, EXPECTED)
            ast.parse(generated.tree[filename])
            assert generated.tree[filename] != seed_source(stem)[1], (stem, kind)


def prose_words(source: str, function: str) -> list[str]:
    """Every comment and string-literal text of the function `function`: the words its rename must leave alone."""
    (node,) = [
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and node.name == function
    ]
    lines = source.splitlines()[node.lineno - 1 : node.end_lineno]
    comments = [line.partition("#")[2] for line in lines if "#" in line]
    strings = [
        inner.value
        for inner in ast.walk(node)
        if isinstance(inner, ast.Constant) and isinstance(inner.value, str)
    ]
    return [*comments, *strings]


@pytest.mark.parametrize("stem", SEED_STEMS)
def test_a_rename_changes_a_name_that_is_code_only_and_takes_a_free_name(stem: str):
    _, source = seed_source(stem)
    renames = [
        (edit.function, edit.old, edit.new)
        for target in SEEDS[stem].targets[runtime.RENAME_LOCAL]
        if not target.blocked
        for edit in target.edits
    ]

    assert len(renames) >= 2
    for function, old, new in renames:
        assert re.search(rf"\b{old}\b", source), (stem, old)
        assert not re.search(rf"\b{new}\b", source), (stem, new)
        assert not any(
            re.search(rf"\b{old}\b", text) for text in prose_words(source, function)
        ), (
            f"{stem}: `{old}` appears in a comment or string of {function}, so a rename would reword it"
        )


def test_the_corpus_leaves_the_three_lenses_with_no_coverage_gap():
    benchmark = efc.benchmark_cases(
        REPO_ROOT / "evals" / "code-review-benchmark" / "fixtures"
    )
    rows = efc.coverage(
        REPO_ROOT / "plugins" / "dev-team" / "agents",
        EXPECTED,
        FIXTURES,
        efc.LENS_VALIDATION_PROFILE,
        benchmark,
    )

    gaps = {
        row.agent: row.gap_lines(efc.LENS_VALIDATION_PROFILE)
        for row in rows
        if row.agent in LENS_OF_PREFIX.values()
    }
    assert gaps == {lens: [] for lens in LENS_OF_PREFIX.values()}
