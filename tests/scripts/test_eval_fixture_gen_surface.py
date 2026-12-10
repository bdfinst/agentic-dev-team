"""The security-review and doc-review seeds give labelled, single-defect fixtures.

These tests read the real seeds in `evals/fixtures` and generate in memory, so a
drifted seed or a wrong label fails here before it reaches the corpus.
"""

from __future__ import annotations

import ast
import difflib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from eval_fixture_coverage import LENS_VALIDATION_PROFILE, coverage
from eval_fixture_gen_lib.core import SEEDS, MutationError, generate, load_tree
from eval_fixture_gen_lib.mutations_code import surface
from eval_graders.finding_ids import grade_finding_ids
from lens_validation.case_grading import grading_spec

from _repo_root import REPO_ROOT

FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
AGENTS = REPO_ROOT / "plugins" / "dev-team" / "agents"
GENERATOR = REPO_ROOT / "scripts" / "eval_fixture_gen.py"
LENSES = (surface.SECURITY, surface.DOC)
CLEAN_KINDS = {*surface.RENAME_LOCAL.values(), *surface.REWORD.values()}
SEED_COUNT = 8
SITE_TABLES = {
    surface.SECURITY: surface._SECURITY_SITES,
    surface.DOC: surface._DOC_SITES,
}
CODE_FILE = {
    spec.stem: spec.code
    for table in SITE_TABLES.values()
    for spec in surface.parse_sites(table)
}

# The sites whose mutant would not give one unambiguous finding, by reason.
BLOCKED = {
    ("lv-sec-notes-api", "sec-authz-drop", 4): "already enforces ownership",
    ("lv-sec-report-export", "sec-shell-injection", 3): "no caller-controlled string",
    ("lv-doc-config-loader", "doc-phantom-param", 2): "takes **overrides",
    ("lv-sec-password-reset", "sec-timing-compare", 2): "equals presented whatever",
}


def surface_seeds() -> dict:
    return {
        stem: profile
        for stem, profile in sorted(SEEDS.items())
        if profile.agent in LENSES and stem.startswith(("lv-sec-", "lv-doc-"))
    }


def site_cases(*, blocked: bool) -> list:
    """Every (seed, kind, index, target) that plants a defect; blocked or not."""
    return [
        pytest.param(stem, kind, index, target, id=f"{stem}-{kind}-{index}")
        for stem, profile in surface_seeds().items()
        for kind, targets in profile.targets.items()
        if kind not in CLEAN_KINDS
        for index, target in enumerate(targets, start=1)
        if bool(target.blocked) == blocked
    ]


def first_site_of_each_kind() -> list:
    cases = {}
    for param in site_cases(blocked=False):
        stem, kind, index, _ = param.values
        cases.setdefault(kind, (surface.DEFECT_BY_NAME[kind], stem, index))
    return [pytest.param(*case, id=kind) for kind, case in cases.items()]


def make(seed: str, kind: str, index: int | None = None):
    """Generate in memory from the real corpus; clean kinds take no index."""
    return generate(seed, kind, index, FIXTURES, EXPECTED)


def hunks(before: str, after: str) -> list[tuple]:
    matcher = difflib.SequenceMatcher(
        None,
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        autojunk=False,
    )
    return [op for op in matcher.get_opcodes() if op[0] != "equal"]


def changed_files(seed: str, tree: dict[str, str]) -> dict[str, list[tuple]]:
    seed_tree = load_tree(FIXTURES / seed)
    assert tree.keys() == seed_tree.keys()
    return {
        path: hunks(seed_tree[path], text)
        for path, text in tree.items()
        if text != seed_tree[path]
    }


def labelled_line(finding_id: str) -> int:
    return int(re.search(r"-line-(\d+)(?:-\d+)?$", finding_id).group(1))


@pytest.mark.parametrize("seed,kind,index,target", site_cases(blocked=False))
def test_a_site_changes_one_hunk_of_one_file_at_its_labelled_line(
    seed, kind, index, target
):
    generated = make(seed, kind, index)

    changes = changed_files(seed, generated.tree)

    (path,) = changes
    ((_, _, _, first, last),) = changes[path]  # the hunk in the mutant's lines
    assert path.endswith(".md") == surface.DEFECT_BY_NAME[kind].in_readme
    assert first < labelled_line(target.finding_id) <= max(last, first + 1)
    if path.endswith(".py"):
        ast.parse(generated.tree[path])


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
    assert surface.DEFECT_BY_NAME[kind].provenance in block["_calibration"]["note"]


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
    seeds = surface_seeds()

    assert len(seeds) == 2 * SEED_COUNT
    for stem, profile in seeds.items():
        entry = json.loads((EXPECTED / f"{stem}.json").read_text(encoding="utf-8"))
        assert grading_spec(profile.agent, entry).expects_no_finding
        assert entry["applicableAgents"] == [profile.agent]


def test_a_finding_id_names_one_site_of_one_seed():
    for stem, profile in surface_seeds().items():
        ids = [
            target.finding_id
            for targets in profile.targets.values()
            for target in targets
            if target.finding_id
        ]
        assert len(ids) == len(set(ids)), stem


def without_docstrings(tree: ast.AST) -> str:
    scopes = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        is_doc = (
            isinstance(node, scopes)
            and body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        )
        if is_doc:
            del body[0]
    return ast.dump(tree)


def renamed_back(tree: ast.AST, new: str, old: str) -> str:
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == new:
            node.id = old
    return ast.dump(tree)


@pytest.mark.parametrize("seed", sorted(surface_seeds()))
def test_a_reworded_derivative_grades_clean_and_changes_only_a_docstring(seed):
    kind = surface.REWORD[SEEDS[seed].agent]
    generated = make(seed, kind)
    code = CODE_FILE[seed]
    before = ast.parse(load_tree(FIXTURES / seed)[code])
    after = ast.parse(generated.tree[code])

    assert grading_spec(SEEDS[seed].agent, generated.entry).expects_no_finding
    assert set(changed_files(seed, generated.tree)) == {code}
    assert ast.dump(after) != ast.dump(before)
    assert without_docstrings(after) == without_docstrings(before)


@pytest.mark.parametrize("seed", sorted(surface_seeds()))
def test_a_renamed_derivative_grades_clean_and_changes_only_a_local_name(seed):
    kind = surface.RENAME_LOCAL[SEEDS[seed].agent]
    generated = make(seed, kind)
    code = CODE_FILE[seed]
    rename = SEEDS[seed].targets[kind][0].edits[0]
    before = ast.parse(load_tree(FIXTURES / seed)[code])
    after = ast.parse(generated.tree[code])

    assert grading_spec(SEEDS[seed].agent, generated.entry).expects_no_finding
    assert set(changed_files(seed, generated.tree)) == {code}
    assert ast.dump(after) != ast.dump(before)
    assert renamed_back(after, rename.new, rename.old) == ast.dump(before)


def grade(entry: dict, lens: str, finding: dict) -> list[str]:
    return grade_finding_ids(entry["agents"][lens], {"issues": [finding]})


@pytest.mark.parametrize("defect,seed,index", first_site_of_each_kind())
def test_a_label_accepts_a_report_in_any_of_its_keywords_and_severities(
    defect, seed, index
):
    entry = make(seed, defect.name, index).entry

    misses = [
        (keyword, severity)
        for keyword in defect.keywords.split("|")
        for severity in defect.severities
        if grade(
            entry, defect.lens, {"severity": severity, "message": f"a {keyword} issue"}
        )
    ]

    assert not misses


@pytest.mark.parametrize("defect,seed,index", first_site_of_each_kind())
def test_a_label_ignores_a_keyword_that_only_the_file_name_echoes(defect, seed, index):
    entry = make(seed, defect.name, index).entry
    echo = {
        "severity": defect.severities[0],
        "file": f"{seed}-{defect.name}-{index}/{defect.keywords.split('|')[0]}.py",
        "message": "nothing the label names",
    }

    failures = grade(entry, defect.lens, echo)

    assert any("no finding matches" in failure for failure in failures)


@pytest.mark.parametrize("defect,seed,index", first_site_of_each_kind())
def test_a_label_refuses_a_severity_the_contract_does_not_give_the_defect(
    defect, seed, index
):
    entry = make(seed, defect.name, index).entry
    wrong = next(
        s for s in ("error", "warning", "suggestion") if s not in defect.severities
    )
    finding = {"severity": wrong, "message": f"a {defect.keywords.split('|')[0]} issue"}

    failures = grade(entry, defect.lens, finding)

    assert any("no finding matches" in failure for failure in failures)


@pytest.mark.parametrize("defect", surface.DEFECTS, ids=lambda d: d.name)
def test_a_defect_cites_contract_headings_that_exist(defect):
    lines = (AGENTS / f"{defect.lens}.md").read_text(encoding="utf-8").splitlines()
    headings = {line.lstrip("#").strip() for line in lines if line.startswith("#")}

    assert defect.section in headings
    if defect.knowledge:
        owasp = (REPO_ROOT / surface._OWASP_FILE).read_text(encoding="utf-8")
        assert f"## {defect.knowledge}" in owasp.splitlines()


def copy_seed(corpus: Path, seed: str) -> None:
    shutil.copytree(FIXTURES / seed, corpus / "fixtures" / seed)
    (corpus / "expected").mkdir(exist_ok=True)
    shutil.copy(EXPECTED / f"{seed}.json", corpus / "expected" / f"{seed}.json")


def run_cli(corpus: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            "-B",
            str(GENERATOR),
            *args,
            "--fixtures-dir",
            str(corpus / "fixtures"),
            "--expected-dir",
            str(corpus / "expected"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_cli_writes_a_defect_fixture_and_refuses_a_blocked_site(tmp_path: Path):
    seed = "lv-sec-notes-api"
    copy_seed(tmp_path, seed)

    written = run_cli(
        tmp_path, "--seed", seed, "--mutation", "sec-sql-format", "--index", "2"
    )
    refused = run_cli(
        tmp_path, "--seed", seed, "--mutation", "sec-authz-drop", "--index", "4"
    )

    stem = f"{seed}-sec-sql-format-2"
    mutant = (tmp_path / "fixtures" / stem / "notes.py").read_text(encoding="utf-8")
    assert written.returncode == 0, written.stderr
    assert "title = '{title}'" in mutant
    assert (tmp_path / "expected" / f"{stem}.json").is_file()
    assert refused.returncode == 1
    assert "already enforces ownership" in refused.stderr
    assert not (tmp_path / "fixtures" / f"{seed}-sec-authz-drop-4").exists()


def test_a_clean_kind_takes_no_index_through_the_cli(tmp_path: Path):
    seed = "lv-doc-cart-pricing"
    copy_seed(tmp_path, seed)

    written = run_cli(tmp_path, "--seed", seed, "--mutation", "doc-reword-docstring")
    indexed = run_cli(
        tmp_path, "--seed", seed, "--mutation", "doc-reword-docstring", "--index", "1"
    )

    assert written.returncode == 0, written.stderr
    assert (tmp_path / "fixtures" / f"{seed}-doc-reword-docstring").is_dir()
    assert indexed.returncode == 1
    assert "takes no --index" in indexed.stderr


def test_the_real_corpus_meets_the_lens_validation_minimums_for_both_lenses():
    rows = coverage(AGENTS, EXPECTED, FIXTURES, LENS_VALIDATION_PROFILE, benchmark=())

    gaps = [
        line
        for row in rows
        if row.agent in LENSES
        for line in row.gap_lines(LENS_VALIDATION_PROFILE)
    ]
    assert gaps == []
