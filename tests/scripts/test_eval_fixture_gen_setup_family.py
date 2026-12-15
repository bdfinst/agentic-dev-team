"""The claude-setup-review seeds give labelled, single-defect Claude Code setups.

These tests read the real seeds in `evals/fixtures` and generate in memory, so a
drifted seed or a wrong label fails here before it reaches the corpus.
"""

from __future__ import annotations

import json
import re
import shutil

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from _label_checks import agent_headings, label_problems
from eval_fixture_coverage import LENS_VALIDATION_PROFILE, coverage
from eval_fixture_gen_lib.core import SEEDS, MutationError, generate, load_tree
from eval_fixture_gen_lib.mutations_code import setup_family as setup
from eval_fixture_gen_lib.mutations_code._site_table import TableSite
from eval_graders.finding_ids import grade_finding_ids
from lens_validation.case_grading import grading_spec

from _repo_root import REPO_ROOT

FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
AGENTS = REPO_ROOT / "plugins" / "dev-team" / "agents"
SEED_COUNT = 8

# The sites whose mutant would not give one unambiguous finding, by reason.
BLOCKED = {
    ("lv-setup-recipe-box", "setup-rule-vague", 1): "already lists the checks",
}

# Kinds that change an agent's frontmatter, and the key each one acts on.
FRONTMATTER_KEY = {
    "setup-agent-name-invalid": "name",
    "setup-agent-name-missing": "name",
    "setup-agent-description-missing": "description",
    "setup-agent-description-empty": "description",
    "setup-agent-model-invalid": "model",
    "setup-agent-effort-invalid": "effort",
    "setup-agent-memory-invalid": "memory",
    "setup-agent-background-invalid": "background",
    "setup-agent-isolation-invalid": "isolation",
    "setup-agent-color-invalid": "color",
    "setup-agent-maxturns-invalid": "maxTurns",
}
KEY_REMOVED = {"setup-agent-name-missing", "setup-agent-description-missing"}
KEY_ADDED = {"setup-agent-unsupported-field", "setup-agent-unknown-field"}
SECTION_HEADING = {
    "setup-section-architecture-drop": "## Architecture",
    "setup-section-structure-drop": "## Directory Structure",
    "setup-section-commands-drop": "## Commands",
    "setup-section-conventions-drop": "## Coding Conventions",
}


def setup_seeds() -> dict:
    return {s: p for s, p in sorted(SEEDS.items()) if s.startswith("lv-setup-")}


def site_cases(*, blocked: bool) -> list:
    return [
        pytest.param(stem, kind, index, target, id=f"{stem}-{kind}-{index}")
        for stem, profile in setup_seeds().items()
        for kind, targets in profile.targets.items()
        if kind not in setup.CLEAN_KINDS
        for index, target in enumerate(targets, start=1)
        if bool(target.blocked) == blocked
    ]


def make(seed: str, kind: str, index: int | None = None):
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
    assert target.finding_id.startswith(f"{kind}-")


@pytest.mark.parametrize("seed,kind,index,target", site_cases(blocked=False))
def test_a_planted_case_grades_as_a_finding_case_with_its_label(
    seed, kind, index, target
):
    generated = make(seed, kind, index)
    block = generated.entry["agents"][setup.SETUP]

    grading = grading_spec(setup.SETUP, generated.entry)

    assert not grading.expects_no_finding
    assert [label["id"] for label in grading.spec["expectedFindingIds"]] == [
        target.finding_id
    ]
    assert block["_calibration"]["mutation"] == f"{kind}:{index}"
    assert block["_calibration"]["seed"] == seed
    assert setup.DEFECT_BY_NAME[kind].provenance in block["_calibration"]["note"]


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
    seeds = setup_seeds()

    assert len(seeds) == SEED_COUNT
    for stem, profile in seeds.items():
        entry = json.loads((EXPECTED / f"{stem}.json").read_text(encoding="utf-8"))
        assert grading_spec(profile.agent, entry).expects_no_finding
        assert entry["applicableAgents"] == [setup.SETUP]


def test_a_finding_id_names_one_site_of_one_seed():
    for stem, profile in setup_seeds().items():
        ids = [
            target.finding_id
            for targets in profile.targets.values()
            for target in targets
            if target.finding_id
        ]
        assert len(ids) == len(set(ids)), stem


# --- a mutant keeps the seed's structure -------------------------------------------


def frontmatter(text: str) -> tuple[dict[str, str], str]:
    """The frontmatter keys of an agent file and its body; a broken block raises."""
    lines = text.split("\n")
    assert lines[0] == "---", "the file does not open with a frontmatter fence"
    end = lines.index("---", 1)
    keys = {}
    for line in lines[1:end]:
        found = re.fullmatch(r"([A-Za-z][\w-]*):(?: (.*))?", line)
        assert found, f"not a `key: value` line: {line!r}"
        keys[found[1]] = found[2] or ""
    return keys, "\n".join(lines[end + 1 :])


def headings(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("#")]


def agent_files(tree: dict[str, str]) -> list[str]:
    return sorted(p for p in tree if "/agents/" in p and p.endswith(".md"))


def changed_lines(before: str, after: str) -> list[str]:
    old = before.splitlines()
    return [line for line in after.splitlines() if line not in old]


@pytest.mark.parametrize("seed,kind,index,target", site_cases(blocked=False))
def test_a_mutant_keeps_the_structure_of_its_seed_outside_the_defect(
    seed, kind, index, target
):
    before = load_tree(FIXTURES / seed)
    after = make(seed, kind, index).tree
    (path,) = [p for p in after if after[p] != before.get(p)]

    for agent in agent_files(before):
        keys, body = frontmatter(before[agent])
        if agent != path:
            assert after[agent] == before[agent]
            continue
        new_keys, new_body = frontmatter(after[agent])
        assert new_body == body
        if kind in KEY_REMOVED:
            assert set(new_keys) == set(keys) - {FRONTMATTER_KEY[kind]}
        elif kind in KEY_ADDED:
            assert len(set(new_keys) - set(keys)) == 1
            assert set(keys) <= set(new_keys)
        else:
            assert set(new_keys) == set(keys)
            assert [k for k in keys if new_keys[k] != keys[k]] == [
                FRONTMATTER_KEY[kind]
            ]

    if kind not in FRONTMATTER_KEY and kind not in KEY_ADDED:
        assert path not in agent_files(before)
    if path == "CLAUDE.md":
        expected = [h for h in headings(before[path]) if h != SECTION_HEADING.get(kind)]
        assert headings(after[path]) == expected
        assert after[path].startswith("# ")
        assert after[path].count("`") % 2 == 0
    for line in changed_lines(before[path], after[path]):
        assert line.count("`") % 2 == 0, line
        assert line.count("(") == line.count(")"), line
        assert line.count("[") == line.count("]"), line


def test_every_planted_edit_is_made_of_whole_lines():
    for spec in setup.parse_setup_sites(setup._SETUP_SITES):
        for kind, sites in spec.sites.items():
            for at in sites:
                for text in (at.site.old, at.site.new):
                    assert text == "" or text.endswith("\n"), (spec.stem, kind, at.path)


@pytest.mark.parametrize("seed", sorted(setup_seeds()))
def test_a_seed_is_a_clean_setup_whose_agents_parse_and_whose_references_resolve(seed):
    tree = load_tree(FIXTURES / seed)
    missing = []
    for path, text in tree.items():
        if path.endswith(".md"):
            for token in re.findall(r"`([A-Za-z0-9_./-]+)`", text):
                looks_like_path = "/" in token or re.search(
                    r"\.(py|ts|tsx|go|rs|sh|md|json|yaml|toml|proto)$", token
                )
                resolves = token in tree or any(p.startswith(token) for p in tree)
                if looks_like_path and not resolves:
                    missing.append((path, token))
    makefile = tree.get("Makefile", "")
    targets = set(re.findall(r"^([a-z][\w-]*):", makefile, re.MULTILINE))
    scripts = set(json.loads(tree.get("package.json", "{}")).get("scripts", {}))
    unknown = []
    for path, text in tree.items():
        if not path.endswith(".md"):
            continue
        for target in re.findall(r"`make ([\w-]+)`", text):
            if target not in targets:
                unknown.append((path, target))
        for script in re.findall(r"`npm (?:run )?([\w:-]+)`", text):
            if script not in scripts:
                unknown.append((path, script))

    assert missing == []
    assert unknown == []
    assert len(agent_files(tree)) == 3
    for agent in agent_files(tree):
        keys, _ = frontmatter(tree[agent])
        assert {"name", "description"} <= set(keys)


# --- clean derivatives ------------------------------------------------------------


@pytest.mark.parametrize("kind", setup.CLEAN_KINDS)
@pytest.mark.parametrize("seed", sorted(setup_seeds()))
def test_a_reworded_derivative_grades_clean_and_changes_one_line_of_prose(seed, kind):
    generated = make(seed, kind)
    before = load_tree(FIXTURES / seed)
    (path,) = [p for p in generated.tree if generated.tree[p] != before[p]]
    old, new = before[path].splitlines(), generated.tree[path].splitlines()

    assert grading_spec(setup.SETUP, generated.entry).expects_no_finding
    assert len(old) == len(new)
    assert sum(a != b for a, b in zip(old, new, strict=True)) == 1
    if path.endswith("CLAUDE.md"):
        assert headings(before[path]) == headings(generated.tree[path])
    else:
        assert frontmatter(before[path])[0] == frontmatter(generated.tree[path])[0]


# --- labels -----------------------------------------------------------------------


def grade(entry: dict, finding: dict) -> list[str]:
    return grade_finding_ids(entry["agents"][setup.SETUP], {"issues": [finding]})


def planted_place(entry: dict) -> dict:
    return entry["agents"][setup.SETUP]["expectedFindingIds"][0]["near"]["places"][0]


def first_site_of_each_kind() -> list:
    cases = {}
    for param in site_cases(blocked=False):
        stem, kind, index, _ = param.values
        cases.setdefault(kind, (setup.DEFECT_BY_NAME[kind], stem, index))
    return [pytest.param(*case, id=kind) for kind, case in cases.items()]


def test_every_defect_has_a_site_in_the_corpus():
    assert {p.values[1] for p in site_cases(blocked=False)} == set(setup.DEFECT_BY_NAME)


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
            entry,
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
        **planted_place(entry),
    }

    failures = grade(entry, finding)

    assert any("no finding matches" in failure for failure in failures)


@pytest.mark.parametrize("defect", setup.DEFECTS, ids=lambda d: d.name)
def test_a_defect_cites_a_contract_heading_that_exists(defect):
    assert defect.section in agent_headings(setup.SETUP)


# --- the site table ---------------------------------------------------------------


def test_a_site_whose_text_the_seed_lost_is_blocked_not_planted():
    tree = {"CLAUDE.md": "- one\n- one\n- two\n"}
    sites = [
        setup.SiteAt("CLAUDE.md", TableSite("- missing\n", "- other\n")),
        setup.SiteAt("CLAUDE.md", TableSite("- one\n", "- uno\n")),
    ]
    defect = setup.DEFECT_BY_NAME["setup-path-missing"]

    targets = setup.defect_targets(defect, tree, sites)

    assert "0 occurrences" in targets[0].blocked
    assert "2 occurrences" in targets[1].blocked


def test_a_site_table_reads_files_whole_lines_insertions_blanks_and_blocks():
    table = (
        "## lv-x\n"
        "@ setup-agent-unknown-field agents/a.md\n"
        "- color: green\n"
        "+ color: green\n"
        "+ version: 2\n"
        "@ setup-section-overview-drop CLAUDE.md\n"
        "- Overview line.\n"
        "-\n"
        "! reason\n"
    )

    (spec,) = setup.parse_setup_sites(table)

    (insert,) = spec.sites["setup-agent-unknown-field"]
    (drop,) = spec.sites["setup-section-overview-drop"]
    assert insert.path == "agents/a.md"
    assert (insert.site.old, insert.site.new) == (
        "color: green\n",
        "color: green\nversion: 2\n",
    )
    assert (drop.site.old, drop.site.new, drop.site.blocked) == (
        "Overview line.\n\n",
        "",
        "reason",
    )


def test_a_site_table_line_it_cannot_read_is_an_error():
    with pytest.raises(ValueError, match="unreadable"):
        setup.parse_setup_sites("## lv-x\nnot a site\n")


# --- the gate ---------------------------------------------------------------------


def test_the_real_corpus_meets_the_lens_validation_minimums():
    rows = coverage(AGENTS, EXPECTED, FIXTURES, LENS_VALIDATION_PROFILE, benchmark=())

    (row,) = [r for r in rows if r.agent == setup.SETUP]

    assert row.gap_lines(LENS_VALIDATION_PROFILE) == []


def test_the_gate_fails_when_a_whole_seed_is_missing_from_the_corpus(tmp_path):
    seed = "lv-setup-recipe-box"
    for path in EXPECTED.glob("lv-setup-*.json"):
        if not path.stem.startswith(seed):
            shutil.copy(path, tmp_path / path.name)

    rows = coverage(AGENTS, tmp_path, FIXTURES, LENS_VALIDATION_PROFILE, benchmark=())

    (row,) = [r for r in rows if r.agent == setup.SETUP]
    assert row.gap_lines(LENS_VALIDATION_PROFILE)
    assert len(row.seeds) == SEED_COUNT - 1
