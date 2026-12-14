"""The sql-review seeds give labelled, single-defect fixtures.

These tests read the real seeds in `evals/fixtures` and generate in memory, so a
drifted seed or a wrong label fails here before it reaches the corpus. The
detector the lens is built on checks each planted rule from the outside: a
mutant of a script-owned rule must make it report exactly that rule at the
labelled line, and a seed or clean derivative must make it report nothing.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from _label_checks import agent_headings, label_problems
from eval_fixture_coverage import LENS_VALIDATION_PROFILE, coverage
from eval_fixture_gen_lib.core import SEEDS, generate, load_tree
from eval_fixture_gen_lib.mutations_code import sql_family
from eval_fixture_gen_lib.mutations_code._site_table import TableSite
from eval_graders.finding_ids import grade_finding_ids
from lens_validation.case_grading import grading_spec

from _repo_root import REPO_ROOT

FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
AGENTS = REPO_ROOT / "plugins" / "dev-team" / "agents"
PLUGIN_SCRIPTS = REPO_ROOT / "plugins" / "dev-team" / "scripts"
for _path in (PLUGIN_SCRIPTS, PLUGIN_SCRIPTS / "lib"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import sql_scan

LENS = sql_family.SQL
SEED_COUNT = 6
CODE_FILE = {
    spec.stem: spec.code
    for spec in sql_family.parse_reactivity_sites(sql_family._SQL_SITES)
}
# The rules an agent owns: the detector reports nothing for a mutant of them.
AGENT_OWNED = {
    "sql-distinct-masks-join",
    "sql-implicit-conversion",
    "sql-type-narrowing",
}
RULE_OF = {defect.name: defect.keywords.split("|")[-1] for defect in sql_family.DEFECTS}


def sql_seeds() -> dict:
    return {
        stem: profile
        for stem, profile in sorted(SEEDS.items())
        if stem.startswith("lv-sql-") and profile.agent == LENS
    }


def site_cases() -> list:
    """Every (seed, kind, index, target) that plants a defect."""
    return [
        pytest.param(stem, kind, index, target, id=f"{stem}-{kind}-{index}")
        for stem, profile in sql_seeds().items()
        for kind, targets in profile.targets.items()
        if kind not in sql_family.CLEAN_KINDS
        for index, target in enumerate(targets, start=1)
    ]


def first_site_of_each_kind() -> list:
    cases = {}
    for param in site_cases():
        stem, kind, index, _ = param.values
        cases.setdefault(kind, (sql_family.DEFECT_BY_NAME[kind], stem, index))
    return [pytest.param(*case, id=kind) for kind, case in cases.items()]


def make(seed: str, kind: str, index: int | None = None):
    """Generate in memory from the real corpus; clean kinds take no index."""
    return generate(seed, kind, index, FIXTURES, EXPECTED)


def detector_hits(tree: dict[str, str]) -> list[tuple[str, int]]:
    return [
        (hit["rule"], hit["line"])
        for path, text in tree.items()
        for hit in sql_scan.scan_text(text, path)
    ]


def without_comments(text: str) -> str:
    return re.sub(r"--[^\n]*", "", text)


def statement_shape(text: str) -> tuple[int, int, int]:
    """(statements, open parentheses minus closed, odd quotes) outside comments."""
    code = without_comments(text)
    return (
        code.count(";"),
        code.count("(") - code.count(")"),
        code.count("'") % 2,
    )


@pytest.mark.parametrize("seed,kind,index,target", site_cases())
def test_a_site_changes_one_hunk_of_one_file_at_its_labelled_line(
    seed, kind, index, target
):
    generated = make(seed, kind, index)

    problems = label_problems(
        load_tree(FIXTURES / seed), generated.tree, target.finding_id
    )

    assert problems == []
    assert target.finding_id.startswith(f"{kind}-{Path(CODE_FILE[seed]).stem}-line-")


@pytest.mark.parametrize("seed,kind,index,target", site_cases())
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
    assert sql_family.DEFECT_BY_NAME[kind].provenance in block["_calibration"]["note"]


@pytest.mark.parametrize("seed", sorted(sql_seeds()))
def test_a_seed_is_clean_to_the_detector(seed):
    tree = load_tree(FIXTURES / seed)

    assert detector_hits(tree) == []


@pytest.mark.parametrize("seed,kind,index,target", site_cases())
def test_a_mutant_keeps_its_seeds_statements_parentheses_and_quotes(
    seed, kind, index, target
):
    before = load_tree(FIXTURES / seed)[CODE_FILE[seed]]
    after = make(seed, kind, index).tree[CODE_FILE[seed]]

    assert statement_shape(after) == statement_shape(before)
    assert statement_shape(before)[1:] == (0, 0)


@pytest.mark.parametrize("seed,kind,index,target", site_cases())
def test_the_detector_reports_a_planted_rule_at_the_labelled_line(
    seed, kind, index, target
):
    generated = make(seed, kind, index)
    entry = generated.entry["agents"][LENS]["expectedFindingIds"][0]
    lines = [place["line"] for place in entry["near"]["places"]]

    hits = detector_hits(generated.tree)

    if kind in AGENT_OWNED:
        assert hits == []
    else:
        assert [rule for rule, _ in hits] == [RULE_OF[kind]]
        assert any(abs(hits[0][1] - line) <= entry["near"]["within"] for line in lines)


@pytest.mark.parametrize("seed", sorted(sql_seeds()))
def test_a_clean_derivative_is_clean_to_the_detector_and_keeps_its_shape(seed):
    before = load_tree(FIXTURES / seed)[CODE_FILE[seed]]
    for kind in sql_family.CLEAN_KINDS:
        generated = make(seed, kind)

        assert grading_spec(LENS, generated.entry).expects_no_finding
        assert detector_hits(generated.tree) == []
        assert generated.tree[CODE_FILE[seed]] != before
        assert statement_shape(generated.tree[CODE_FILE[seed]]) == statement_shape(
            before
        )


@pytest.mark.parametrize("seed", sorted(sql_seeds()))
def test_a_reworded_derivative_changes_one_comment_line(seed):
    before = load_tree(FIXTURES / seed)[CODE_FILE[seed]].splitlines()
    after = make(seed, sql_family.REWORD_COMMENT).tree[CODE_FILE[seed]].splitlines()

    (changed,) = [
        i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b
    ]
    assert len(before) == len(after)
    assert before[changed].startswith("--")


@pytest.mark.parametrize("seed", sorted(sql_seeds()))
def test_a_renamed_derivative_only_renames_one_identifier(seed):
    generated = make(seed, sql_family.RENAME_VIEW)
    rename = SEEDS[seed].targets[sql_family.RENAME_VIEW][0].edits[0]
    before = load_tree(FIXTURES / seed)[CODE_FILE[seed]]
    after = generated.tree[CODE_FILE[seed]]

    assert not re.search(rf"\b{rename.old}\b", after)
    assert re.sub(rf"\b{rename.new}\b", rename.old, after) == before


def test_every_declared_seed_is_registered_with_a_clean_expected_entry():
    seeds = sql_seeds()

    assert len(seeds) == SEED_COUNT
    for stem in seeds:
        entry = json.loads((EXPECTED / f"{stem}.json").read_text(encoding="utf-8"))
        assert grading_spec(LENS, entry).expects_no_finding
        assert entry["applicableAgents"] == [LENS]
        assert CODE_FILE[stem].endswith(".sql")


def test_no_declared_site_is_blocked():
    blocked = [
        param.id for param in site_cases() if param.values[3].blocked is not None
    ]

    assert blocked == []


def test_a_finding_id_names_one_site_of_one_seed():
    for stem, profile in sql_seeds().items():
        ids = [
            target.finding_id
            for targets in profile.targets.values()
            for target in targets
            if target.finding_id
        ]
        assert len(ids) == len(set(ids)), stem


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
def test_a_label_refuses_a_severity_the_catalog_does_not_give_the_rule(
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


@pytest.mark.parametrize("defect", sql_family.DEFECTS, ids=lambda d: d.name)
def test_a_defect_names_a_catalog_rule_and_cites_contract_headings_that_exist(defect):
    rule = defect.keywords.split("|")[-1]
    families = {
        path.stem
        for path in (
            REPO_ROOT / "plugins" / "dev-team" / "knowledge" / "sql-anti-patterns"
        ).glob("*.md")
    }

    assert defect.section in agent_headings(defect.lens)
    assert re.fullmatch(r"sql\.(\w+)\.[a-z-]+", rule)
    assert rule.split(".")[1] in families


@pytest.mark.parametrize("defect", sql_family.DEFECTS, ids=lambda d: d.name)
def test_a_label_carries_the_severity_of_its_catalog_rule(defect):
    rule = defect.keywords.split("|")[-1]
    catalog = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (
            REPO_ROOT / "plugins" / "dev-team" / "knowledge" / "sql-anti-patterns"
        ).glob("*.md")
    )
    section = catalog.split(f"### {rule}\n", 1)[1].split("\n### ", 1)[0]

    (severity,) = re.findall(r"\*\*Severity:\*\* (\w+)", section)

    assert defect.severities == (severity,)


def test_a_site_whose_text_the_seed_lost_is_blocked_not_planted():
    text = "SELECT 1;\nSELECT 2;\n"
    sites = [
        TableSite("SELECT 3;", "SELECT 4;"),
        TableSite("SELECT", "SELECT *"),
    ]
    defect = sql_family.DEFECT_BY_NAME["sql-select-star"]

    targets = sql_family.defect_targets(defect, "seed.sql", text, sites)

    assert "0 occurrences" in targets[0].blocked
    assert "2 occurrences" in targets[1].blocked


def test_the_table_of_a_site_is_the_first_one_its_statement_names():
    text = (
        "-- header\n"
        "UPDATE orders SET status = 'x'\n"
        "WHERE id IN (SELECT id FROM refunds);\n"
        "\n"
        "ALTER TABLE invoices ADD COLUMN due_at timestamp NULL;\n"
        "\n"
        "CREATE INDEX ix_a ON widgets (sku);\n"
    )

    assert sql_family.statement_tables(text, 3) == ("orders",)
    assert sql_family.statement_tables(text, 5) == ("invoices",)
    assert sql_family.statement_tables(text, 7) == ("widgets",)


def test_the_real_corpus_meets_the_lens_validation_minimums_for_sql_review():
    rows = coverage(AGENTS, EXPECTED, FIXTURES, LENS_VALIDATION_PROFILE, benchmark=())

    gaps = {
        row.agent: row.gap_lines(LENS_VALIDATION_PROFILE)
        for row in rows
        if row.agent == LENS
    }
    assert gaps == {LENS: []}


def test_a_corpus_short_of_the_finding_minimum_fails_the_gate(tmp_path):
    kept = tmp_path / "expected"
    kept.mkdir()
    dropped = 0
    for path in sorted(EXPECTED.glob("*.json")):
        entry = json.loads(path.read_text(encoding="utf-8"))
        block = entry.get("agents", {}).get(LENS)
        if block is None:
            continue
        planted = bool(block.get("expectedFindingIds"))
        if planted and path.stem.startswith("lv-sql-") and dropped < 10:
            dropped += 1
            continue
        shutil.copy(path, kept / path.name)

    rows = coverage(AGENTS, kept, FIXTURES, LENS_VALIDATION_PROFILE, benchmark=())

    (row,) = [row for row in rows if row.agent == LENS]
    assert dropped == 10
    assert any("finding has" in line for line in row.gap_lines(LENS_VALIDATION_PROFILE))
