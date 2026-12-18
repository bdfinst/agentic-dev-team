"""The js-fp-review and component-architecture-review seeds give labelled, single-defect fixtures.

These tests read the committed seeds under `evals/fixtures/lv-fp-*` and
`lv-ca-*` and generate in memory, so a drifted seed or a wrong label fails here
before it reaches the corpus.
"""

from __future__ import annotations

import ast
import difflib
import hashlib
import re
import shutil
from collections import Counter
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from _label_checks import contract_problems, label_problems
from eval_fixture_coverage import LENS_VALIDATION_PROFILE, Shortfall, coverage
from eval_fixture_gen_lib.core import SEEDS, generate, load_tree
from eval_fixture_gen_lib.mutations_code import js_design
from eval_graders._common import mentions
from lens_validation.case_grading import grading_spec

from _repo_root import REPO_ROOT

FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
AGENTS = REPO_ROOT / "plugins" / "dev-team" / "agents"
LENSES = (js_design.JS_FP, js_design.COMPONENT)
SEEDS_BY_LENS = {
    js_design.JS_FP: js_design.JS_FP_SEEDS,
    js_design.COMPONENT: js_design.COMPONENT_SEEDS,
}
ALL_SEEDS = [seed.stem for seeds in SEEDS_BY_LENS.values() for seed in seeds]
CLEAN_KINDS = {*js_design.RENAME_LOCAL.values(), *js_design.REWORD.values()}
MIN_SITES_PER_SEED = 11
TOKEN = re.compile(r"\w+|\S")


NONDETERMINISTIC_KEYWORDS = (
    "date.now|new date|math.random|non-determin|nondetermin|impure|clock|random"
    "|declared input|parameter"
)


def test_the_nondeterministic_summary_contains_none_of_its_grading_keywords():
    defect = next(d for d in js_design.DEFECTS if d.name == "fp-nondeterministic")
    keywords = {*NONDETERMINISTIC_KEYWORDS.split("|"), *defect.keywords.split("|")}

    assert [k for k in sorted(keywords) if mentions(defect.summary, k)] == []


def planted(stem: str):
    for kind, targets in SEEDS[stem].targets.items():
        if kind in CLEAN_KINDS:
            continue
        for index, target in enumerate(targets, start=1):
            yield kind, index, target


def make(stem: str, kind: str, index: int | None = None):
    return generate(stem, kind, index, FIXTURES, EXPECTED)


def changed_lines(seed: str, mutant: str) -> tuple[list[str], list[str]]:
    removed, added = [], []
    for line in difflib.ndiff(seed.splitlines(), mutant.splitlines()):
        if line.startswith("- "):
            removed.append(line[2:])
        elif line.startswith("+ "):
            added.append(line[2:])
    return removed, added


@pytest.mark.parametrize("lens", LENSES)
def test_each_lens_has_eight_seeds_whose_fixtures_are_on_disk(lens: str):
    stems = [seed.stem for seed in SEEDS_BY_LENS[lens]]

    assert len(stems) == 8
    assert all(stem in SEEDS and SEEDS[stem].agent == lens for stem in stems)


@pytest.mark.parametrize("stem", ALL_SEEDS)
def test_every_site_of_a_seed_applies_with_a_unique_finding_id(stem: str):
    targets = [target for _, _, target in planted(stem)]

    assert len(targets) >= MIN_SITES_PER_SEED
    assert [t.blocked for t in targets if t.blocked] == []
    ids = Counter(t.finding_id for t in targets)
    assert [name for name, count in ids.items() if count > 1] == []
    for kind, index, _ in planted(stem):
        make(stem, kind, index)


@pytest.mark.parametrize("stem", ALL_SEEDS)
def test_a_planted_label_names_a_line_the_edit_changes(stem: str):
    seed = load_tree(FIXTURES / stem)
    problems = []
    for kind, index, target in planted(stem):
        tree = make(stem, kind, index).tree
        problems += label_problems(seed, tree, target.finding_id)

    assert problems == []


def bracket_balance(text: str) -> tuple[int, int, int]:
    return tuple(
        text.count(open_) - text.count(close) for open_, close in ("()", "[]", "{}")
    )


@pytest.mark.parametrize("stem", ALL_SEEDS)
def test_a_planted_edit_keeps_the_brackets_of_every_file_balanced_as_in_the_seed(
    stem: str,
):
    """A planted defect is a complete edit, never one cut off mid-construct."""
    seed = load_tree(FIXTURES / stem)
    unbalanced = [
        f"{stem}: {kind} {index}: {name}"
        for kind, index, _ in planted(stem)
        for name, text in make(stem, kind, index).tree.items()
        if name in seed and bracket_balance(text) != bracket_balance(seed[name])
    ]

    assert unbalanced == []


@pytest.mark.parametrize("stem", ALL_SEEDS)
def test_a_planted_label_cites_a_contract_heading_its_lens_has(stem: str):
    problems = [
        problem
        for _, _, target in planted(stem)
        for problem in contract_problems(target.provenance, SEEDS[stem].agent)
    ]

    assert problems == []


@pytest.mark.parametrize("stem", ALL_SEEDS)
def test_a_planted_site_grades_as_a_finding_case_and_a_derivative_as_clean(stem: str):
    lens = SEEDS[stem].agent
    problems = []
    for kind, index, target in planted(stem):
        graded = grading_spec(lens, make(stem, kind, index).entry)
        if graded.expects_no_finding:
            problems.append(f"{kind}:{index} graded clean")
        elif graded.spec["expectedFindingIds"][0]["id"] != target.finding_id:
            problems.append(f"{kind}:{index} lost its finding id")
    for kind in CLEAN_KINDS & set(SEEDS[stem].targets):
        if not grading_spec(lens, make(stem, kind).entry).expects_no_finding:
            problems.append(f"{kind} graded as a finding case")

    assert problems == []


@pytest.mark.parametrize("stem", ALL_SEEDS)
def test_a_reword_changes_only_comment_lines(stem: str):
    seed_text = load_tree(FIXTURES / stem)[_code_file(stem)]
    kind = js_design.REWORD[SEEDS[stem].agent]

    mutant = make(stem, kind).tree[_code_file(stem)]

    removed, added = changed_lines(seed_text, mutant)
    assert removed and added
    assert all(line.lstrip().startswith("//") for line in [*removed, *added])


@pytest.mark.parametrize("stem", ALL_SEEDS)
def test_a_rename_swaps_one_name_for_another_and_changes_nothing_else(stem: str):
    seed_text = load_tree(FIXTURES / stem)[_code_file(stem)]
    kind = js_design.RENAME_LOCAL[SEEDS[stem].agent]

    mutant = make(stem, kind).tree[_code_file(stem)]

    removed, added = changed_lines(seed_text, mutant)
    before, after = TOKEN.findall("\n".join(removed)), TOKEN.findall("\n".join(added))
    pairs = {(a, b) for a, b in zip(before, after, strict=True) if a != b}
    assert len(before) == len(after)
    assert len(pairs) == 1


def _code_file(stem: str) -> str:
    return next(
        seed.code
        for seeds in SEEDS_BY_LENS.values()
        for seed in seeds
        if seed.stem == stem
    )


def test_a_site_whose_text_left_the_seed_is_blocked_not_planted_wrong():
    seed = js_design.JS_FP_SEEDS[0]
    drifted = js_design.Seed(
        seed.stem,
        seed.lens,
        seed.code,
        ((js_design.PUSH, "  return [...gone, item];", "  gone.push(item);"),),
        seed.rename,
        seed.reword,
    )

    profile = js_design.seed_profile(drifted)

    (target,) = profile.targets[js_design.PUSH]
    assert "0 occurrences" in target.blocked


def test_a_site_naming_a_file_absent_from_the_seed_is_blocked_with_the_path():
    seed = js_design.JS_FP_SEEDS[0]
    drifted = js_design.Seed(
        seed.stem,
        seed.lens,
        seed.code,
        ((js_design.PUSH, "gone/missing.js", "  a;", "  b;"),),
        seed.rename,
        seed.reword,
    )

    profile = js_design.seed_profile(drifted)

    (target,) = profile.targets[js_design.PUSH]
    assert "gone/missing.js" in target.blocked


@pytest.mark.parametrize("lens", LENSES)
def test_the_corpus_meets_the_lens_validation_minimums_for_the_lens(lens: str):
    rows = {
        row.agent: row
        for row in coverage(
            AGENTS, EXPECTED, FIXTURES, LENS_VALIDATION_PROFILE, benchmark=()
        )
    }

    assert rows[lens].gap_lines(LENS_VALIDATION_PROFILE) == []


def test_the_gate_fails_when_one_seed_supplies_every_finding(tmp_path):
    only = tmp_path / "expected"
    only.mkdir()
    for path in EXPECTED.glob("lv-fp-inventory-stock*.json"):
        shutil.copy(path, only / path.name)

    rows = {
        row.agent: row
        for row in coverage(
            AGENTS, only, FIXTURES, LENS_VALIDATION_PROFILE, benchmark=()
        )
    }

    row = rows[js_design.JS_FP]
    need = LENS_VALIDATION_PROFILE.thresholds(js_design.JS_FP)
    shortfalls = row.shortfalls(LENS_VALIDATION_PROFILE)
    assert Shortfall("seeds", 1, need.seeds) in shortfalls
    over = row.seed_share_gaps(LENS_VALIDATION_PROFILE)
    assert [gap.seed for gap in over] == ["lv-fp-inventory-stock"]


# --- the component seeds come from one template ---

# Digest of `repr(seed)` for each entry, taken before the entries were templated.
COMPONENT_SEED_DIGESTS = {
    "lv-ca-orders": "0bbedad222afc7860902151faeb19ac5fe3e585c76aa9f54e3c5e2ed41455b69",
    "lv-ca-tickets": "7052d71bd3925fcc3a6e44a6cb2e893b99b7dec18eb8da2eed5085dd9bcdf6df",
    "lv-ca-patients": "9730f985ac87e266177342ca19497f261750638ba869b8f9ac846df7fb48e9b6",
    "lv-ca-shipments": "1f2436c30a60ca5a04dab1ab4c30f9ee3f4e2816cd4f62cfce3f1bc4a0cbf2eb",
    "lv-ca-listings": "92f18f7c34db0a3eed41e62a528dc7db54c53a5dbfb7767924c7ca7aa0fcf91f",
    "lv-ca-bookings": "e572c85110b90c3f3e5e00c770d443609f23333870c115de1652fb5047d460b3",
    "lv-ca-invoices": "e3e3d259e1bc40be9519a2f39b9ba1e86a9c46d841b6d7063502ae13566d4934",
    "lv-ca-tasks": "c4cf7e25115177d6a00140eb0194786186d583653bafad12a6f1b0d9f3193a63",
}
SEED_PARAMETER_MAX_LENGTH = 16


def test_every_component_seed_renders_the_text_it_stored_before_templating():
    rendered = {
        seed.stem: hashlib.sha256(repr(seed).encode()).hexdigest()
        for seed in js_design.COMPONENT_SEEDS
    }

    assert rendered == COMPONENT_SEED_DIGESTS


def _component_seeds_assignment() -> ast.Assign:
    tree = ast.parse(Path(js_design.__file__).read_text(encoding="utf-8"))
    (node,) = [
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(getattr(t, "id", None) == "COMPONENT_SEEDS" for t in node.targets)
    ]
    return node


def test_every_component_seed_is_made_by_the_one_template_and_holds_no_seed_body():
    value = _component_seeds_assignment().value
    called = {
        node.func.id
        for node in ast.walk(value)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    literals = [
        node.value
        for node in ast.walk(value)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]

    assert called - {"tuple"} == {"_component_seed"}
    assert [text for text in literals if len(text) > SEED_PARAMETER_MAX_LENGTH] == []
