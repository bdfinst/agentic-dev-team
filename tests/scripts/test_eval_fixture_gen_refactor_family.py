"""The refactor-opportunity-review seeds give labelled, single-defect Python fixtures.

These tests read the real seeds in `evals/fixtures` and generate in memory, so a
drifted seed or a wrong label fails here before it reaches the corpus.
"""

from __future__ import annotations

import ast
import json
import re

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from _label_checks import agent_headings, label_problems
from eval_fixture_coverage import LENS_VALIDATION_PROFILE, coverage
from eval_fixture_gen_lib.core import SEEDS, MutationError, generate, load_tree
from eval_fixture_gen_lib.mutations_code import refactor_family as refactor
from eval_fixture_gen_lib.mutations_code._site_table import SeedSpec, TableSite
from eval_graders.finding_ids import grade_finding_ids
from lens_validation.case_grading import grading_spec

from _repo_root import REPO_ROOT

FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
AGENTS = REPO_ROOT / "plugins" / "dev-team" / "agents"
LENS = refactor.REFACTOR
SEED_COUNT = 8
CLEAN_KINDS = set(refactor.CLEAN_KINDS)
CODE_FILE = {
    spec.stem: spec.code
    for spec in refactor.parse_surface_sites(refactor._REFACTOR_SITES)
}

# The sites whose mutant would not give one unambiguous finding, by reason.
BLOCKED = {
    ("lv-ro-stock-restock", "ro-helper-bypassed", 3): "one addition",
    ("lv-ro-booking-slots", "ro-helper-bypassed", 2): "one sum of three terms",
    ("lv-ro-fleet-service", "ro-helper-bypassed", 2): "one date addition",
}


def refactor_seeds() -> dict:
    return {s: p for s, p in sorted(SEEDS.items()) if s.startswith("lv-ro-")}


def site_cases(*, blocked: bool) -> list:
    return [
        pytest.param(stem, kind, index, target, id=f"{stem}-{kind}-{index}")
        for stem, profile in refactor_seeds().items()
        for kind, targets in profile.targets.items()
        if kind not in CLEAN_KINDS
        for index, target in enumerate(targets, start=1)
        if bool(target.blocked) == blocked
    ]


def first_site_of_each_kind() -> list:
    cases = {}
    for param in site_cases(blocked=False):
        stem, kind, index, _ = param.values
        cases.setdefault(kind, (refactor.DEFECT_BY_NAME[kind], stem, index))
    return [pytest.param(*case, id=kind) for kind, case in cases.items()]


def make(seed: str, kind: str, index: int | None = None):
    return generate(seed, kind, index, FIXTURES, EXPECTED)


def bracket_balance(text: str) -> tuple[int, int, int]:
    return tuple(
        text.count(open_) - text.count(close) for open_, close in ("()", "[]", "{}")
    )


@pytest.mark.parametrize("seed,kind,index,target", site_cases(blocked=False))
def test_a_site_changes_one_hunk_of_the_seed_file_at_its_labelled_line(
    seed, kind, index, target
):
    generated = make(seed, kind, index)

    problems = label_problems(
        load_tree(FIXTURES / seed), generated.tree, target.finding_id
    )

    assert problems == []
    assert target.finding_id.startswith(f"{kind}-{CODE_FILE[seed][:-3]}-line-")


@pytest.mark.parametrize("seed,kind,index,target", site_cases(blocked=False))
def test_a_planted_mutant_still_parses_and_keeps_the_seeds_bracket_balance(
    seed, kind, index, target
):
    """A planted defect is a complete edit, never one cut off mid-construct."""
    code = CODE_FILE[seed]
    seed_text = load_tree(FIXTURES / seed)[code]

    mutant = make(seed, kind, index).tree[code]

    ast.parse(mutant)
    assert bracket_balance(mutant) == bracket_balance(seed_text)


@pytest.mark.parametrize("seed,kind,index,target", site_cases(blocked=False))
def test_a_planted_case_grades_as_a_finding_case_with_its_label(
    seed, kind, index, target
):
    generated = make(seed, kind, index)
    block = generated.entry["agents"][LENS]

    grading = grading_spec(LENS, generated.entry)

    assert not grading.expects_no_finding
    assert [label["id"] for label in grading.spec["expectedFindingIds"]] == [
        target.finding_id
    ]
    assert block["_calibration"]["mutation"] == f"{kind}:{index}"
    assert block["_calibration"]["seed"] == seed
    assert refactor.DEFECT_BY_NAME[kind].provenance in block["_calibration"]["note"]


@pytest.mark.parametrize(
    "seed,kind,index",
    [pytest.param(*key, id="-".join(map(str, key))) for key in sorted(BLOCKED)],
)
def test_a_blocked_site_refuses_with_its_reason(seed, kind, index):
    with pytest.raises(MutationError, match=re.escape(BLOCKED[seed, kind, index])):
        make(seed, kind, index)


def test_only_the_declared_sites_are_blocked():
    blocked = {param.values[:3] for param in site_cases(blocked=True)}

    assert blocked == set(BLOCKED)


def test_every_declared_seed_is_registered_with_a_clean_expected_entry():
    seeds = refactor_seeds()

    assert len(seeds) == SEED_COUNT
    for stem, profile in seeds.items():
        entry = json.loads((EXPECTED / f"{stem}.json").read_text(encoding="utf-8"))
        assert profile.agent == LENS
        assert grading_spec(LENS, entry).expects_no_finding
        assert entry["applicableAgents"] == [LENS]


def test_a_finding_id_names_one_site_of_one_seed():
    for stem, profile in refactor_seeds().items():
        ids = [
            target.finding_id
            for targets in profile.targets.values()
            for target in targets
            if target.finding_id
        ]
        assert len(ids) == len(set(ids)), stem


def test_every_seed_gives_each_of_the_defect_kinds_that_fits_it_a_site():
    planted = {
        kind
        for profile in refactor_seeds().values()
        for kind, targets in profile.targets.items()
        if kind not in CLEAN_KINDS and targets
    }

    assert planted == {defect.name for defect in refactor.DEFECTS}


@pytest.mark.parametrize("seed", sorted(refactor_seeds()))
def test_a_reworded_derivative_grades_clean_and_changes_only_the_docstring(seed):
    generated = make(seed, refactor.REWORD)
    code = CODE_FILE[seed]
    before = load_tree(FIXTURES / seed)[code].splitlines()
    after = generated.tree[code].splitlines()

    assert grading_spec(LENS, generated.entry).expects_no_finding
    assert len(before) == len(after)
    (changed,) = [
        i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b
    ]
    assert changed == 0


@pytest.mark.parametrize("seed", sorted(refactor_seeds()))
def test_a_renamed_derivative_grades_clean_and_only_renames_one_local(seed):
    generated = make(seed, refactor.RENAME_LOCAL)
    code = CODE_FILE[seed]
    rename = SEEDS[seed].targets[refactor.RENAME_LOCAL][0].edits[0]
    before = load_tree(FIXTURES / seed)[code]
    after = generated.tree[code]

    assert grading_spec(LENS, generated.entry).expects_no_finding
    assert after != before
    assert re.sub(rf"\b{rename.new}\b", rename.old, after) == before


def grade(entry: dict, finding: dict) -> list[str]:
    return grade_finding_ids(entry["agents"][LENS], {"issues": [finding]})


def planted_place(entry: dict) -> dict:
    """The file and line a report points at to name the planted change."""
    return entry["agents"][LENS]["expectedFindingIds"][0]["near"]["places"][0]


@pytest.mark.parametrize("defect,seed,index", first_site_of_each_kind())
def test_a_label_accepts_a_report_in_any_of_its_keywords_and_severities(
    defect, seed, index
):
    entry = make(seed, defect.name, index).entry
    place = planted_place(entry)

    misses = [
        (keyword, severity)
        for keyword in defect.keywords.split("|")
        for severity in defect.severities
        if grade(
            entry, {"severity": severity, "message": f"a {keyword} issue", **place}
        )
    ]

    assert not misses


@pytest.mark.parametrize("defect,seed,index", first_site_of_each_kind())
def test_a_label_refuses_a_severity_the_contract_does_not_give_the_defect(
    defect, seed, index
):
    entry = make(seed, defect.name, index).entry
    wrong = next(
        s for s in ("error", "warning", "suggestion") if s not in defect.severities
    )
    finding = {
        "severity": wrong,
        "message": f"a {defect.keywords.split('|')[0]} issue",
        **planted_place(entry),
    }

    failures = grade(entry, finding)

    assert any("no finding matches" in failure for failure in failures)


@pytest.mark.parametrize("defect", refactor.DEFECTS, ids=lambda d: d.name)
def test_a_defect_cites_contract_headings_that_exist(defect):
    assert defect.section in agent_headings(LENS)


def test_every_defect_belongs_to_this_lens_and_carries_its_name_prefix():
    assert all(d.lens == LENS and d.name.startswith("ro-") for d in refactor.DEFECTS)


def test_a_site_whose_text_the_seed_lost_is_blocked_not_planted():
    text = "a = 1\nb = 1\n"
    sites = [TableSite("c = 1", "c = 2"), TableSite("= 1", "= 2")]
    defect = refactor.DEFECT_BY_NAME["ro-dead-unreachable"]

    targets = refactor.defect_targets(defect, "seed.py", text, sites)

    assert "0 occurrences" in targets[0].blocked
    assert "2 occurrences" in targets[1].blocked


def test_a_site_that_would_not_parse_is_blocked_not_planted():
    text = "def f(x):\n    return sum(x)\n"
    site = TableSite("return sum(x)", "return sum(x")
    defect = refactor.DEFECT_BY_NAME["ro-reinvented-sum"]

    (target,) = refactor.defect_targets(defect, "seed.py", text, [site])

    assert "does not parse" in target.blocked


def test_the_real_corpus_meets_the_lens_validation_minimums_for_the_lens():
    rows = coverage(AGENTS, EXPECTED, FIXTURES, LENS_VALIDATION_PROFILE, benchmark=())

    (row,) = [row for row in rows if row.agent == LENS]

    assert row.gap_lines(LENS_VALIDATION_PROFILE) == []


def test_the_gate_fails_when_the_generated_cases_are_missing(tmp_path):
    for path in EXPECTED.glob("*.json"):
        entry = json.loads(path.read_text(encoding="utf-8"))
        block = entry.get("agents", {}).get(LENS, {})
        if block.get("_calibration", {}).get("source") != "generated":
            (tmp_path / path.name).write_text(path.read_text(encoding="utf-8"))

    rows = coverage(AGENTS, tmp_path, FIXTURES, LENS_VALIDATION_PROFILE, benchmark=())
    (row,) = [row for row in rows if row.agent == LENS]

    assert row.gap_lines(LENS_VALIDATION_PROFILE)


# --- a seed names at least one of the two clean edits ---

SEED_TEXT = "def total(items):\n    # sum the items\n    return sum(items)\n"
RENAME_ROW = ("total", "items", "values")
REWORD_ROW = TableSite("# sum the items", "# add the items up")


def _seed_with(tmp_path, **rows):
    (tmp_path / "lv-ro-probe").mkdir()
    (tmp_path / "lv-ro-probe" / "probe.py").write_text(SEED_TEXT, encoding="utf-8")
    spec = SeedSpec("lv-ro-probe", "probe.py", None, **rows)
    return refactor.seed_profile(spec, tmp_path)


def test_a_seed_with_neither_a_rename_nor_a_reword_row_is_refused_by_name(tmp_path):
    with pytest.raises(ValueError, match="lv-ro-probe"):
        _seed_with(tmp_path)


@pytest.mark.parametrize(
    ("rows", "kind"),
    [
        ({"rename": RENAME_ROW}, refactor.RENAME_LOCAL),
        ({"reword": REWORD_ROW}, refactor.REWORD),
    ],
)
def test_a_seed_with_only_one_of_the_two_rows_builds_that_edit(tmp_path, rows, kind):
    profile = _seed_with(tmp_path, **rows)

    assert set(profile.targets) == {kind}
