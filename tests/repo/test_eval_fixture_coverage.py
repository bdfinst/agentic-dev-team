"""Every review agent has enough eval fixtures, hard fixtures and clean fixtures.

`scripts/eval_fixture_coverage.py` counts them per `plugins/dev-team/agents/*-review.md`
agent; the minimums and the hard/clean definitions live there and in
evals/README.md "Hard and clean fixtures".
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

COVERAGE = REPO_ROOT / "scripts" / "eval_fixture_coverage.py"

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_fixture_coverage import TARGET_AGENTS


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(COVERAGE), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_every_review_agent_meets_the_fixture_minimums() -> None:
    res = _run()
    assert res.returncode == 0, res.stdout + res.stderr


def _entry(agent: str, status: str, hard: bool) -> dict:
    expectation: dict = {"expectedStatus": status}
    if hard:
        expectation["hard"] = {"reason": "distractor", "note": "looks wrong, is not"}
    return {"fixture": "x", "applicableAgents": [agent], "agents": {agent: expectation}}


@pytest.fixture
def corpus(tmp_path: Path) -> Path:
    for name in ("agents", "expected", "fixtures"):
        (tmp_path / name).mkdir()
    (tmp_path / "agents" / "demo-review.md").write_text("---\nname: demo-review\n---\n")
    (tmp_path / "agents" / "helper.md").write_text("---\nname: helper\n---\n")
    return tmp_path


def _add(corpus: Path, stem: str, status: str, hard: bool = False) -> None:
    (corpus / "fixtures" / f"{stem}.ts").write_text("export {};\n")
    entry = _entry("demo-review", status, hard)
    (corpus / "expected" / f"{stem}.json").write_text(json.dumps(entry))


def _run_on(corpus: Path) -> subprocess.CompletedProcess:
    return _run(
        "--agents-dir",
        str(corpus / "agents"),
        "--expected-dir",
        str(corpus / "expected"),
        "--fixtures-dir",
        str(corpus / "fixtures"),
    )


def _meeting_minimums(corpus: Path) -> None:
    _add(corpus, "a", "fail", hard=True)
    _add(corpus, "b", "fail", hard=True)
    _add(corpus, "c", "pass")
    _add(corpus, "d", "fail")
    _add(corpus, "e", "warn")


def test_an_agent_at_the_minimums_passes(corpus: Path) -> None:
    _meeting_minimums(corpus)
    res = _run_on(corpus)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "demo-review" in res.stdout
    assert "helper" not in res.stdout  # only *-review agents are counted


def test_an_expected_skip_counts_as_clean(corpus: Path) -> None:
    _meeting_minimums(corpus)
    _add(corpus, "c", "skip")
    assert _run_on(corpus).returncode == 0


def _row(stdout: str, agent: str) -> str:
    (line,) = [ln for ln in stdout.splitlines() if ln.split()[:1] == [agent]]
    return " ".join(line.split())


@pytest.mark.parametrize(
    ("stem", "status", "hard", "row"),
    [
        ("e", None, False, "demo-review 4 3 2 1 3 4/5 fixtures"),
        ("b", "fail", False, "demo-review 5 4 1 1 4 1/2 hard"),
        ("c", "fail", False, "demo-review 5 5 2 0 5 0/1 clean"),
        ("c", "warn", False, "demo-review 5 5 2 0 5 0/1 clean"),
    ],
)
def test_an_agent_below_a_minimum_fails_and_names_the_gap(
    corpus: Path, stem: str, status: str | None, hard: bool, row: str
) -> None:
    _meeting_minimums(corpus)
    if status is None:
        (corpus / "expected" / f"{stem}.json").unlink()
    else:
        _add(corpus, stem, status, hard)
    res = _run_on(corpus)
    assert res.returncode == 1, res.stdout + res.stderr
    assert _row(res.stdout, "demo-review") == row
    assert "1 review agent(s) below the minimum: demo-review" in res.stderr


def test_an_expectation_without_a_status_is_not_clean(corpus: Path) -> None:
    _meeting_minimums(corpus)
    entry = {"fixture": "c", "agents": {"demo-review": {}}}
    (corpus / "expected" / "c.json").write_text(json.dumps(entry))
    res = _run_on(corpus)
    assert res.returncode == 1
    assert _row(res.stdout, "demo-review") == "demo-review 5 5 2 0 5 0/1 clean"


def test_a_hard_null_marker_is_not_hard(corpus: Path) -> None:
    _meeting_minimums(corpus)
    entry = _entry("demo-review", "fail", hard=False)
    entry["agents"]["demo-review"]["hard"] = None
    (corpus / "expected" / "b.json").write_text(json.dumps(entry))
    res = _run_on(corpus)
    assert _row(res.stdout, "demo-review") == "demo-review 5 4 1 1 4 1/2 hard"


def test_an_expected_entry_without_a_fixture_does_not_count(corpus: Path) -> None:
    _meeting_minimums(corpus)
    (corpus / "fixtures" / "a.ts").unlink()  # a hard fixture
    res = _run_on(corpus)
    assert res.returncode == 1
    assert _row(res.stdout, "demo-review") == (
        "demo-review 4 3 1 1 3 4/5 fixtures, 1/2 hard"
    )


def test_a_directory_fixture_counts_by_its_name(corpus: Path) -> None:
    _meeting_minimums(corpus)
    (corpus / "fixtures" / "e.ts").unlink()
    (corpus / "fixtures" / "e").mkdir()
    (corpus / "fixtures" / "e" / "index.ts").write_text("export {};\n")
    res = _run_on(corpus)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _row(res.stdout, "demo-review") == "demo-review 5 4 2 1 4 -"


def test_a_review_agent_with_no_entries_is_named(corpus: Path) -> None:
    _meeting_minimums(corpus)
    (corpus / "agents" / "idle-review.md").write_text("---\nname: idle-review\n---\n")
    res = _run_on(corpus)
    assert res.returncode == 1
    assert _row(res.stdout, "idle-review") == (
        "idle-review 0 0 0 0 0 0/5 fixtures, 0/2 hard, 0/1 clean"
    )
    assert "1 review agent(s) below the minimum: idle-review" in res.stderr


@pytest.mark.parametrize("missing", ["agents", "expected", "fixtures"])
def test_a_missing_directory_exits_2_naming_it(corpus: Path, missing: str) -> None:
    (corpus / missing).rename(corpus / f"{missing}-gone")
    res = _run_on(corpus)
    assert res.returncode == 2
    assert f"directory not found: {corpus / missing}" in res.stderr


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("{not json", "not valid JSON"),
        ("[1, 2]", "not a JSON object"),
        ('{"agents": []}', "`agents` is not a JSON object"),
    ],
)
def test_a_malformed_expected_file_exits_2_naming_it(
    corpus: Path, content: str, reason: str
) -> None:
    _meeting_minimums(corpus)
    (corpus / "expected" / "c.json").write_text(content)
    res = _run_on(corpus)
    assert res.returncode == 2
    assert "Traceback" not in res.stderr
    assert f"malformed expected file c.json: {reason}" in res.stderr


def test_a_malformed_expected_file_without_a_fixture_exits_2(corpus: Path) -> None:
    _meeting_minimums(corpus)
    (corpus / "expected" / "orphan.json").write_text('{"agents": null}')
    res = _run_on(corpus)
    assert res.returncode == 2
    assert "malformed expected file orphan.json: `agents` is not a JSON object" in (
        res.stderr
    )


def test_a_non_utf8_expected_file_exits_2(corpus: Path) -> None:
    _meeting_minimums(corpus)
    (corpus / "expected" / "latin.json").write_bytes(b'{"description": "caf\xe9"}')
    res = _run_on(corpus)
    assert res.returncode == 2
    assert "malformed expected file latin.json: not valid JSON" in res.stderr


def test_an_agent_without_a_review_agent_file_is_ignored(corpus: Path) -> None:
    _meeting_minimums(corpus)
    entry = _entry("demo-review", "fail", hard=True)
    entry["agents"]["helper"] = {"expectedStatus": "pass"}
    entry["agents"]["ghost-review"] = {"expectedStatus": "pass"}
    (corpus / "expected" / "a.json").write_text(json.dumps(entry))
    res = _run_on(corpus)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "Traceback" not in res.stderr
    assert _row(res.stdout, "demo-review") == "demo-review 5 4 2 1 4 -"


@pytest.mark.parametrize("expectation", [None, "pass", ["pass"]])
def test_a_non_object_expectation_is_not_counted(
    corpus: Path, expectation: object
) -> None:
    _meeting_minimums(corpus)
    entry = {"fixture": "e", "agents": {"demo-review": expectation}}
    (corpus / "expected" / "e.json").write_text(json.dumps(entry))
    res = _run_on(corpus)
    assert "Traceback" not in res.stderr
    assert _row(res.stdout, "demo-review") == "demo-review 4 3 2 1 3 4/5 fixtures"


def test_an_entry_without_an_agents_block_is_not_counted(corpus: Path) -> None:
    _meeting_minimums(corpus)
    (corpus / "expected" / "e.json").write_text(json.dumps({"fixture": "e"}))
    res = _run_on(corpus)
    assert "Traceback" not in res.stderr
    assert _row(res.stdout, "demo-review") == "demo-review 4 3 2 1 3 4/5 fixtures"


TARGET = "spec-reviewer"


def _add_target(
    corpus: Path, stem: str, status: str, seed: str | None = None, hard: bool = False
) -> None:
    (corpus / "fixtures" / f"{stem}.ts").write_text("export {};\n")
    entry = _entry(TARGET, status, hard)
    if seed:
        entry["agents"][TARGET]["_calibration"] = {"source": "generated", "seed": seed}
    (corpus / "expected" / f"{stem}.json").write_text(json.dumps(entry))


def _target_corpus(
    corpus: Path, finding: int = 10, clean: int = 2, hard: int = 2, seeds: int = 3
) -> None:
    (corpus / "agents" / f"{TARGET}.md").write_text(f"---\nname: {TARGET}\n---\n")
    for i in range(finding):
        _add_target(corpus, f"f{i}", "fail", f"seed{i % seeds}", hard=i < hard)
    for i in range(clean):
        _add_target(corpus, f"c{i}", "pass")


def _target_row(res: subprocess.CompletedProcess) -> str:
    return _row(res.stdout, TARGET)


def test_a_target_agent_at_the_thresholds_passes_and_is_listed(corpus: Path) -> None:
    _meeting_minimums(corpus)
    _target_corpus(corpus)
    res = _run_on(corpus)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _target_row(res) == f"{TARGET} 12 10 2 2 3 -"


@pytest.mark.parametrize(
    ("kwargs", "shortfall"),
    [
        ({"finding": 9, "clean": 2}, "11/12 fixtures"),
        ({"finding": 10, "clean": 1}, "11/12 fixtures, 1/2 clean"),
        ({"finding": 10, "clean": 2, "hard": 1}, "1/2 hard"),
        ({"finding": 7, "clean": 5}, "7/8 finding"),
    ],
)
def test_each_target_shortfall_is_named(
    corpus: Path, kwargs: dict, shortfall: str
) -> None:
    _meeting_minimums(corpus)
    _target_corpus(corpus, **kwargs)
    res = _run_on(corpus)
    assert res.returncode == 1, res.stdout + res.stderr
    assert _target_row(res).endswith(shortfall)
    assert f"below the minimum: {TARGET}" in res.stderr


def test_a_clean_fixture_with_a_clean_flag_is_clean(corpus: Path) -> None:
    _meeting_minimums(corpus)
    _target_corpus(corpus, clean=1)
    entry = _entry(TARGET, "needs-revision", hard=False)
    entry["agents"][TARGET]["clean"] = True
    (corpus / "fixtures" / "flag.ts").write_text("export {};\n")
    (corpus / "expected" / "flag.json").write_text(json.dumps(entry))
    assert _run_on(corpus).returncode == 0


def test_too_few_distinct_seeds_fail(corpus: Path) -> None:
    _meeting_minimums(corpus)
    _target_corpus(corpus, seeds=2)
    res = _run_on(corpus)
    assert res.returncode == 1
    assert _target_row(res).endswith("2/3 seeds")


def test_one_seed_above_half_of_the_finding_fixtures_fails(corpus: Path) -> None:
    _meeting_minimums(corpus)
    _target_corpus(corpus, finding=8, clean=4)
    for i in range(5):  # with f6 from the helper, seed0 supplies 6 of 8
        _add_target(corpus, f"f{i}", "fail", "seed0", hard=i < 2)
    res = _run_on(corpus)
    assert res.returncode == 1
    assert _target_row(res).endswith("seed seed0 supplies 6/8 finding")


def test_a_fixture_without_a_seed_is_its_own_seed(corpus: Path) -> None:
    _meeting_minimums(corpus)
    _target_corpus(corpus, seeds=3)
    for i in range(10):
        _add_target(corpus, f"f{i}", "fail", None, hard=i < 2)
    res = _run_on(corpus)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _target_row(res) == f"{TARGET} 12 10 2 2 10 -"


def test_removing_every_fixture_of_a_target_turns_the_real_gate_red(
    tmp_path: Path,
) -> None:
    """The gate must be able to fail: copy the real corpus, drop one agent's fixtures."""
    for name in ("expected", "fixtures"):
        shutil.copytree(REPO_ROOT / "evals" / name, tmp_path / name)
    shutil.copytree(REPO_ROOT / "plugins" / "dev-team" / "agents", tmp_path / "agents")
    assert _run_on(tmp_path).returncode == 0
    victims = {
        p.stem
        for p in (tmp_path / "expected").glob("*.json")
        if TARGET in json.loads(p.read_text()).get("agents", {})
    }
    for path in list((tmp_path / "fixtures").iterdir()):
        if (path.name if path.is_dir() else path.stem) in victims:
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    res = _run_on(tmp_path)
    assert res.returncode == 1
    assert "below the minimum" in res.stderr
    assert TARGET in res.stderr


def test_a_non_target_agent_keeps_the_five_two_one_minimum(corpus: Path) -> None:
    _meeting_minimums(corpus)
    (corpus / "expected" / "e.json").unlink()
    res = _run_on(corpus)
    assert res.returncode == 1
    assert "1 review agent(s) below the minimum: demo-review" in res.stderr


def test_every_target_agent_has_a_gap_free_row_on_the_real_corpus() -> None:
    stdout = _run().stdout
    for agent in TARGET_AGENTS:
        assert _row(stdout, agent).endswith(" -"), agent


def test_a_seed_supplying_exactly_half_of_the_finding_fixtures_passes(
    corpus: Path,
) -> None:
    _meeting_minimums(corpus)
    _target_corpus(corpus, finding=8, clean=4)
    for i in range(8):
        _add_target(
            corpus, f"f{i}", "fail", "big" if i < 4 else f"s{i % 3}", hard=i < 2
        )
    res = _run_on(corpus)
    assert res.returncode == 0, res.stdout + res.stderr


@pytest.mark.parametrize("calibration", [{"seed": ""}, {"seed": 5}, "not-a-dict"])
def test_an_unusable_seed_value_makes_the_fixture_its_own_seed(
    corpus: Path, calibration: object
) -> None:
    _meeting_minimums(corpus)
    _target_corpus(corpus)
    entry = _entry(TARGET, "fail", hard=False)
    entry["agents"][TARGET]["_calibration"] = calibration
    (corpus / "fixtures" / "odd.ts").write_text("export {};\n")
    (corpus / "expected" / "odd.json").write_text(json.dumps(entry))
    assert _target_row(_run_on(corpus)).split()[5] == "4"


@pytest.mark.parametrize("agent", TARGET_AGENTS)
def test_every_target_agent_has_an_agent_file(agent: str) -> None:
    """A renamed agent file would otherwise drop out of the gate unnoticed."""
    assert (REPO_ROOT / "plugins" / "dev-team" / "agents" / f"{agent}.md").is_file()
