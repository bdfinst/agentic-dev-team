"""The token-efficiency-review seeds give labelled, single-defect fixtures.

These tests read the real seeds in `evals/fixtures` and generate in memory, so a
drifted seed or a wrong label fails here before it reaches the corpus.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from _label_checks import agent_headings, label_problems
from eval_fixture_coverage import LENS_VALIDATION_PROFILE, coverage
from eval_fixture_gen_lib.core import SEEDS, generate, load_tree
from eval_fixture_gen_lib.mutations_code import token_family as tf
from eval_fixture_gen_lib.mutations_code import token_sites as ts
from eval_fixture_gen_lib.mutations_code._site_table import TableSite
from eval_fixture_gen_lib.mutations_code._targets import changed_line, diff_hunks
from eval_fixture_gen_lib.mutations_code.surface import parse_surface_sites
from lens_validation.case_grading import grading_spec

from _repo_root import REPO_ROOT

FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
AGENTS = REPO_ROOT / "plugins" / "dev-team" / "agents"
CODE_FILE = {stem: code for stem, code, _ in ts.TABLE_SOURCES}
SEED_COUNT = len(ts.TABLE_SOURCES)
BRACKETS = ("()", "[]", "{}")
DEFECTS = tuple(tf._defect(*row) for row in ts.DEFECT_ROWS)
DEFECT_BY_NAME = {defect.name: defect for defect in DEFECTS}


def token_seeds() -> dict:
    return {s: p for s, p in sorted(SEEDS.items()) if s in CODE_FILE}


def site_cases() -> list:
    return [
        pytest.param(stem, kind, index, id=f"{stem}-{kind}-{index}")
        for stem, profile in token_seeds().items()
        for kind, targets in profile.targets.items()
        if kind not in ts.CLEAN_KINDS
        for index, target in enumerate(targets, start=1)
        if not target.blocked
    ]


def make(seed: str, kind: str, index: int | None = None):
    return generate(seed, kind, index, FIXTURES, EXPECTED)


def depth(text: str) -> tuple[int, ...]:
    return tuple(text.count(a) - text.count(b) for a, b in BRACKETS)


@pytest.mark.parametrize("seed,kind,index", site_cases())
def test_a_site_changes_one_hunk_of_the_seed_file_at_its_labelled_line(
    seed, kind, index
):
    generated = make(seed, kind, index)
    target = token_seeds()[seed].targets[kind][index - 1]

    problems = label_problems(
        load_tree(FIXTURES / seed), generated.tree, target.finding_id
    )

    assert problems == []
    block = generated.entry["agents"][tf.TOKEN_EFFICIENCY]
    assert not grading_spec(tf.TOKEN_EFFICIENCY, generated.entry).expects_no_finding
    assert [f["id"] for f in block["expectedFindingIds"]] == [target.finding_id]
    assert DEFECT_BY_NAME[kind].provenance in block["_calibration"]["note"]


@pytest.mark.parametrize("seed,kind,index", site_cases())
def test_a_planted_mutant_keeps_the_bracket_balance_of_its_seed_and_still_parses(
    seed, kind, index
):
    code = CODE_FILE[seed]
    before = load_tree(FIXTURES / seed)[code]
    after = make(seed, kind, index).tree[code]

    assert depth(after) == depth(before)
    if code.endswith(".py"):
        ast.parse(after)


def test_a_site_text_that_is_cut_inside_a_construct_would_unbalance_its_brackets():
    cut = TableSite("export function f() {\n", "export function f() {\n  {\n")

    assert depth(cut.old) != depth(cut.new)


def test_every_site_keeps_the_brackets_of_its_old_and_new_text_balanced():
    unbalanced = [
        f"{spec.stem}: {kind}: {site.old!r}"
        for spec in parse_surface_sites(ts.TOKEN_SITES)
        for kind, sites in spec.sites.items()
        for site in sites
        if not site.blocked and depth(site.old) != depth(site.new)
    ]

    assert unbalanced == []


def test_a_verbose_rule_is_over_200_characters_and_the_seed_rule_is_not():
    for stem, profile in token_seeds().items():
        for index in range(1, len(profile.targets.get("te-verbose-rule", ())) + 1):
            code = CODE_FILE[stem]
            before = load_tree(FIXTURES / stem)[code].splitlines()
            after = make(stem, "te-verbose-rule", index).tree[code].splitlines()
            (new,) = [line for line in after if line not in before]
            (old,) = [line for line in before if line not in after]
            assert len(old) <= 200, stem
            assert len(new) > 200, stem


def test_a_commented_code_site_adds_more_than_five_commented_lines():
    for stem in (
        s for s, p in token_seeds().items() if "te-commented-code" in p.targets
    ):
        code = CODE_FILE[stem]
        before = load_tree(FIXTURES / stem)[code].splitlines()
        for index in range(1, len(SEEDS[stem].targets["te-commented-code"]) + 1):
            after = make(stem, "te-commented-code", index).tree[code].splitlines()
            added = [line for line in after if line not in before]
            assert len(added) > 5, (stem, index)


def test_a_verbose_jsdoc_site_adds_a_comment_over_15_lines():
    for stem in ("lv-te-ts-inventory", "lv-te-ts-retry-queue"):
        code = CODE_FILE[stem]
        for index in range(1, 4):
            after = make(stem, "te-verbose-jsdoc", index).tree[code]
            longest = max(
                m.group(0).count("\n") + 1
                for m in re.finditer(r"/\*\*.*?\*/", after, re.DOTALL)
            )
            assert longest > 15, (stem, index)


@pytest.mark.parametrize("kind", ts.CLEAN_KINDS)
@pytest.mark.parametrize("seed", sorted(CODE_FILE))
def test_a_reworded_derivative_grades_clean_and_changes_one_file(seed, kind):
    generated = make(seed, kind)
    before = load_tree(FIXTURES / seed)
    code = CODE_FILE[seed]

    assert grading_spec(tf.TOKEN_EFFICIENCY, generated.entry).expects_no_finding
    assert [p for p in generated.tree if generated.tree[p] != before[p]] == [code]


def test_every_declared_seed_is_registered_with_a_clean_expected_entry():
    import json

    assert len(token_seeds()) == SEED_COUNT
    for stem in token_seeds():
        entry = json.loads((EXPECTED / f"{stem}.json").read_text(encoding="utf-8"))
        assert grading_spec(tf.TOKEN_EFFICIENCY, entry).expects_no_finding


def test_a_finding_id_names_one_site_of_one_seed():
    for stem, profile in token_seeds().items():
        ids = [
            t.finding_id
            for targets in profile.targets.values()
            for t in targets
            if t.finding_id
        ]
        assert len(ids) == len(set(ids)), stem


@pytest.mark.parametrize("defect", DEFECTS, ids=lambda d: d.name)
def test_a_defect_cites_a_contract_heading_that_exists(defect):
    assert defect.section in agent_headings(tf.TOKEN_EFFICIENCY)


BLOCKED_SITES = {
    ("lv-te-py-ledger", "te-duplicate-code", 2),
    ("lv-te-py-ledger", "te-duplicate-code", 3),
}


def test_only_the_declared_sites_are_blocked():
    blocked = {
        (stem, kind, index)
        for stem, profile in token_seeds().items()
        for kind, targets in profile.targets.items()
        for index, target in enumerate(targets, start=1)
        if target.blocked
    }

    assert blocked == BLOCKED_SITES


def test_site_text_that_is_not_in_the_seed_exactly_once_is_blocked():
    text = "- a rule\n- a rule\n"
    sites = [TableSite("- a rule\n", "- a\n"), TableSite("- other\n", "- b\n")]

    targets = ts.defect_targets(DEFECT_BY_NAME["te-filler"], "x.md", text, sites)

    assert [
        ("2 occurrences" in t.blocked, "0 occurrences" in t.blocked) for t in targets
    ] == [(True, False), (False, True)]


def test_the_real_corpus_meets_the_lens_validation_minimums():
    rows = coverage(AGENTS, EXPECTED, FIXTURES, LENS_VALIDATION_PROFILE, benchmark=())

    (row,) = [r for r in rows if r.agent == tf.TOKEN_EFFICIENCY]

    assert row.gap_lines(LENS_VALIDATION_PROFILE) == []


# --- the token line rule against the kernel's default rule ---

INSERT_AFTER_A_KEPT_LINE = (
    "the site keeps its first line and inserts after it: the kernel's rule skips a leading blank "
    "line of the insert, because the site's trailing newline matches it; the diff names that blank line"
)
HUNK_SLIDES_UP = (
    "the inserted function begins with lines the seed already has: the diff slides the hunk above "
    "the site's own start; the kernel's rule keeps the start"
)
DIFFERS = {
    ("lv-te-claude-orders-api", "te-role-preamble", 1): INSERT_AFTER_A_KEPT_LINE,
    ("lv-te-claude-orders-api", "te-ascii-diagram", 1): INSERT_AFTER_A_KEPT_LINE,
    ("lv-te-claude-orders-api", "te-procedure-inline", 1): INSERT_AFTER_A_KEPT_LINE,
    ("lv-te-claude-monorepo", "te-role-preamble", 1): INSERT_AFTER_A_KEPT_LINE,
    ("lv-te-claude-monorepo", "te-ascii-diagram", 1): INSERT_AFTER_A_KEPT_LINE,
    ("lv-te-claude-monorepo", "te-procedure-inline", 1): INSERT_AFTER_A_KEPT_LINE,
    ("lv-te-claude-churn-pipeline", "te-role-preamble", 1): INSERT_AFTER_A_KEPT_LINE,
    ("lv-te-claude-churn-pipeline", "te-explain-first", 1): INSERT_AFTER_A_KEPT_LINE,
    ("lv-te-claude-churn-pipeline", "te-ascii-diagram", 1): INSERT_AFTER_A_KEPT_LINE,
    ("lv-te-claude-churn-pipeline", "te-procedure-inline", 1): INSERT_AFTER_A_KEPT_LINE,
    ("lv-te-skill-changelog", "te-role-preamble", 1): INSERT_AFTER_A_KEPT_LINE,
    ("lv-te-ts-inventory", "te-duplicate-code", 3): INSERT_AFTER_A_KEPT_LINE,
    ("lv-te-py-ledger", "te-duplicate-code", 1): HUNK_SLIDES_UP,
    ("lv-te-py-ledger", "te-duplicate-code", 2): HUNK_SLIDES_UP,
    ("lv-te-py-ledger", "te-duplicate-code", 4): HUNK_SLIDES_UP,
}


def registry_token_sites() -> dict:
    """Every defect site of every token seed on disk, keyed (seed, kind, index)."""
    found = {}
    for spec in parse_surface_sites(ts.TOKEN_SITES):
        path = FIXTURES / spec.stem / spec.code
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for kind, sites in spec.sites.items():
            if kind in ts.CLEAN_KINDS:
                continue
            for index, site in enumerate(sites, start=1):
                found[(spec.stem, kind, index)] = (text, site)
    return found


def test_the_two_line_rules_agree_on_every_token_site_not_listed_as_differing():
    sites = registry_token_sites()

    disagree = {
        key: (ts._first_changed_line(text, site), changed_line(text, site))
        for key, (text, site) in sites.items()
        if key not in DIFFERS
        and ts._first_changed_line(text, site) != changed_line(text, site)
    }

    assert disagree == {}


def test_every_listed_difference_is_real_and_carries_a_reason():
    sites = registry_token_sites()

    assert set(DIFFERS) <= set(sites)
    same = [
        key
        for key in DIFFERS
        if ts._first_changed_line(*sites[key]) == changed_line(*sites[key])
    ]
    assert same == []
    assert all(reason.strip() for reason in DIFFERS.values())


def test_diff_hunks_returns_the_one_inserted_hunk_of_a_site():
    text = "head\nanchor\ntail\n"
    site = TableSite("anchor\n", "anchor\nadded\n")

    assert diff_hunks(text, site) == [("insert", 2, 2, 2, 3)]


def test_diff_hunks_is_empty_for_a_site_that_changes_nothing():
    assert diff_hunks("head\nanchor\n", TableSite("anchor\n", "anchor\n")) == []


# --- the catalog module holds registration only ---

CATALOG_NAMES = {"TOKEN_EFFICIENCY", "_defect", "register_token"}


def top_level_names(path) -> set[str]:
    """The names a module defines at its top level: defs, classes and assignments."""
    names = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def test_token_family_defines_only_the_catalog_name_its_defect_builder_and_registration():
    assert top_level_names(Path(tf.__file__)) == CATALOG_NAMES


def test_token_family_takes_no_site_type_from_the_kernel():
    imported = {
        alias.name
        for node in ast.walk(ast.parse(Path(tf.__file__).read_text(encoding="utf-8")))
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    }

    assert imported & {"TableSite", "SeedSpec"} == set()
