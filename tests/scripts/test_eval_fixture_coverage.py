"""The lens-validation profile of `scripts/eval_fixture_coverage.py`.

Default mode is covered in `tests/repo/test_eval_fixture_coverage.py`; here a
golden run pins that adding the profile left its output alone, and each test of
the lens-validation mode builds the smallest corpus that shows one rule.
"""

from __future__ import annotations

import csv
import importlib.util
import itertools
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import eval_fixture_coverage as efc

COVERAGE = REPO_ROOT / "scripts" / "eval_fixture_coverage.py"
SELECT_LENSES = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "select_lenses.py"


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(COVERAGE), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class Corpus:
    """A throwaway agents, expected and fixtures tree for one coverage run."""

    def __init__(self, root: Path) -> None:
        self.agents = root / "agents"
        self.expected = root / "expected"
        self.fixtures = root / "fixtures"
        for directory in (self.agents, self.expected, self.fixtures):
            directory.mkdir()

    def agent(self, name: str) -> None:
        (self.agents / f"{name}.md").write_text(f"---\nname: {name}\n---\n")

    def case(
        self,
        stem: str,
        agent: str | tuple[str, ...],
        status: str,
        *,
        seed: str | None = None,
        hard: bool = False,
        mustMention: tuple[str, ...] = ("defect",),
    ) -> None:
        """A case with a fixture and a verdict block per agent; `pass` is clean."""
        block: dict = {"expectedStatus": status}
        if status != "pass":
            block["mustMention"] = list(mustMention)
        if hard:
            block["hard"] = {"reason": "distractor", "note": "looks wrong, is not"}
        if seed:
            block["_calibration"] = {"source": "generated", "seed": seed}
        (self.fixtures / f"{stem}.ts").write_text("export {};\n")
        agents = (agent,) if isinstance(agent, str) else agent
        entry = {"fixture": stem, "agents": {name: block for name in agents}}
        (self.expected / f"{stem}.json").write_text(json.dumps(entry))

    def raw_case(self, stem: str, agent: str, block: dict) -> None:
        """A case with a fixture and exactly `block` as the agent's expected block."""
        (self.fixtures / f"{stem}.ts").write_text("export {};\n")
        entry = {"fixture": stem, "agents": {agent: block}}
        (self.expected / f"{stem}.json").write_text(json.dumps(entry))

    def args(self) -> list[str]:
        return [
            "--agents-dir",
            str(self.agents),
            "--expected-dir",
            str(self.expected),
            "--fixtures-dir",
            str(self.fixtures),
        ]


@pytest.fixture
def corpus(tmp_path: Path) -> Corpus:
    return Corpus(tmp_path)


def test_default_mode_output_and_exit_status_are_unchanged(corpus: Corpus) -> None:
    # Golden output captured from the script before threshold profiles existed.
    corpus.agent("demo-review")
    corpus.agent("spec-reviewer")
    corpus.case("a", "demo-review", "fail", hard=True)
    corpus.case("b", "demo-review", "pass")
    for i in range(6):
        corpus.case(f"s{i}", "spec-reviewer", "fail", seed="one" if i < 5 else "two")
    corpus.case("c", "spec-reviewer", "pass")
    res = _run(*corpus.args())
    assert res.returncode == 1
    assert res.stdout == (
        "agent          fixtures  finding  hard  clean  seeds  gaps\n"
        "demo-review           2        1     1      1      1  2/5 fixtures, 1/2 hard\n"
        "spec-reviewer         7        6     0      1      2"
        "  7/12 fixtures, 6/8 finding, 0/2 hard, 1/2 clean, 2/3 seeds\n"
    )
    assert res.stderr == (
        "\n2 review agent(s) below the minimum: demo-review, spec-reviewer\n"
    )


LENS = "naming-review"


def _lens_run(corpus: Corpus, tmp_path: Path) -> subprocess.CompletedProcess:
    """Run lens-validation mode on `corpus` with no Defects4J or BugsJS data."""
    empty_benchmark = tmp_path / "benchmark"
    empty_benchmark.mkdir()
    return _run(
        *corpus.args(),
        "--lens-validation",
        "--benchmark-fixtures-dir",
        str(empty_benchmark),
    )


def _lens_cases(
    corpus: Corpus, lens: str, finding: int, clean: int, seeds: int
) -> None:
    """`finding` finding cases spread evenly over `seeds` seeds, plus `clean` clean cases."""
    assert seeds > 0 or finding == 0, "finding cases need at least one seed"
    for i in range(finding):
        corpus.case(f"{lens}-f{i}", lens, "fail", seed=f"seed{i % seeds}")
    for i in range(clean):
        corpus.case(f"{lens}-c{i}", lens, "pass")


def _other_lenses_meet_every_minimum(corpus: Corpus, short_lens: str = LENS) -> None:
    """Every roster lens but `short_lens` gets 80 finding cases over 8 seeds and 20 clean ones."""
    _roster_meets_every_minimum(
        corpus, tuple(name for name in _selector_roster() if name != short_lens)
    )


def _roster_meets_every_minimum(corpus: Corpus, roster: tuple[str, ...]) -> None:
    for i in range(80):
        corpus.case(f"ok-f{i}", roster, "fail", seed=f"seed{i % 8}")
    for i in range(20):
        corpus.case(f"ok-c{i}", roster, "pass")


def _gap_lines(res: subprocess.CompletedProcess, lens: str) -> list[str]:
    return [line for line in res.stdout.splitlines() if line.startswith(f"{lens}: ")]


def _assert_only_lens_is_short(res: subprocess.CompletedProcess, lens: str) -> None:
    assert res.returncode == 1
    assert res.stderr.endswith(f"\n1 review agent(s) below the minimum: {lens}\n"), (
        res.stderr
    )


@pytest.mark.parametrize(
    ("finding", "clean", "seeds", "gaps"),
    [
        (79, 20, 8, ["finding has 79, needs 80, short by 1"]),
        (80, 19, 8, ["clean has 19, needs 20, short by 1"]),
        (80, 20, 7, ["seeds has 7, needs 8, short by 1"]),
        (
            0,
            0,
            0,
            [
                "finding has 0, needs 80, short by 80",
                "clean has 0, needs 20, short by 20",
                "seeds has 0, needs 8, short by 8",
            ],
        ),
    ],
)
def test_a_lens_short_on_a_count_fails_with_exactly_its_named_gaps(
    corpus: Corpus,
    tmp_path: Path,
    finding: int,
    clean: int,
    seeds: int,
    gaps: list[str],
) -> None:
    _other_lenses_meet_every_minimum(corpus)
    _lens_cases(corpus, LENS, finding, clean, seeds)
    res = _lens_run(corpus, tmp_path)
    _assert_only_lens_is_short(res, LENS)
    assert _gap_lines(res, LENS) == [f"{LENS}: {gap}" for gap in gaps]


def _seeded_cases(
    corpus: Corpus, lens: str, per_seed: dict[str, int], clean: int
) -> None:
    for seed, count in per_seed.items():
        for i in range(count):
            corpus.case(f"{lens}-{seed}-{i}", lens, "fail", seed=seed)
    for i in range(clean):
        corpus.case(f"{lens}-c{i}", lens, "pass")


def _one_big_seed(big: int) -> dict[str, int]:
    """80 finding cases over 8 seeds: `big` from `big-seed`, the rest spread over 7 seeds."""
    rest = 80 - big
    others = {f"other{i}": rest // 7 + (1 if i < rest % 7 else 0) for i in range(7)}
    return {"big-seed": big, **others}


def test_a_seed_over_a_quarter_of_finding_cases_fails_and_is_named(
    corpus: Corpus, tmp_path: Path
) -> None:
    _other_lenses_meet_every_minimum(corpus)
    _seeded_cases(corpus, LENS, _one_big_seed(21), clean=20)
    res = _lens_run(corpus, tmp_path)
    _assert_only_lens_is_short(res, LENS)
    assert _gap_lines(res, LENS) == [
        f"{LENS}: seed big-seed supplies 21/80 finding (26.25%), over the 25.00% maximum"
    ]


def test_a_seed_at_exactly_a_quarter_of_finding_cases_has_no_share_gap(
    corpus: Corpus, tmp_path: Path
) -> None:
    _other_lenses_meet_every_minimum(corpus)
    _seeded_cases(corpus, LENS, _one_big_seed(20), clean=20)
    res = _lens_run(corpus, tmp_path)
    assert (res.returncode, res.stderr, _gap_lines(res, LENS)) == (0, "", [])


def test_a_lens_short_on_seeds_still_reports_every_seed_over_the_cap(
    corpus: Corpus, tmp_path: Path
) -> None:
    _other_lenses_meet_every_minimum(corpus)
    _seeded_cases(corpus, LENS, {"big-a": 30, "big-b": 30, "small": 20}, clean=20)
    res = _lens_run(corpus, tmp_path)
    _assert_only_lens_is_short(res, LENS)
    assert _gap_lines(res, LENS) == [
        f"{LENS}: seeds has 3, needs 8, short by 5",
        f"{LENS}: seed big-a supplies 30/80 finding (37.50%), over the 25.00% maximum",
        f"{LENS}: seed big-b supplies 30/80 finding (37.50%), over the 25.00% maximum",
    ]


def _selector_roster() -> list[str]:
    spec = importlib.util.spec_from_file_location("_select_lenses", SELECT_LENSES)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return [name for name, _tag in module.validation_roster()]


def _table_agents(stdout: str) -> list[str]:
    """The first column of the table: the lines under the header before any gap line."""
    rows = itertools.takewhile(lambda line: ": " not in line, stdout.splitlines()[1:])
    return [line.split()[0] for line in rows if line.strip()]


def test_the_table_lists_the_selectors_validation_roster_and_no_plan_reviewer(
    corpus: Corpus, tmp_path: Path
) -> None:
    res = _lens_run(corpus, tmp_path)
    listed = _table_agents(res.stdout)
    assert sorted(listed) == sorted(_selector_roster())
    assert "correctness-review" in listed
    assert not [name for name in listed if name.startswith("plan-review-")]
    assert "spec-reviewer" not in listed


def test_every_lens_meeting_every_minimum_exits_0(
    corpus: Corpus, tmp_path: Path
) -> None:
    _roster_meets_every_minimum(corpus, tuple(_selector_roster()))
    res = _lens_run(corpus, tmp_path)
    assert (res.returncode, res.stderr) == (0, "")


def test_an_empty_registry_roster_exits_2_instead_of_gating_a_shrunken_roster(
    corpus: Corpus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    real = efc.arms.lens_selector.select_lenses()
    missing_registry = tmp_path / "no-registry.json"
    unreadable_registry = SimpleNamespace(
        MANIFEST_GOVERNED=real.MANIFEST_GOVERNED,
        validation_roster=lambda agents_dir: real.validation_roster(
            agents_dir, missing_registry
        ),
    )
    monkeypatch.setattr(
        efc.arms.lens_selector, "select_lenses", lambda: unreadable_registry
    )
    code = efc.main([*corpus.args(), "--lens-validation"])
    captured = capsys.readouterr()
    assert code == 2
    assert "lens roster" in captured.err
    assert captured.out == ""


def _lens_row(corpus: Corpus, lens: str) -> efc.AgentCoverage:
    rows = efc.coverage(
        corpus.agents, corpus.expected, corpus.fixtures, efc.LENS_VALIDATION_PROFILE
    )
    return next(row for row in rows if row.agent == lens)


def test_a_case_the_lens_harness_cannot_convert_counts_toward_nothing(
    corpus: Corpus,
) -> None:
    corpus.case("ok", LENS, "fail")
    corpus.case("no-keyword", LENS, "fail", mustMention=())
    row = _lens_row(corpus, LENS)
    assert (row.fixtures, row.finding, row.clean) == (["ok"], ["ok"], [])


def test_a_case_is_clean_by_the_lens_harness_rule_not_by_expected_status(
    corpus: Corpus,
) -> None:
    corpus.raw_case(
        "expects-nothing", LENS, {"grader": "finding_ids", "expectedFindingIds": []}
    )
    corpus.raw_case(
        "expects-one",
        LENS,
        {"grader": "finding_ids", "expectedFindingIds": [{"id": "x"}]},
    )
    row = _lens_row(corpus, LENS)
    assert (row.clean, row.finding) == (["expects-nothing"], ["expects-one"])


def _benchmark_dir(root: Path) -> Path:
    """Defects4J and BugsJS sample data laid out like evals/code-review-benchmark/fixtures."""
    directory = root / "bench"
    directory.mkdir()
    (directory / "lang-active-bugs.csv").write_text(
        "bug.id,revision.id.buggy,revision.id.fixed,report.id,report.url\n"
        "1,aaa,bbb,LANG-1,u\n3,ccc,ddd,LANG-3,u\n4,eee,fff,LANG-4,u\n"
    )
    (directory / "bower-bugs.csv").write_text(
        "ID;Number of tests;Bug category\n1;247;incorrect\n2;412;incomplete\n"
    )
    (directory / "bower-projects.csv").write_text(
        "Name;Repository url;Number of bugs\nExpress;https://x;27\n"
    )
    (directory / "lang-1.src.patch").write_text("diff --git a/x b/x\n")
    return directory


def test_each_bug_row_is_a_finding_case_seeded_by_its_project(tmp_path: Path) -> None:
    cases = efc.benchmark_cases(_benchmark_dir(tmp_path))
    assert sorted((case.case_id, case.seed) for case in cases) == [
        ("bower-1", "bower"),
        ("bower-2", "bower"),
        ("lang-1", "lang"),
        ("lang-3", "lang"),
        ("lang-4", "lang"),
    ]


def test_a_missing_benchmark_directory_yields_no_cases(tmp_path: Path) -> None:
    assert efc.benchmark_cases(tmp_path / "absent") == []


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        pytest.param(b"\xff\xfe\x00bad", "codec", id="undecodable"),
        pytest.param(b"id,other\n1,2\n", "bug.id", id="missing-id-column"),
        pytest.param(b"", "bug.id", id="empty-file"),
        pytest.param(
            b"bug.id\n" + b"x" * (csv.field_size_limit() + 1) + b"\n",
            "field larger",
            id="field-too-large",
        ),
    ],
)
def test_an_unreadable_benchmark_csv_exits_2_naming_the_file_not_a_shortfall(
    corpus: Corpus, tmp_path: Path, content: bytes, reason: str
) -> None:
    directory = tmp_path / "bench"
    directory.mkdir()
    broken = directory / "lang-active-bugs.csv"
    broken.write_bytes(content)

    res = _run(
        *corpus.args(),
        "--lens-validation",
        "--benchmark-fixtures-dir",
        str(directory),
    )

    assert res.returncode == 2
    assert str(broken) in res.stderr
    assert reason in res.stderr
    assert "Traceback" not in res.stderr


def test_benchmark_cases_count_for_correctness_review_only(
    corpus: Corpus, tmp_path: Path
) -> None:
    res = _run(
        *corpus.args(),
        "--lens-validation",
        "--benchmark-fixtures-dir",
        str(_benchmark_dir(tmp_path)),
    )
    lines = res.stdout.splitlines()
    assert "correctness-review: finding has 5, needs 80, short by 75" in lines
    assert "correctness-review: seeds has 2, needs 8, short by 6" in lines
    assert "naming-review: finding has 0, needs 80, short by 80" in lines
