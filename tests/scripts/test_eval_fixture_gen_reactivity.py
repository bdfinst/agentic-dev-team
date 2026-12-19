"""The react, vue and angular reactivity seeds give labelled, single-defect fixtures.

These tests read the real seeds in `evals/fixtures` and generate in memory, so a
drifted seed or a wrong label fails here before it reaches the corpus.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from _label_checks import agent_headings, label_problems
from eval_fixture_coverage import LENS_VALIDATION_PROFILE, coverage
from eval_fixture_gen_lib.core import SEEDS, MutationError, generate, load_tree
from eval_fixture_gen_lib.mutations_code import reactivity
from eval_fixture_gen_lib.mutations_code._site_table import SeedSpec, TableSite
from eval_fixture_gen_lib.mutations_code._targets import rename_target
from eval_graders._common import mentions
from eval_graders.finding_ids import grade_finding_ids
from lens_validation.case_grading import grading_spec

from _repo_root import REPO_ROOT

FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
AGENTS = REPO_ROOT / "plugins" / "dev-team" / "agents"
LENSES = reactivity.LENSES
CLEAN_KINDS = {*reactivity.RENAME_LOCAL.values(), *reactivity.REWORD.values()}
SEED_COUNT = 8
SITE_TABLES = {
    reactivity.REACT: reactivity._REACT_SITES,
    reactivity.VUE: reactivity._VUE_SITES,
    reactivity.ANGULAR: reactivity._ANGULAR_SITES,
}
CODE_FILE = {
    spec.stem: spec.code
    for table in SITE_TABLES.values()
    for spec in reactivity.parse_reactivity_sites(table)
}
EXTENSIONS = {
    reactivity.REACT: ".tsx",
    reactivity.VUE: (".vue", ".ts"),
    reactivity.ANGULAR: ".ts",
}

# The sites whose mutant would not give one unambiguous finding, by reason.
BLOCKED = {
    ("lv-react-search-results", "react-missing-cleanup", 2): "request cancellation",
    ("lv-vue-live-prices", "vue-watch-plain-source", 1): "reactive array",
}


def reactivity_seeds() -> dict:
    return {
        stem: profile
        for stem, profile in sorted(SEEDS.items())
        if profile.agent in LENSES
        and stem.startswith(("lv-react-", "lv-vue-", "lv-ang-"))
    }


def site_cases(*, blocked: bool) -> list:
    """Every (seed, kind, index, target) that plants a defect; blocked or not."""
    return [
        pytest.param(stem, kind, index, target, id=f"{stem}-{kind}-{index}")
        for stem, profile in reactivity_seeds().items()
        for kind, targets in profile.targets.items()
        if kind not in CLEAN_KINDS
        for index, target in enumerate(targets, start=1)
        if bool(target.blocked) == blocked
    ]


def first_site_of_each_kind() -> list:
    cases = {}
    for param in site_cases(blocked=False):
        stem, kind, index, _ = param.values
        cases.setdefault(kind, (reactivity.DEFECT_BY_NAME[kind], stem, index))
    return [pytest.param(*case, id=kind) for kind, case in cases.items()]


def make(seed: str, kind: str, index: int | None = None):
    """Generate in memory from the real corpus; clean kinds take no index."""
    return generate(seed, kind, index, FIXTURES, EXPECTED)


@pytest.mark.parametrize("seed,kind,index,target", site_cases(blocked=False))
def test_a_site_changes_one_hunk_of_one_file_at_its_labelled_line(
    seed, kind, index, target
):
    generated = make(seed, kind, index)

    problems = label_problems(
        load_tree(FIXTURES / seed), generated.tree, target.finding_id
    )

    assert problems == []
    assert target.finding_id.startswith(f"{kind}-{Path(CODE_FILE[seed]).stem}-line-")


@pytest.mark.parametrize("seed,kind,index,target", site_cases(blocked=False))
def test_a_planted_case_grades_as_a_finding_case_with_its_label(
    seed, kind, index, target
):
    generated = make(seed, kind, index)
    lens = SEEDS[seed].agent
    block = generated.entry["agents"][lens]

    grading = grading_spec(lens, generated.entry)

    assert not grading.expects_no_finding
    assert [label["id"] for label in grading.spec["expectedFindingIds"]] == [
        target.finding_id
    ]
    assert block["_calibration"]["mutation"] == f"{kind}:{index}"
    assert block["_calibration"]["seed"] == seed
    assert reactivity.DEFECT_BY_NAME[kind].provenance in block["_calibration"]["note"]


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
    seeds = reactivity_seeds()

    assert len(seeds) == 3 * SEED_COUNT
    for stem, profile in seeds.items():
        entry = json.loads((EXPECTED / f"{stem}.json").read_text(encoding="utf-8"))
        assert grading_spec(profile.agent, entry).expects_no_finding
        assert entry["applicableAgents"] == [profile.agent]
        assert CODE_FILE[stem].endswith(EXTENSIONS[profile.agent])


def test_a_finding_id_names_one_site_of_one_seed():
    for stem, profile in reactivity_seeds().items():
        ids = [
            target.finding_id
            for targets in profile.targets.values()
            for target in targets
            if target.finding_id
        ]
        assert len(ids) == len(set(ids)), stem


@pytest.mark.parametrize("seed", sorted(reactivity_seeds()))
def test_a_reworded_derivative_grades_clean_and_changes_one_comment_line(seed):
    generated = make(seed, reactivity.REWORD[SEEDS[seed].agent])
    code = CODE_FILE[seed]
    before = load_tree(FIXTURES / seed)[code].splitlines()
    after = generated.tree[code].splitlines()

    assert grading_spec(SEEDS[seed].agent, generated.entry).expects_no_finding
    assert len(before) == len(after)
    (changed,) = [
        i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b
    ]
    assert before[changed].lstrip().startswith(("/**", "<!--"))


@pytest.mark.parametrize("seed", sorted(reactivity_seeds()))
def test_a_renamed_derivative_grades_clean_and_only_renames_one_identifier(seed):
    kind = reactivity.RENAME_LOCAL[SEEDS[seed].agent]
    generated = make(seed, kind)
    code = CODE_FILE[seed]
    rename = SEEDS[seed].targets[kind][0].edits[0]
    before = load_tree(FIXTURES / seed)[code]
    after = generated.tree[code]

    assert grading_spec(SEEDS[seed].agent, generated.entry).expects_no_finding
    assert after != before
    assert not re.search(rf"\b{rename.old}\b", after)
    assert re.sub(rf"\b{rename.new}\b", rename.old, after) == before


def grade(entry: dict, lens: str, finding: dict) -> list[str]:
    return grade_finding_ids(entry["agents"][lens], {"issues": [finding]})


def planted_place(entry: dict, lens: str) -> dict:
    """The file and line a report points at to name the planted change."""
    return entry["agents"][lens]["expectedFindingIds"][0]["near"]["places"][0]


@pytest.mark.parametrize("defect,seed,index", first_site_of_each_kind())
def test_a_label_accepts_a_report_in_any_of_its_keywords_and_severities(
    defect, seed, index
):
    entry = make(seed, defect.name, index).entry
    place = planted_place(entry, defect.lens)

    misses = [
        (keyword, severity)
        for keyword in defect.keywords.split("|")
        for severity in defect.severities
        if grade(
            entry,
            defect.lens,
            {"severity": severity, "message": f"a {keyword} issue", **place},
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
        **planted_place(entry, defect.lens),
    }

    failures = grade(entry, defect.lens, finding)

    assert any("no finding matches" in failure for failure in failures)


MISSING_DEP_KEYWORDS = "dependency|dependencies|deps|stale|exhaustive|missing"


def test_the_missing_dependency_summary_contains_none_of_its_grading_keywords():
    defect = next(d for d in reactivity.DEFECTS if d.name == "react-missing-dep")
    keywords = {*MISSING_DEP_KEYWORDS.split("|"), *defect.keywords.split("|")}

    assert [k for k in sorted(keywords) if mentions(defect.summary, k)] == []


@pytest.mark.parametrize("defect", reactivity.DEFECTS, ids=lambda d: d.name)
def test_a_defect_cites_contract_headings_that_exist(defect):
    assert defect.section in agent_headings(defect.lens)


def test_every_defect_belongs_to_the_lens_its_name_prefix_says():
    prefix = {
        reactivity.REACT: "react-",
        reactivity.VUE: "vue-",
        reactivity.ANGULAR: "ang-",
    }

    assert all(d.name.startswith(prefix[d.lens]) for d in reactivity.DEFECTS)


def test_a_site_whose_text_the_seed_lost_is_blocked_not_planted():
    text = "const a = 1;\nconst b = 2;\n"
    sites = [
        TableSite("const missing = 0;", "const missing = 1;"),
        TableSite("const", "let"),
    ]
    defect = reactivity.DEFECT_BY_NAME["react-missing-dep"]

    targets = reactivity.defect_targets(defect, "Seed.tsx", text, sites)

    assert "0 occurrences" in targets[0].blocked
    assert "2 occurrences" in targets[1].blocked


def test_a_rename_onto_a_name_the_file_already_uses_is_blocked():
    spec = SeedSpec("lv-x", "Seed.tsx", None, rename=("Seed", "count", "total"))

    target = rename_target(spec.code, spec.rename, "const total = count + 1;")

    assert "already uses the name `total`" in target.blocked


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (4, ("OrderBoard",)),
        (9, ("ngOnInit",)),
        (1, ()),
    ],
)
def test_the_scope_of_a_site_is_the_declaration_nearest_above_it(line, expected):
    text = (
        "import x from 'y';\n"
        "export function OrderBoard() {\n"
        "  const a = 1;\n"
        "  return a;\n"
        "}\n"
        "class Foo {\n"
        "  value = 1;\n"
        "  ngOnInit(): void {\n"
        "    this.value = 2;\n"
        "  }\n"
        "}\n"
    )

    assert reactivity.scope_names(text, line) == expected


def test_a_site_table_reads_arrow_code_deletions_blocks_and_derivatives():
    table = (
        "## lv-x Seed.tsx\n"
        "@ react-missing-dep }, [a, b]); ==> }, [a]);\n"
        "@ react-missing-cleanup return () => stop(); ==> \n"
        "@ react-missing-cleanup [lines]\n"
        "-   one\n"
        "-   two\n"
        "+   one\n"
        "! reason\n"
        "@ rename Seed old new\n"
        "@ reword /** a */ ==> /** b */\n"
    )

    (spec,) = reactivity.parse_reactivity_sites(table)

    dep = spec.sites["react-missing-dep"][0]
    cleanup, block = spec.sites["react-missing-cleanup"]
    assert (dep.old, dep.new) == ("}, [a, b]);", "}, [a]);")
    assert (cleanup.old, cleanup.new) == ("return () => stop();", "")
    assert (block.old, block.new, block.blocked) == (
        "  one\n  two\n",
        "  one\n",
        "reason",
    )
    assert spec.rename == ("Seed", "old", "new")
    assert (spec.reword.old, spec.reword.new) == ("/** a */", "/** b */")


def test_a_site_table_line_it_cannot_read_is_an_error():
    with pytest.raises(ValueError, match="unreadable"):
        reactivity.parse_reactivity_sites("## lv-x Seed.tsx\nnot a site\n")


def test_the_real_corpus_meets_the_lens_validation_minimums_for_the_three_lenses():
    rows = coverage(AGENTS, EXPECTED, FIXTURES, LENS_VALIDATION_PROFILE, benchmark=())

    gaps = {
        row.agent: row.gap_lines(LENS_VALIDATION_PROFILE)
        for row in rows
        if row.agent in LENSES
    }
    assert gaps == {lens: [] for lens in LENSES}
