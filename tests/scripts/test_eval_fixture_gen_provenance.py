"""The ai-provenance-review seeds give labelled, single-defect Python fixtures.

These tests read the real seeds in `evals/fixtures` and generate in memory, so a
drifted seed or a wrong label fails here before it reaches the corpus.
"""

from __future__ import annotations

import ast
import json

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from _label_checks import agent_headings, label_problems
from eval_fixture_coverage import LENS_VALIDATION_PROFILE, coverage
from eval_fixture_gen_lib.core import SEEDS, MutationError, generate, load_tree
from eval_fixture_gen_lib.mutations_code import provenance_family as prov
from eval_fixture_gen_lib.mutations_code._site_table import TableSite
from eval_graders.finding_ids import grade_finding_ids
from lens_validation.case_grading import grading_spec

from _repo_root import REPO_ROOT

FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
AGENTS = REPO_ROOT / "plugins" / "dev-team" / "agents"
SEED_COUNT = 8


def provenance_seeds() -> dict:
    return {s: p for s, p in sorted(SEEDS.items()) if s.startswith("lv-prov-")}


def site_cases(*, blocked: bool) -> list:
    return [
        pytest.param(stem, kind, index, target, id=f"{stem}-{kind}-{index}")
        for stem, profile in provenance_seeds().items()
        for kind, targets in profile.targets.items()
        if kind not in prov.CLEAN_KINDS
        for index, target in enumerate(targets, start=1)
        if bool(target.blocked) == blocked
    ]


def make(seed: str, kind: str, index: int | None = None):
    return generate(seed, kind, index, FIXTURES, EXPECTED)


@pytest.mark.parametrize("seed,kind,index,target", site_cases(blocked=False))
def test_a_site_changes_one_hunk_of_the_seed_file_at_its_labelled_line(
    seed, kind, index, target
):
    generated = make(seed, kind, index)

    problems = label_problems(
        load_tree(FIXTURES / seed), generated.tree, target.finding_id
    )

    assert problems == []
    block = generated.entry["agents"][prov.AI_PROVENANCE]
    assert not grading_spec(prov.AI_PROVENANCE, generated.entry).expects_no_finding
    assert [f["id"] for f in block["expectedFindingIds"]] == [target.finding_id]
    assert block["_calibration"]["mutation"] == f"{kind}:{index}"
    assert prov.DEFECT_BY_NAME[kind].provenance in block["_calibration"]["note"]


def balanced(text: str) -> bool:
    return all(text.count(a) == text.count(b) for a, b in ("()", "[]", "{}"))


@pytest.mark.parametrize("seed,kind,index,target", site_cases(blocked=False))
def test_a_mutant_parses_and_keeps_its_brackets_balanced(seed, kind, index, target):
    before = load_tree(FIXTURES / seed)
    mutant = make(seed, kind, index).tree

    for path, text in mutant.items():
        ast.parse(text, filename=path)
        assert balanced(text) and balanced(before[path]), path


def is_comment_block(text: str) -> bool:
    return all(line.lstrip().startswith("#") or not line for line in text.split("\n"))


def test_every_site_deletes_or_replaces_whole_comment_lines():
    cut = [
        f"{spec.stem}: {kind}: {site.old!r} => {site.new!r}"
        for specs in prov.seed_specs(prov._PROVENANCE_SITES).values()
        for spec in specs
        for kind, sites in spec.sites.items()
        for site in sites
        if not site.blocked
        and not (is_comment_block(site.old) and is_comment_block(site.new))
    ]

    assert cut == []


def test_the_comment_check_fails_on_an_edit_cut_inside_a_statement():
    assert is_comment_block("    # Rule R1: zone 1.\n")
    assert not is_comment_block("    assert shipping_cost(1, 1.0) == 499\n")
    assert not balanced("assert f(1, (2)")


def test_a_planted_edit_leaves_no_evidence_where_it_claims_to():
    """A deleting kind leaves the code line it explained with no comment above it."""
    for stem, kind, index in [
        ("lv-prov-shipping-rates", "prov-magic-assertion-uncited", 1),
        ("lv-prov-shipping-rates", "prov-rationale-drop", 1),
    ]:
        seed = load_tree(FIXTURES / stem)
        mutant = make(stem, kind, index).tree
        before = sum(text.count("#") for text in seed.values())
        after = sum(text.count("#") for text in mutant.values())

        assert after < before, (stem, kind)


def test_a_blocked_site_refuses_with_its_reason():
    text = "# note\nx = 1\n"
    sites = [TableSite("# note\n", "", "an ambiguous site")]

    (target,) = prov.defect_targets(
        prov.DEFECT_BY_NAME["prov-rationale-drop"], "x.py", text, sites
    )

    assert target.blocked == "an ambiguous site"
    with pytest.raises(MutationError, match="does not exist"):
        make("lv-prov-shipping-rates", "prov-rationale-drop", 99)


def test_site_text_that_is_not_in_the_seed_exactly_once_is_blocked():
    text = "# a\nx = 1\n# a\ny = 2\n"
    sites = [TableSite("# a\n", ""), TableSite("# b\n", "")]

    targets = prov.defect_targets(
        prov.DEFECT_BY_NAME["prov-rationale-drop"], "x.py", text, sites
    )

    assert [
        ("2 occurrences" in t.blocked, "0 occurrences" in t.blocked) for t in targets
    ] == [(True, False), (False, True)]


def test_every_declared_seed_is_registered_with_a_clean_expected_entry():
    seeds = provenance_seeds()

    assert len(seeds) == SEED_COUNT
    for stem in seeds:
        entry = json.loads((EXPECTED / f"{stem}.json").read_text(encoding="utf-8"))
        assert grading_spec(prov.AI_PROVENANCE, entry).expects_no_finding
        assert entry["applicableAgents"] == [prov.AI_PROVENANCE]


def test_a_finding_id_names_one_site_of_one_seed():
    for stem, profile in provenance_seeds().items():
        ids = [
            t.finding_id
            for targets in profile.targets.values()
            for t in targets
            if t.finding_id
        ]
        assert len(ids) == len(set(ids)), stem


@pytest.mark.parametrize("seed", sorted(provenance_seeds()))
def test_the_clean_seed_parses_and_each_clean_derivative_changes_only_comments_or_a_name(
    seed,
):
    before = load_tree(FIXTURES / seed)
    reworded = make(seed, prov.REWORD)
    renamed = make(seed, prov.RENAME_LOCAL)

    for generated in (reworded, renamed):
        assert grading_spec(prov.AI_PROVENANCE, generated.entry).expects_no_finding
        for path, text in generated.tree.items():
            ast.parse(text, filename=path)
            assert balanced(text) and balanced(before[path]), path
    changed = [p for p in reworded.tree if reworded.tree[p] != before[p]]
    assert len(changed) == 1
    strip = lambda text: [
        line for line in text.split("\n") if not line.lstrip().startswith("#")
    ]
    assert strip(reworded.tree[changed[0]]) == strip(before[changed[0]])


def grade(entry: dict, finding: dict) -> list[str]:
    return grade_finding_ids(entry["agents"][prov.AI_PROVENANCE], {"issues": [finding]})


@pytest.mark.parametrize("defect", prov.DEFECTS, ids=lambda d: d.name)
def test_a_label_accepts_each_keyword_and_refuses_a_severity_off_the_contract(defect):
    seed, targets = next(
        (s, p.targets[defect.name])
        for s, p in provenance_seeds().items()
        if defect.name in p.targets
    )
    entry = make(seed, defect.name, 1).entry
    place = entry["agents"][prov.AI_PROVENANCE]["expectedFindingIds"][0]["near"][
        "places"
    ][0]
    wrong = next(
        s for s in ("error", "warning", "suggestion") if s not in defect.severities
    )

    misses = [
        keyword
        for keyword in defect.keywords.split("|")
        if grade(
            entry,
            {
                "severity": defect.severities[0],
                "message": f"a {keyword} issue",
                **place,
            },
        )
    ]
    refused = grade(
        entry,
        {
            "severity": wrong,
            "message": f"a {defect.keywords.split('|')[0]} issue",
            **place,
        },
    )

    assert targets
    assert not misses
    assert any("no finding matches" in failure for failure in refused)


@pytest.mark.parametrize("defect", prov.DEFECTS, ids=lambda d: d.name)
def test_a_defect_cites_a_contract_heading_that_exists(defect):
    assert defect.section in agent_headings(prov.AI_PROVENANCE)


def test_every_defect_kind_has_a_site_in_some_seed():
    planted = {kind for p in provenance_seeds().values() for kind in p.targets}

    assert {d.name for d in prov.DEFECTS} <= planted


def test_the_real_corpus_meets_the_lens_validation_minimums():
    rows = coverage(AGENTS, EXPECTED, FIXTURES, LENS_VALIDATION_PROFILE, benchmark=())

    (row,) = [r for r in rows if r.agent == prov.AI_PROVENANCE]

    assert row.gap_lines(LENS_VALIDATION_PROFILE) == []
