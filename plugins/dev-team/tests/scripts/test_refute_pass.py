"""Tests for skills/code-review/scripts/refute_pass.py.

`select_report()` and `apply_verdicts()` are exercised in-process against
hand-built aggregates and a real source tree under `tmp_path`, with the real
`finding_signature` and `dispatch_waves`. The CLI is exercised as a subprocess
for its exit codes and the environment-driven wave size.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_SCRIPTS_DIR = (
    _REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "scripts"
)
_TESTS_LIB = _REPO_ROOT / "plugins" / "dev-team" / "tests" / "lib"
sys.path.insert(0, str(_SCRIPTS_DIR))
sys.path.insert(0, str(_TESTS_LIB))

import finding_signature as fs
import refute_pass as rp
from hermetic import hermetic_git_env  # type: ignore[import-not-found]

_SCRIPT = _SCRIPTS_DIR / "refute_pass.py"
GIT_ENV = hermetic_git_env()

SOURCE_FILE = "src/cart.py"
GUARD = "if total is None: return 0"
GUARD_LINE = 12
SCENARIO = "total is None when the cart is empty, so the sum raises"
MAX_PARALLEL_ENV = "DEV_TEAM_MAX_PARALLEL_REVIEW_AGENTS"


def _issue(severity: str, message: str, line: int | None = GUARD_LINE, **extra):
    issue = {"severity": severity, "file": SOURCE_FILE, "message": message}
    if line is not None:
        issue["line"] = line
    return {**issue, **extra}


def _agent(name: str, *issues: dict, status: str = "fail") -> dict:
    return {
        "agentName": name,
        "status": status,
        "issues": list(issues),
        "summary": f"{len(issues)} issues",
    }


def _count(agents: list[dict], severity: str) -> int:
    return sum(
        1 for agent in agents for i in agent["issues"] if i["severity"] == severity
    )


def _aggregate(agents, *, overall, summary, top_findings=None, dispatch_failures=()):
    """A Step 5 aggregate; `totals` counts the agents' issues."""
    aggregate = {
        "overall": overall,
        "agents": agents,
        "totals": {
            "errors": _count(agents, "error"),
            "warnings": _count(agents, "warning"),
            "suggestions": _count(agents, "suggestion"),
        },
        "dispatchFailures": list(dispatch_failures),
        "summary": summary,
    }
    if top_findings is not None:
        aggregate["topFindings"] = top_findings
    return aggregate


def _top(severity, agents, message, line=GUARD_LINE) -> dict:
    return {
        "severity": severity,
        "agents": list(agents),
        "file": SOURCE_FILE,
        "line": line,
        "message": message,
    }


def _write_source(root) -> None:
    """A 60-line source file with GUARD at GUARD_LINE; every other line is
    unique and over the 8-character quote minimum."""
    lines = [f"statement_{n} = compute({n})" for n in range(1, 61)]
    lines[GUARD_LINE - 1] = GUARD
    target = root / SOURCE_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _verdict_raw(verdict: str, evidence: str | None = None, scenario=SCENARIO) -> str:
    if evidence is None:
        evidence = f"`{GUARD}` runs before the value is used"
    if verdict == "REFUTED":
        scenario = None
    return json.dumps(
        {"verdict": verdict, "evidence": evidence, "failureScenario": scenario}
    )


def _key_signature(agent_name: str, issue: dict) -> str:
    return fs.signature({**issue, "agent": agent_name})


def _selected_ids(report: dict) -> list[str]:
    return [entry["id"] for entry in report["selected"]]


def test_select_per_issue_ids():
    aggregate = _aggregate(
        [
            _agent(
                "A",
                _issue("error", "unguarded total", 12),
                _issue("warning", "slow loop", 20),
                _issue("suggestion", "rename total", 30),
            ),
            _agent("B", _issue("error", "swallowed exception", 40)),
        ],
        overall="fail",
        summary="FAIL (2 agents) 4 total issues.",
    )

    report = rp.select_report(aggregate, [], max_parallel=10)

    assert _selected_ids(report) == ["A.0", "A.1", "B.0"]
    assert report["carried"] == []
    assert report["selected"][1] == {
        "id": "A.1",
        "agentName": "A",
        "file": SOURCE_FILE,
        "line": 20,
        "severity": "warning",
        "message": "slow loop",
    }
    assert report["waves"] == [["A.0", "A.1", "B.0"]]


def test_select_empty():
    aggregate = _aggregate(
        [_agent("A", _issue("suggestion", "rename total", 30), status="warn")],
        overall="warn",
        summary="WARN (1 agents) 1 total issues.",
    )

    report = rp.select_report(aggregate, [], max_parallel=10)

    assert report == {"selected": [], "carried": [], "waves": []}


def test_select_waves():
    issues = [_issue("error", f"problem number {n}", n + 1) for n in range(12)]
    aggregate = _aggregate(
        [_agent("A", *issues)], overall="fail", summary="FAIL (1 agents) 12 issues."
    )

    report = rp.select_report(aggregate, [], max_parallel=5)

    assert [len(wave) for wave in report["waves"]] == [5, 5, 2]
    assert [id_ for wave in report["waves"] for id_ in wave] == [
        f"A.{n}" for n in range(12)
    ]


def _run(*args, cwd=None, env=None):
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *map(str, args)],
        capture_output=True,
        text=True,
        cwd=cwd,
        env=env,
        check=False,
    )


def test_select_waves_follow_the_environment_limit_on_the_cli(tmp_path):
    issues = [_issue("error", f"problem number {n}", n + 1) for n in range(12)]
    aggregate = _aggregate(
        [_agent("A", *issues)], overall="fail", summary="FAIL (1 agents) 12 issues."
    )
    path = tmp_path / "aggregate.json"
    path.write_text(json.dumps(aggregate))

    result = _run(
        "select",
        "--aggregate",
        path,
        cwd=tmp_path,
        env={**os.environ, MAX_PARALLEL_ENV: "5"},
    )

    assert result.returncode == 0
    assert [len(wave) for wave in json.loads(result.stdout)["waves"]] == [5, 5, 2]


def _apply(aggregate, outputs, tmp_path, prior=()):
    _write_source(tmp_path)
    return rp.apply_verdicts(aggregate, outputs, list(prior), tmp_path)


def _issue_with(result: dict, agent: str, index: int) -> dict:
    return next(a for a in result["agents"] if a["agentName"] == agent)["issues"][index]


def _scored_aggregate() -> dict:
    """One agent with an error, a warning, and a suggestion on distinct lines."""
    agents = [
        _agent(
            "A",
            _issue("error", "unguarded total", GUARD_LINE),
            _issue("warning", "slow loop", 20),
            _issue("suggestion", "rename total", 30),
        )
    ]
    return _aggregate(
        agents,
        overall="fail",
        summary="FAIL (1 agents failed). 3 total issues.",
        top_findings=[
            _top("error", ["A"], "unguarded total", GUARD_LINE),
            _top("warning", ["A"], "slow loop", 20),
            _top("suggestion", ["A"], "rename total", 30),
        ],
    )


_ERROR_REFUTED_WARNING_PLAUSIBLE = {
    "A.0": _verdict_raw("REFUTED"),
    "A.1": _verdict_raw("PLAUSIBLE"),
}


def test_apply_refuted_rescoring(tmp_path):
    aggregate = _scored_aggregate()

    result = _apply(aggregate, _ERROR_REFUTED_WARNING_PLAUSIBLE, tmp_path)

    assert result["totals"] == {"errors": 0, "warnings": 1, "suggestions": 1}
    assert result["overall"] == "warn"
    assert [len(a["issues"]) for a in result["agents"]] == [3]
    assert result["agents"][0]["status"] == "fail"
    assert _issue_with(result, "A", 0)["verdict"] == "REFUTED"
    assert _issue_with(result, "A", 1)["verdict"] == "PLAUSIBLE"
    assert "verdict" not in _issue_with(result, "A", 2)


def test_apply_refuted_entry_holds_the_issue_and_the_verifiers_evidence(tmp_path):
    aggregate = _scored_aggregate()
    evidence = f"`{GUARD}` runs before the value is used"

    result = _apply(aggregate, _ERROR_REFUTED_WARNING_PLAUSIBLE, tmp_path)

    assert result["refuted"] == [
        {
            "agentName": "A",
            "file": SOURCE_FILE,
            "line": GUARD_LINE,
            "severity": "error",
            "message": "unguarded total",
            "evidence": evidence,
            "key": {
                "signature": _key_signature("A", aggregate["agents"][0]["issues"][0]),
                "line": GUARD_LINE,
            },
        }
    ]


def test_apply_topfindings_removed(tmp_path):
    result = _apply(_scored_aggregate(), _ERROR_REFUTED_WARNING_PLAUSIBLE, tmp_path)

    assert [(e["severity"], e.get("verdict")) for e in result["topFindings"]] == [
        ("warning", "PLAUSIBLE"),
        ("suggestion", None),
    ]


def test_apply_summary_status_word(tmp_path):
    result = _apply(_scored_aggregate(), _ERROR_REFUTED_WARNING_PLAUSIBLE, tmp_path)

    assert result["summary"] == (
        "WARN (1 agents failed). 3 total issues."
        " Deep: 2 verified, 1 refuted, 0 unverified."
    )


def test_apply_deep_counts(tmp_path):
    result = _apply(_scored_aggregate(), _ERROR_REFUTED_WARNING_PLAUSIBLE, tmp_path)

    assert result["deep"] == {
        "verified": 2,
        "refuted": 1,
        "unverified": 0,
        "carried": 0,
    }


def test_apply_confirmed_issue_stays_scored(tmp_path):
    agents = [_agent("A", _issue("error", "unguarded total"))]
    aggregate = _aggregate(
        agents, overall="fail", summary="FAIL (1 agents failed). 1 total issues."
    )

    result = _apply(aggregate, {"A.0": _verdict_raw("CONFIRMED")}, tmp_path)

    assert _issue_with(result, "A", 0)["verdict"] == "CONFIRMED"
    assert result["totals"]["errors"] == 1
    assert result["overall"] == "fail"
    assert result["refuted"] == []


def test_apply_does_not_mutate_the_input(tmp_path):
    aggregate = _scored_aggregate()
    before = copy.deepcopy(aggregate)

    _apply(aggregate, _ERROR_REFUTED_WARNING_PLAUSIBLE, tmp_path)

    assert aggregate == before


def _same_line_aggregate(second_severity: str) -> dict:
    """Agent A's error and agent B's issue at one file:line, merged into one
    topFindings entry the way Step 5 merges them."""
    agents = [
        _agent("A", _issue("error", "A says unguarded")),
        _agent("B", _issue(second_severity, "B says unguarded")),
    ]
    return _aggregate(
        agents,
        overall="fail",
        summary="FAIL (2 agents failed). 2 total issues.",
        top_findings=[_top("error", ["A", "B"], "A says unguarded")],
    )


def test_apply_same_line_other_agent(tmp_path):
    outputs = {"A.0": _verdict_raw("REFUTED"), "B.0": _verdict_raw("PLAUSIBLE")}

    result = _apply(_same_line_aggregate("error"), outputs, tmp_path)

    assert result["totals"]["errors"] == 1
    assert result["topFindings"] == [
        {
            **_top("error", ["B"], "B says unguarded"),
            "verdict": "PLAUSIBLE",
        }
    ]


def test_apply_severity_downgrade(tmp_path):
    outputs = {"A.0": _verdict_raw("REFUTED"), "B.0": _verdict_raw("PLAUSIBLE")}

    result = _apply(_same_line_aggregate("warning"), outputs, tmp_path)

    assert result["topFindings"] == [
        {
            **_top("warning", ["B"], "B says unguarded"),
            "verdict": "PLAUSIBLE",
        }
    ]
    assert result["totals"]["errors"] == 0
    assert result["overall"] == "warn"


def test_apply_same_line_suggestion(tmp_path):
    outputs = {"A.0": _verdict_raw("REFUTED")}

    result = _apply(_same_line_aggregate("suggestion"), outputs, tmp_path)

    assert result["topFindings"] == [_top("suggestion", ["B"], "B says unguarded")]
    assert result["totals"] == {"errors": 0, "warnings": 0, "suggestions": 1}


def _sole_error_aggregate(issue: dict | None = None) -> dict:
    issue = issue or _issue("error", "unguarded total")
    return _aggregate(
        [_agent("A", issue)],
        overall="fail",
        summary="FAIL (1 agents failed). 1 total issues.",
        top_findings=[_top("error", ["A"], "unguarded total")],
    )


_NO_LINE_ISSUE = _issue("error", "unguarded total", None)
_NO_FILE_ISSUE = {"severity": "error", "line": GUARD_LINE, "message": "unguarded total"}
_REFUTED_QUOTING_NOTHING = _verdict_raw("REFUTED", "the code is fine as written")


@pytest.mark.parametrize(
    ("issue", "outputs"),
    [
        pytest.param(None, {}, id="no-output-after-two-failures"),
        pytest.param(None, {"A.0": "not a verdict"}, id="invalid-output"),
        pytest.param(
            None, {"A.0": _REFUTED_QUOTING_NOTHING}, id="refutation-quotes-no-line"
        ),
        pytest.param(
            _NO_LINE_ISSUE, {"A.0": _verdict_raw("REFUTED")}, id="issue-has-no-line"
        ),
        pytest.param(
            _NO_FILE_ISSUE, {"A.0": _verdict_raw("REFUTED")}, id="issue-has-no-file"
        ),
    ],
)
def test_unverified_issue_stays_scored_and_keeps_the_run_failing(
    tmp_path, issue, outputs
):
    result = _apply(_sole_error_aggregate(issue), outputs, tmp_path)

    assert _issue_with(result, "A", 0)["verdict"] == "UNVERIFIED"
    assert result["totals"]["errors"] == 1
    assert result["overall"] == "fail"
    assert result["refuted"] == []
    assert result["deep"] == {
        "verified": 0,
        "refuted": 0,
        "unverified": 1,
        "carried": 0,
    }


def test_unverified_issue_tags_its_topfindings_entry(tmp_path):
    result = _apply(_sole_error_aggregate(), {}, tmp_path)

    assert result["topFindings"][0]["verdict"] == "UNVERIFIED"


@pytest.mark.parametrize(
    ("dispatch_failures", "expected_overall"),
    [([], "pass"), ([{"agentName": "arch-review", "attempts": 2}], "fail")],
    ids=["no-dispatch-failures", "one-dispatch-failure"],
)
def test_dispatch_failure_decides_overall_when_every_issue_is_refuted(
    tmp_path, dispatch_failures, expected_overall
):
    agents = [
        _agent(
            "A",
            _issue("error", "unguarded total"),
            _issue("warning", "slow loop", GUARD_LINE + 1),
        )
    ]
    aggregate = _aggregate(
        agents,
        overall="fail",
        summary="FAIL (1 agents failed). 2 total issues.",
        dispatch_failures=dispatch_failures,
    )
    outputs = {"A.0": _verdict_raw("REFUTED"), "A.1": _verdict_raw("REFUTED")}

    result = _apply(aggregate, outputs, tmp_path)

    assert result["totals"] == {"errors": 0, "warnings": 0, "suggestions": 0}
    assert result["overall"] == expected_overall


def _prior_entry(agent: str, issue: dict, evidence: str) -> dict:
    return {
        "agentName": agent,
        "file": issue["file"],
        "line": issue["line"],
        "severity": issue["severity"],
        "message": issue["message"],
        "evidence": evidence,
        "key": {"signature": _key_signature(agent, issue), "line": issue["line"]},
    }


ROUND_1_EVIDENCE = f"round 1 read `{GUARD}` and found the guard"
_ROUND_1_ISSUE = _issue("error", "unguarded total", 40)


def _round_2(*issues: dict) -> dict:
    return _aggregate(
        [_agent("A", *issues)],
        overall="fail",
        summary="FAIL (1 agents failed). issues.",
    )


@pytest.mark.parametrize("line", [42, 43])
def test_carry_within_tolerance_is_refuted_with_round_1_evidence(tmp_path, line):
    prior = [_prior_entry("A", _ROUND_1_ISSUE, ROUND_1_EVIDENCE)]
    aggregate = _round_2(_issue("error", "unguarded total", line))

    report = rp.select_report(aggregate, prior, max_parallel=10)
    result = _apply(aggregate, {}, tmp_path, prior)

    assert report["selected"] == []
    assert report["carried"] == ["A.0"]
    assert [(e["line"], e["evidence"]) for e in result["refuted"]] == [
        (line, ROUND_1_EVIDENCE)
    ]
    assert result["refuted"][0]["key"]["signature"] == prior[0]["key"]["signature"]
    assert _issue_with(result, "A", 0)["verdict"] == "REFUTED"
    assert result["deep"] == {
        "verified": 0,
        "refuted": 1,
        "unverified": 0,
        "carried": 1,
    }
    assert result["totals"]["errors"] == 0


@pytest.mark.parametrize("line", [44, 400])
def test_carry_beyond_tolerance_is_selected_again(line):
    prior = [_prior_entry("A", _ROUND_1_ISSUE, ROUND_1_EVIDENCE)]
    aggregate = _round_2(_issue("error", "unguarded total", line))

    report = rp.select_report(aggregate, prior, max_parallel=10)

    assert _selected_ids(report) == ["A.0"]
    assert report["carried"] == []


def test_carry_a_different_issue_at_the_same_line_is_selected():
    prior = [_prior_entry("A", _ROUND_1_ISSUE, ROUND_1_EVIDENCE)]
    aggregate = _round_2(_issue("error", "swallowed exception", 40))

    report = rp.select_report(aggregate, prior, max_parallel=10)

    assert _selected_ids(report) == ["A.0"]
    assert report["carried"] == []


def test_carry_lists_carried_entries_before_this_rounds_new_ones(tmp_path):
    prior = [_prior_entry("A", _ROUND_1_ISSUE, ROUND_1_EVIDENCE)]
    aggregate = _round_2(
        _issue("error", "swallowed exception", GUARD_LINE),
        _issue("error", "unguarded total", 41),
    )

    result = _apply(aggregate, {"A.0": _verdict_raw("REFUTED")}, tmp_path, prior)

    assert [e["message"] for e in result["refuted"]] == [
        "unguarded total",
        "swallowed exception",
    ]
    assert result["deep"] == {
        "verified": 1,
        "refuted": 2,
        "unverified": 0,
        "carried": 1,
    }


def test_carry_keeps_unmatched_prior_entries_listed_without_counting_them(tmp_path):
    stale = _prior_entry(
        "Z", _issue("error", "no longer reported", 7), "round 1 stale evidence"
    )
    prior = [_prior_entry("A", _ROUND_1_ISSUE, ROUND_1_EVIDENCE), stale]
    aggregate = _round_2(
        _issue("error", "swallowed exception", GUARD_LINE),
        _issue("error", "unguarded total", 41),
    )

    result = _apply(aggregate, {"A.0": _verdict_raw("REFUTED")}, tmp_path, prior)

    assert [e["message"] for e in result["refuted"]] == [
        "unguarded total",
        "swallowed exception",
        "no longer reported",
    ]
    assert result["refuted"][-1] == stale
    assert result["deep"] == {
        "verified": 1,
        "refuted": 2,
        "unverified": 0,
        "carried": 1,
    }
    assert result["totals"]["errors"] == 0


def test_no_verdicts_apply_changes_only_what_the_deep_pass_adds(tmp_path):
    agents = [
        _agent("A", _issue("suggestion", "rename total", 30), status="warn"),
        _agent("B", _issue("suggestion", "extract helper", 50), status="warn"),
    ]
    aggregate = _aggregate(
        agents,
        overall="warn",
        summary="WARN (2 agents warned). 2 total issues.",
        top_findings=[
            _top("suggestion", ["A"], "rename total", 30),
            _top("suggestion", ["B"], "extract helper", 50),
        ],
    )

    result = _apply(aggregate, {}, tmp_path)

    assert result == {
        **aggregate,
        "refuted": [],
        "deep": {"verified": 0, "refuted": 0, "unverified": 0, "carried": 0},
        "summary": (
            "WARN (2 agents warned). 2 total issues."
            " Deep: 0 verified, 0 refuted, 0 unverified."
        ),
    }


def _git_repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, env=GIT_ENV, check=True)
    _write_source(tmp_path)


def test_apply_cli_reads_the_source_from_the_repo_root(tmp_path):
    _git_repo(tmp_path)
    aggregate = _scored_aggregate()
    aggregate_path = tmp_path / "aggregate.json"
    aggregate_path.write_text(json.dumps(aggregate))
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    for id_, raw in _ERROR_REFUTED_WARNING_PLAUSIBLE.items():
        (outputs / f"{id_}.txt").write_text(raw)

    result = _run(
        "apply",
        "--aggregate",
        aggregate_path,
        "--outputs",
        outputs,
        cwd=tmp_path / "src",
        env=GIT_ENV,
    )

    assert result.returncode == 0
    assert json.loads(result.stdout) == rp.apply_verdicts(
        aggregate, _ERROR_REFUTED_WARNING_PLAUSIBLE, [], tmp_path
    )


def _bad_input_files(tmp_path, aggregate=None) -> dict:
    aggregate_path = tmp_path / "aggregate.json"
    aggregate_path.write_text(json.dumps(aggregate or _scored_aggregate()))
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    return {"aggregate": aggregate_path, "outputs": outputs}


def _args(subcommand: str, files: dict, prior=None) -> list:
    args = [subcommand, "--aggregate", files["aggregate"]]
    if subcommand == "apply":
        args += ["--outputs", files["outputs"]]
    if prior is not None:
        args += ["--prior-refuted", prior]
    return args


def _assert_rejected(result) -> None:
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr.strip()


@pytest.mark.parametrize("subcommand", ["select", "apply"])
@pytest.mark.parametrize("content", [None, "not json {"], ids=["missing", "not-json"])
def test_bad_input_aggregate_missing_or_not_json(tmp_path, subcommand, content):
    files = _bad_input_files(tmp_path)
    if content is None:
        files["aggregate"].unlink()
    else:
        files["aggregate"].write_text(content)

    _assert_rejected(_run(*_args(subcommand, files), cwd=tmp_path))


@pytest.mark.parametrize("subcommand", ["select", "apply"])
@pytest.mark.parametrize(
    "content",
    [
        None,
        "not json {",
        json.dumps([{"evidence": "e"}]),
        json.dumps([{"key": {"line": 40}}]),
        json.dumps([{"key": {"signature": "abc"}}]),
    ],
    ids=["missing", "not-json", "entry-without-key", "no-signature", "no-line"],
)
def test_bad_input_prior_refuted_missing_or_unusable(tmp_path, subcommand, content):
    files = _bad_input_files(tmp_path)
    prior = tmp_path / "prior.json"
    if content is not None:
        prior.write_text(content)

    _assert_rejected(_run(*_args(subcommand, files, prior), cwd=tmp_path))


def test_bad_input_output_for_an_unselected_id(tmp_path):
    files = _bad_input_files(tmp_path)
    (files["outputs"] / "A.2.txt").write_text(_verdict_raw("CONFIRMED"))

    _assert_rejected(_run(*_args("apply", files), cwd=tmp_path))


def test_bad_input_output_for_a_carried_id(tmp_path):
    aggregate = _round_2(_issue("error", "unguarded total", 42))
    files = _bad_input_files(tmp_path, aggregate)
    prior = tmp_path / "prior.json"
    prior.write_text(json.dumps([_prior_entry("A", _ROUND_1_ISSUE, ROUND_1_EVIDENCE)]))
    (files["outputs"] / "A.0.txt").write_text(_verdict_raw("CONFIRMED"))

    _assert_rejected(_run(*_args("apply", files, prior), cwd=tmp_path))
