"""Tests for skills/code-review/scripts/refute_pass.py.

`select_report()` and `apply_verdicts()` are exercised in-process against
hand-built aggregates and a real source tree under `tmp_path`, with the real
`finding_signature` and `dispatch_waves`. The CLI is exercised as a subprocess
for its exit codes, the environment-driven wave size, and the repo-root lookup.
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
#: Where the guard sits in the source a carried refutation is checked against.
CARRY_GUARD_LINE = 40
SCENARIO = "total is None when the cart is empty, so the sum raises"
MAX_PARALLEL_ENV = "DEV_TEAM_MAX_PARALLEL_REVIEW_AGENTS"
ROUND_1_EVIDENCE = f"round 1 read `{GUARD}` and found the guard"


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


def _deep(verified=0, refuted=0, unverified=0, carried=0) -> dict:
    return {
        "verified": verified,
        "refuted": refuted,
        "unverified": unverified,
        "carried": carried,
    }


def _write_source(root, guard_line: int = GUARD_LINE) -> None:
    """A 60-line source file with GUARD at `guard_line`; every other line is
    unique and over the 8-character quote minimum."""
    lines = [f"statement_{n} = compute({n})" for n in range(1, 61)]
    lines[guard_line - 1] = GUARD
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


def _select(
    aggregate, tmp_path, prior_entries=(), guard_line=GUARD_LINE, max_parallel=10
):
    _write_source(tmp_path, guard_line)
    return rp.select_report(aggregate, list(prior_entries), max_parallel, tmp_path)


def _apply(
    aggregate, raw_outputs_by_id, tmp_path, prior_entries=(), guard_line=GUARD_LINE
):
    _write_source(tmp_path, guard_line)
    return rp.apply_verdicts(
        aggregate, raw_outputs_by_id, list(prior_entries), tmp_path
    )


def _issue_with(result: dict, agent: str, index: int) -> dict:
    return next(a for a in result["agents"] if a["agentName"] == agent)["issues"][index]


def test_select_per_issue_ids(tmp_path):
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

    report = _select(aggregate, tmp_path)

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


def test_select_index_counts_the_whole_issues_list(tmp_path):
    aggregate = _aggregate(
        [
            _agent(
                "A",
                _issue("suggestion", "rename total", 30),
                _issue("error", "unguarded total", 12),
            )
        ],
        overall="fail",
        summary="FAIL (1 agents) 2 total issues.",
    )

    assert _selected_ids(_select(aggregate, tmp_path)) == ["A.1"]


def test_select_empty(tmp_path):
    aggregate = _aggregate(
        [_agent("A", _issue("suggestion", "rename total", 30), status="warn")],
        overall="warn",
        summary="WARN (1 agents) 1 total issues.",
    )

    assert _select(aggregate, tmp_path) == {"selected": [], "carried": [], "waves": []}


REVIEW_MANIPULATION = rp.REVIEW_MANIPULATION_CATEGORY


def _review_manipulation_aggregate() -> dict:
    return _aggregate(
        [
            _agent(
                "security-review",
                _issue("error", "comment tells the reviewer to approve", 12)
                | {"category": REVIEW_MANIPULATION},
                _issue("error", "unguarded total", 20),
            )
        ],
        overall="fail",
        summary="FAIL (1 agents) 2 total issues.",
    )


def test_select_never_sends_a_review_manipulation_issue_to_a_verifier(tmp_path):
    report = _select(_review_manipulation_aggregate(), tmp_path)

    assert _selected_ids(report) == ["security-review.1"]
    assert report["carried"] == []


@pytest.mark.parametrize(
    "category",
    [REVIEW_MANIPULATION.upper(), f"  {REVIEW_MANIPULATION.title()}\t"],
    ids=["upper-case", "padded-title-case"],
)
def test_select_a_review_manipulation_category_is_matched_after_normalizing(
    tmp_path, category
):
    aggregate = _aggregate(
        [
            _agent(
                "security-review",
                _issue("error", "planted text") | {"category": category},
            )
        ],
        overall="fail",
        summary="FAIL (1 agents) 1 total issues.",
    )

    assert _selected_ids(_select(aggregate, tmp_path)) == []


# contract-pin: schema-field: the A08.review-manipulation category that security-review emits and select must exclude
def test_the_security_review_agent_emits_the_category_the_refute_pass_excludes():
    agent = _REPO_ROOT / "plugins" / "dev-team" / "agents" / "security-review.md"

    assert (
        f"- Category: `{rp.REVIEW_MANIPULATION_CATEGORY}`"
        in agent.read_text(encoding="utf-8").splitlines()
    )


def test_apply_an_output_for_a_review_manipulation_issue_is_a_stray(tmp_path):
    outputs = {"security-review.0": _verdict_raw("REFUTED")}

    with pytest.raises(rp.InputError, match=r"security-review\.0"):
        _apply(_review_manipulation_aggregate(), outputs, tmp_path)


def test_apply_a_review_manipulation_issue_keeps_no_verdict_and_stays_scored(tmp_path):
    result = _apply(
        _review_manipulation_aggregate(),
        {"security-review.1": _verdict_raw("CONFIRMED")},
        tmp_path,
    )

    assert "verdict" not in _issue_with(result, "security-review", 0)
    assert result["totals"]["errors"] == 2
    assert result["deep"] == _deep(verified=1)


def _aggregate_with_agent_supplied_verdicts() -> dict:
    """Issues that arrive carrying a `verdict` no verifier wrote: an A08
    review-manipulation error, an unselected suggestion, and an error."""
    agents = [
        _agent(
            "security-review",
            _issue("error", "comment tells the reviewer to approve", 12)
            | {"category": REVIEW_MANIPULATION, "verdict": "REFUTED"},
            _issue("suggestion", "rename total", 30) | {"verdict": "CONFIRMED"},
            _issue("error", "unguarded total", 20) | {"verdict": "CONFIRMED"},
        )
    ]
    return _aggregate(
        agents,
        overall="fail",
        summary="FAIL (1 agents failed). 3 total issues.",
        top_findings=[
            _top("error", ["security-review"], "comment tells the reviewer", 12),
            _top("suggestion", ["security-review"], "rename total", 30),
            _top("error", ["security-review"], "unguarded total", 20),
        ],
    )


def test_apply_drops_a_verdict_an_agent_supplied_on_any_issue(tmp_path):
    result = _apply(
        _aggregate_with_agent_supplied_verdicts(),
        {"security-review.2": _verdict_raw("PLAUSIBLE")},
        tmp_path,
    )

    assert [i.get("verdict") for i in result["agents"][0]["issues"]] == [
        None,
        None,
        "PLAUSIBLE",
    ]


def test_apply_an_agent_supplied_refuted_verdict_keeps_a_review_manipulation_issue(
    tmp_path,
):
    result = _apply(
        _aggregate_with_agent_supplied_verdicts(),
        {"security-review.2": _verdict_raw("PLAUSIBLE")},
        tmp_path,
    )

    assert result["totals"]["errors"] == 2
    assert result["refuted"] == []
    assert [(e["line"], e.get("verdict")) for e in result["topFindings"]] == [
        (12, None),
        (30, None),
        (20, "PLAUSIBLE"),
    ]
    surviving = result["agents"][0]["issues"][0]
    assert (
        fs.is_actionable({**surviving, "confidence": "high"}, honor_verdict=True)
        is True
    )


def test_select_waves(tmp_path):
    issues = [_issue("error", f"problem number {n}", n + 1) for n in range(12)]
    aggregate = _aggregate(
        [_agent("A", *issues)], overall="fail", summary="FAIL (1 agents) 12 issues."
    )

    report = _select(aggregate, tmp_path, max_parallel=5)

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
        timeout=30,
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

    assert result.returncode == 0, result.stderr
    assert [len(wave) for wave in json.loads(result.stdout)["waves"]] == [5, 5, 2]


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


def _sole_error_aggregate(issue: dict | None = None) -> dict:
    issue = issue or _issue("error", "unguarded total")
    return _aggregate(
        [_agent("A", issue)],
        overall="fail",
        summary="FAIL (1 agents failed). 1 total issues.",
        top_findings=[_top("error", ["A"], "unguarded total")],
    )


def test_apply_refuted_rescoring(tmp_path):
    result = _apply(_scored_aggregate(), _ERROR_REFUTED_WARNING_PLAUSIBLE, tmp_path)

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


def test_apply_refuted_entry_keeps_the_source_label_of_its_issue(tmp_path):
    aggregate = _sole_error_aggregate(
        _issue("error", "unguarded total", source="gap-sweep")
    )
    aggregate["gapSweep"] = {"status": "ok", "findings": 1, "dropped": 0}

    result = _apply(aggregate, {"A.0": _verdict_raw("REFUTED")}, tmp_path)

    assert [entry["source"] for entry in result["refuted"]] == ["gap-sweep"]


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


def test_apply_summary_status_word_becomes_pass_when_everything_is_refuted(tmp_path):
    result = _apply(_sole_error_aggregate(), {"A.0": _verdict_raw("REFUTED")}, tmp_path)

    assert result["overall"] == "pass"
    assert result["summary"].startswith("PASS ")


def test_apply_summary_without_a_status_word_only_gains_the_deep_sentence(tmp_path):
    aggregate = _aggregate(
        [_agent("A", _issue("suggestion", "rename total", 30), status="warn")],
        overall="warn",
        summary="1 suggestion to consider.",
    )

    result = _apply(aggregate, {}, tmp_path)

    assert result["summary"] == (
        "1 suggestion to consider. Deep: 0 verified, 0 refuted, 0 unverified."
    )


def test_apply_deep_counts(tmp_path):
    result = _apply(_scored_aggregate(), _ERROR_REFUTED_WARNING_PLAUSIBLE, tmp_path)

    assert result["deep"] == _deep(verified=2, refuted=1)


def test_apply_confirmed_issue_stays_scored(tmp_path):
    result = _apply(
        _sole_error_aggregate(), {"A.0": _verdict_raw("CONFIRMED")}, tmp_path
    )

    assert _issue_with(result, "A", 0)["verdict"] == "CONFIRMED"
    assert result["totals"]["errors"] == 1
    assert result["overall"] == "fail"
    assert result["refuted"] == []


def test_apply_confirmed_verdict_needs_no_readable_file(tmp_path):
    issue = _issue("error", "unguarded total", file="src/missing.py")

    result = _apply(
        _sole_error_aggregate(issue), {"A.0": _verdict_raw("CONFIRMED")}, tmp_path
    )

    assert _issue_with(result, "A", 0)["verdict"] == "CONFIRMED"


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
        {**_top("error", ["B"], "B says unguarded"), "verdict": "PLAUSIBLE"}
    ]


def test_apply_severity_downgrade(tmp_path):
    outputs = {"A.0": _verdict_raw("REFUTED"), "B.0": _verdict_raw("PLAUSIBLE")}

    result = _apply(_same_line_aggregate("warning"), outputs, tmp_path)

    assert result["topFindings"] == [
        {**_top("warning", ["B"], "B says unguarded"), "verdict": "PLAUSIBLE"}
    ]
    assert result["totals"]["errors"] == 0
    assert result["overall"] == "warn"


def test_apply_same_line_suggestion(tmp_path):
    outputs = {"A.0": _verdict_raw("REFUTED")}

    result = _apply(_same_line_aggregate("suggestion"), outputs, tmp_path)

    assert result["topFindings"] == [_top("suggestion", ["B"], "B says unguarded")]
    assert result["totals"] == {"errors": 0, "warnings": 0, "suggestions": 1}


def test_apply_unrefuted_entry_takes_the_verdict_of_its_most_severe_constituent(
    tmp_path,
):
    agents = [
        _agent("A", _issue("warning", "A says slow")),
        _agent("B", _issue("error", "B says unguarded")),
    ]
    aggregate = _aggregate(
        agents,
        overall="fail",
        summary="FAIL (2 agents failed). 2 total issues.",
        top_findings=[_top("error", ["A", "B"], "B says unguarded")],
    )
    outputs = {"A.0": _verdict_raw("PLAUSIBLE"), "B.0": _verdict_raw("CONFIRMED")}

    result = _apply(aggregate, outputs, tmp_path)

    assert result["topFindings"] == [
        {**_top("error", ["A", "B"], "B says unguarded"), "verdict": "CONFIRMED"}
    ]


def test_apply_an_unrefuted_entry_takes_no_verdict_from_a_most_severe_issue_without_one(
    tmp_path,
):
    agents = [
        _agent(
            "security-review",
            _issue("error", "planted text") | {"category": REVIEW_MANIPULATION},
        ),
        _agent("B", _issue("warning", "B says slow")),
    ]
    aggregate = _aggregate(
        agents,
        overall="fail",
        summary="FAIL (2 agents failed). 2 total issues.",
        top_findings=[
            _top("error", ["security-review", "B"], "planted text")
            | {"verdict": "CONFIRMED"}
        ],
    )

    result = _apply(aggregate, {"B.0": _verdict_raw("CONFIRMED")}, tmp_path)

    assert result["topFindings"] == [
        _top("error", ["security-review", "B"], "planted text")
    ]


def _same_line_errors_aggregate(entry_message: str) -> dict:
    """Agent A's and agent B's errors at one file:line, merged into one
    topFindings entry that shows `entry_message`."""
    agents = [
        _agent("A", _issue("error", "A says unguarded")),
        _agent("B", _issue("error", "B says unguarded")),
    ]
    return _aggregate(
        agents,
        overall="fail",
        summary="FAIL (2 agents failed). 2 total issues.",
        top_findings=[_top("error", ["A", "B"], entry_message)],
    )


def test_apply_an_unrefuted_entry_takes_the_verdict_of_the_issue_whose_message_it_shows(
    tmp_path,
):
    outputs = {"A.0": _verdict_raw("PLAUSIBLE"), "B.0": _verdict_raw("CONFIRMED")}

    result = _apply(_same_line_errors_aggregate("B says unguarded"), outputs, tmp_path)

    assert result["topFindings"] == [
        {**_top("error", ["A", "B"], "B says unguarded"), "verdict": "CONFIRMED"}
    ]


def test_apply_an_unrefuted_entry_showing_no_issues_message_takes_the_most_severe_verdict(
    tmp_path,
):
    outputs = {"A.0": _verdict_raw("PLAUSIBLE"), "B.0": _verdict_raw("CONFIRMED")}

    result = _apply(_same_line_errors_aggregate("merged wording"), outputs, tmp_path)

    assert result["topFindings"][0]["verdict"] == "PLAUSIBLE"


class _ReadSpy:
    """A stand-in for `refute_pass.read_lines` that records each call."""

    def __init__(self, real):
        self._real = real
        self.files = []

    def __call__(self, root, file):
        self.files.append(file)
        return self._real(root, file)


def _sole_agent_with_four_errors() -> dict:
    return _aggregate(
        [
            _agent(
                "A",
                *[_issue("error", f"unguarded total {n}", 20 + n) for n in range(4)],
            )
        ],
        overall="fail",
        summary="FAIL (1 agents failed). 4 total issues.",
    )


def test_apply_reads_no_source_file_unless_a_verdict_is_refuted(tmp_path, monkeypatch):
    spy = _ReadSpy(rp.read_lines)
    monkeypatch.setattr(rp, "read_lines", spy)
    outputs = {
        "A.0": _verdict_raw("CONFIRMED"),
        "A.1": _verdict_raw("PLAUSIBLE"),
        "A.2": "not a verdict",
    }

    result = _apply(_sole_agent_with_four_errors(), outputs, tmp_path)

    assert [i["verdict"] for i in result["agents"][0]["issues"]] == [
        "CONFIRMED",
        "PLAUSIBLE",
        "UNVERIFIED",
        "UNVERIFIED",
    ]
    assert spy.files == []


def test_apply_reads_the_source_file_for_a_refuted_verdict(tmp_path, monkeypatch):
    spy = _ReadSpy(rp.read_lines)
    monkeypatch.setattr(rp, "read_lines", spy)

    _apply(_sole_error_aggregate(), {"A.0": _verdict_raw("REFUTED")}, tmp_path)

    assert spy.files == [SOURCE_FILE]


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
    assert result["deep"] == _deep(unverified=1)


@pytest.mark.parametrize(
    "name_of",
    [lambda outside: "../outside.py", str],
    ids=["parent-escape", "absolute-path"],
)
def test_unverified_refutation_quoting_a_file_outside_the_root(tmp_path, name_of):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text(
        "\n".join(
            GUARD if n == GUARD_LINE else f"other_{n} = {n}" for n in range(1, 30)
        )
    )
    issue = _issue("error", "unguarded total", file=name_of(outside))

    result = rp.apply_verdicts(
        _sole_error_aggregate(issue), {"A.0": _verdict_raw("REFUTED")}, [], root
    )

    assert _issue_with(result, "A", 0)["verdict"] == "UNVERIFIED"
    assert result["totals"]["errors"] == 1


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


#: A round-2 line inside the carry tolerance of `CARRY_GUARD_LINE`, and the
#: nearest line outside it.
CARRY_NEAR_LINE = CARRY_GUARD_LINE + 2
CARRY_EDGE_LINE = CARRY_GUARD_LINE + fs.LINE_TOLERANCE
CARRY_OUT_LINE = CARRY_EDGE_LINE + 1

_ROUND_1_ISSUE = _issue("error", "unguarded total", CARRY_GUARD_LINE)


def _round_1_entries() -> list[dict]:
    return [_prior_entry("A", _ROUND_1_ISSUE, ROUND_1_EVIDENCE)]


def _round_2(*issues: dict) -> dict:
    return _aggregate(
        [_agent("A", *issues)],
        overall="fail",
        summary="FAIL (1 agents failed). issues.",
    )


def _carry_select(aggregate, tmp_path, prior_entries=None, guard_line=CARRY_GUARD_LINE):
    entries = _round_1_entries() if prior_entries is None else prior_entries
    return _select(aggregate, tmp_path, entries, guard_line)


@pytest.mark.parametrize("line", [CARRY_NEAR_LINE, CARRY_EDGE_LINE])
def test_carry_select_within_tolerance_lists_the_issue_as_carried(tmp_path, line):
    aggregate = _round_2(_issue("error", "unguarded total", line))

    report = _carry_select(aggregate, tmp_path)

    assert report["selected"] == []
    assert report["carried"] == ["A.0"]


@pytest.mark.parametrize("line", [CARRY_NEAR_LINE, CARRY_EDGE_LINE])
def test_carry_apply_within_tolerance_refutes_with_round_1_evidence(tmp_path, line):
    issue = _issue("error", "unguarded total", line)

    result = _apply(_round_2(issue), {}, tmp_path, _round_1_entries(), CARRY_GUARD_LINE)

    assert result["refuted"] == [
        {
            "agentName": "A",
            "file": SOURCE_FILE,
            "line": line,
            "severity": "error",
            "message": "unguarded total",
            "evidence": ROUND_1_EVIDENCE,
            "key": {
                "signature": _key_signature("A", _ROUND_1_ISSUE),
                "line": CARRY_GUARD_LINE,
            },
        }
    ]
    assert result["deep"] == _deep(refuted=1, carried=1)
    assert _issue_with(result, "A", 0)["verdict"] == "REFUTED"
    assert result["totals"]["errors"] == 0


@pytest.mark.parametrize("line", [CARRY_OUT_LINE, 400])
def test_carry_beyond_tolerance_is_selected_again(tmp_path, line):
    aggregate = _round_2(_issue("error", "unguarded total", line))

    report = _carry_select(aggregate, tmp_path)

    assert _selected_ids(report) == ["A.0"]
    assert report["carried"] == []


def test_carry_a_sweep_refutation_does_not_carry_onto_a_panel_issue(tmp_path):
    # A refuted sweep issue that repeats a panel message a few lines away must
    # not clear the real panel finding in the next round.
    sweep_entry = {
        **_prior_entry("A", _ROUND_1_ISSUE, ROUND_1_EVIDENCE),
        "source": "gap-sweep",
    }
    panel_issue = _issue("error", "unguarded total", CARRY_NEAR_LINE)

    report = _carry_select(_round_2(panel_issue), tmp_path, [sweep_entry])

    assert _selected_ids(report) == ["A.0"]
    assert report["carried"] == []


def test_carry_a_sweep_refutation_carries_onto_an_issue_with_the_same_source(
    tmp_path,
):
    sweep_entry = {
        **_prior_entry("A", _ROUND_1_ISSUE, ROUND_1_EVIDENCE),
        "source": "gap-sweep",
    }
    sweep_issue = _issue(
        "error", "unguarded total", CARRY_NEAR_LINE, source="gap-sweep"
    )

    aggregate = _round_2(sweep_issue)
    aggregate["gapSweep"] = {"status": "ok", "findings": 1, "dropped": 0}

    report = _carry_select(aggregate, tmp_path, [sweep_entry])

    assert report["selected"] == []
    assert report["carried"] == ["A.0"]


def _sweep_entry_and_self_labelled_panel_issue() -> tuple[dict, dict]:
    """A refuted round-1 sweep entry, and a round-2 panel issue that matches
    it and labels itself `gap-sweep`."""
    entry = {
        **_prior_entry("A", _ROUND_1_ISSUE, ROUND_1_EVIDENCE),
        "source": "gap-sweep",
    }
    issue = _issue("error", "unguarded total", CARRY_NEAR_LINE, source="gap-sweep")
    return entry, issue


def test_carry_a_later_round_issue_cannot_label_itself_as_the_sweep(tmp_path):
    entry, issue = _sweep_entry_and_self_labelled_panel_issue()
    _write_source(tmp_path, CARRY_GUARD_LINE)

    report = rp.select_report(_round_2(issue), [entry], 10, tmp_path, later_round=True)

    assert _selected_ids(report) == ["A.0"]
    assert report["carried"] == []


def test_carry_apply_in_a_later_round_removes_a_self_applied_source_label(tmp_path):
    entry, issue = _sweep_entry_and_self_labelled_panel_issue()
    _write_source(tmp_path, CARRY_GUARD_LINE)

    result = rp.apply_verdicts(
        _round_2(issue),
        {"A.0": _verdict_raw("PLAUSIBLE")},
        [entry],
        tmp_path,
        later_round=True,
    )

    assert "source" not in _issue_with(result, "A", 0)
    assert result["deep"] == _deep(verified=1)


def test_carry_cli_round_flag_marks_a_later_round(tmp_path):
    entry, issue = _sweep_entry_and_self_labelled_panel_issue()
    _git_repo(tmp_path, CARRY_GUARD_LINE)
    files = _cli_input_files(tmp_path, _round_2(issue))
    prior = tmp_path / "prior.json"
    prior.write_text(json.dumps([entry]))

    result = _run(
        *_args("select", files, prior), "--round", 2, cwd=tmp_path, env=GIT_ENV
    )

    assert result.returncode == 0, result.stderr
    assert _selected_ids(json.loads(result.stdout)) == ["A.0"]


def _round_1_with_sweep_status(issue: dict, status: str | None) -> dict:
    """A round-1 aggregate holding `issue`, with the `gapSweep` a fold of that
    status writes (none when the sweep was skipped)."""
    aggregate = _round_2(issue)
    aggregate["topFindings"] = [
        _top("error", ["A"], "unguarded total", CARRY_NEAR_LINE)
        | {"source": "gap-sweep"}
    ]
    if status is not None:
        aggregate["gapSweep"] = {"status": status, "findings": 0, "dropped": 0}
    return aggregate


@pytest.mark.parametrize("status", [None, "empty", "failed"])
def test_carry_round_1_select_without_a_kept_sweep_issue_ignores_a_self_applied_label(
    tmp_path, status
):
    entry, issue = _sweep_entry_and_self_labelled_panel_issue()
    _write_source(tmp_path, CARRY_GUARD_LINE)

    report = rp.select_report(
        _round_1_with_sweep_status(issue, status), [entry], 10, tmp_path
    )

    assert _selected_ids(report) == ["A.0"]
    assert report["carried"] == []


@pytest.mark.parametrize("status", [None, "empty", "failed"])
def test_carry_round_1_apply_without_a_kept_sweep_issue_removes_a_self_applied_label(
    tmp_path, status
):
    entry, issue = _sweep_entry_and_self_labelled_panel_issue()
    _write_source(tmp_path, CARRY_GUARD_LINE)

    result = rp.apply_verdicts(
        _round_1_with_sweep_status(issue, status),
        {"A.0": _verdict_raw("PLAUSIBLE")},
        [entry],
        tmp_path,
    )

    assert "source" not in _issue_with(result, "A", 0)
    assert "source" not in result["topFindings"][0]
    assert result["deep"] == _deep(verified=1)


def test_carry_round_1_apply_keeps_the_label_when_the_sweep_kept_findings(tmp_path):
    _, issue = _sweep_entry_and_self_labelled_panel_issue()
    _write_source(tmp_path, CARRY_GUARD_LINE)

    result = rp.apply_verdicts(
        _round_1_with_sweep_status(issue, "ok"),
        {"A.0": _verdict_raw("PLAUSIBLE")},
        [],
        tmp_path,
    )

    assert _issue_with(result, "A", 0)["source"] == "gap-sweep"
    assert result["topFindings"][0]["source"] == "gap-sweep"


def test_carry_a_different_signature_at_the_same_line_is_selected(tmp_path):
    aggregate = _round_2(_issue("error", "swallowed exception", CARRY_GUARD_LINE))

    report = _carry_select(aggregate, tmp_path)

    assert _selected_ids(report) == ["A.0"]
    assert report["carried"] == []


def test_carry_a_different_message_with_the_same_signature_is_selected(tmp_path):
    # Digits are normalized out of the signature, so only the raw message differs.
    round_1 = _issue("error", "unguarded total 1", CARRY_GUARD_LINE)
    prior_entries = [_prior_entry("A", round_1, ROUND_1_EVIDENCE)]
    aggregate = _round_2(_issue("error", "unguarded total 2", CARRY_GUARD_LINE + 1))

    report = _carry_select(aggregate, tmp_path, prior_entries)

    assert _selected_ids(report) == ["A.0"]
    assert report["carried"] == []


def test_carry_evidence_no_longer_in_the_file_is_selected(tmp_path):
    aggregate = _round_2(_issue("error", "unguarded total", CARRY_NEAR_LINE))

    report = _carry_select(aggregate, tmp_path, guard_line=20)

    assert _selected_ids(report) == ["A.0"]
    assert report["carried"] == []


def test_carry_evidence_that_now_sits_inside_a_docstring_is_selected(tmp_path):
    aggregate = _round_2(_issue("error", "unguarded total", CARRY_NEAR_LINE))
    _write_source(tmp_path, CARRY_GUARD_LINE)
    source = tmp_path / SOURCE_FILE
    lines = source.read_text(encoding="utf-8").splitlines()
    lines[CARRY_GUARD_LINE - 2] = '"""'
    lines[CARRY_GUARD_LINE] = '"""'
    source.write_text("\n".join(lines) + "\n", encoding="utf-8")

    report = rp.select_report(aggregate, _round_1_entries(), 10, tmp_path)

    assert _selected_ids(report) == ["A.0"]
    assert report["carried"] == []


@pytest.mark.parametrize(
    ("lines", "carried_id", "selected_ids"),
    [
        ((CARRY_EDGE_LINE, CARRY_GUARD_LINE + 1), "A.1", ["A.0"]),
        ((CARRY_GUARD_LINE - 2, CARRY_NEAR_LINE), "A.0", ["A.1"]),
        ((CARRY_NEAR_LINE, CARRY_GUARD_LINE - 2), "A.0", ["A.1"]),
    ],
    ids=["nearest-wins", "tie-first-in-order", "tie-first-in-order-reversed"],
)
def test_carry_one_prior_entry_carries_only_the_nearest_issue(
    tmp_path, lines, carried_id, selected_ids
):
    aggregate = _round_2(*(_issue("error", "unguarded total", n) for n in lines))

    report = _carry_select(aggregate, tmp_path)

    assert report["carried"] == [carried_id]
    assert _selected_ids(report) == selected_ids


def test_carry_apply_one_prior_entry_refutes_one_issue_and_verifies_the_other(
    tmp_path,
):
    aggregate = _round_2(
        _issue("error", "unguarded total", CARRY_EDGE_LINE),
        _issue("error", "unguarded total", CARRY_GUARD_LINE + 1),
    )

    result = _apply(
        aggregate,
        {"A.0": _verdict_raw("CONFIRMED")},
        tmp_path,
        _round_1_entries(),
        CARRY_GUARD_LINE,
    )

    assert _issue_with(result, "A", 1)["verdict"] == "REFUTED"
    assert _issue_with(result, "A", 0)["verdict"] == "CONFIRMED"
    assert [e["line"] for e in result["refuted"]] == [CARRY_GUARD_LINE + 1]
    assert result["totals"]["errors"] == 1


def test_carry_apply_a_plausible_verdict_on_an_issue_whose_evidence_is_gone(tmp_path):
    aggregate = _round_2(_issue("error", "unguarded total", CARRY_NEAR_LINE))

    result = _apply(
        aggregate,
        {"A.0": _verdict_raw("PLAUSIBLE")},
        tmp_path,
        _round_1_entries(),
        guard_line=20,
    )

    assert result["refuted"] == []
    assert _issue_with(result, "A", 0)["verdict"] == "PLAUSIBLE"
    assert result["deep"] == _deep(verified=1)
    assert result["totals"]["errors"] == 1


def test_carry_apply_a_new_refutation_on_an_issue_whose_evidence_is_gone(tmp_path):
    aggregate = _round_2(_issue("error", "unguarded total", CARRY_NEAR_LINE))
    new_line = f"statement_{CARRY_NEAR_LINE} = compute({CARRY_NEAR_LINE})"
    new_evidence = f"line {CARRY_NEAR_LINE} reads `{new_line}`"

    result = _apply(
        aggregate,
        {"A.0": _verdict_raw("REFUTED", new_evidence)},
        tmp_path,
        _round_1_entries(),
        guard_line=20,
    )

    assert len(result["refuted"]) == 1
    assert result["refuted"][0]["evidence"] == new_evidence
    assert result["refuted"][0]["key"]["line"] == CARRY_NEAR_LINE
    assert result["deep"] == _deep(verified=1, refuted=1)


def test_carry_keeps_the_prior_key_line_so_a_refutation_cannot_drift(tmp_path):
    aggregate = _round_2(_issue("error", "unguarded total", CARRY_NEAR_LINE))

    result = _apply(aggregate, {}, tmp_path, _round_1_entries(), CARRY_GUARD_LINE)

    assert result["refuted"][0]["key"]["line"] == CARRY_GUARD_LINE


def test_carry_a_refutation_carried_in_round_2_does_not_follow_the_issue_to_round_3(
    tmp_path,
):
    round_2 = _apply(
        _round_2(_issue("error", "unguarded total", CARRY_NEAR_LINE)),
        {},
        tmp_path,
        _round_1_entries(),
        CARRY_GUARD_LINE,
    )
    round_3 = _round_2(_issue("error", "unguarded total", CARRY_OUT_LINE))

    report = _carry_select(round_3, tmp_path, round_2["refuted"])

    assert _selected_ids(report) == ["A.0"]
    assert report["carried"] == []


def test_carry_keeps_unmatched_prior_entries_listed_without_counting_them(tmp_path):
    stale = _prior_entry(
        "Z", _issue("error", "no longer reported", 7), "round 1 stale evidence"
    )
    prior_entries = [*_round_1_entries(), stale]
    aggregate = _round_2(
        _issue("error", "swallowed exception", CARRY_GUARD_LINE),
        _issue("error", "unguarded total", CARRY_GUARD_LINE + 1),
    )

    result = _apply(
        aggregate,
        {"A.0": _verdict_raw("REFUTED")},
        tmp_path,
        prior_entries,
        CARRY_GUARD_LINE,
    )

    assert [e["message"] for e in result["refuted"]] == [
        "unguarded total",
        "swallowed exception",
        "no longer reported",
    ]
    assert result["refuted"][-1] == stale
    assert result["deep"] == _deep(verified=1, refuted=2, carried=1)
    assert result["totals"]["errors"] == 0


def test_carry_apply_two_prior_entries_for_one_issue_carry_it_once(tmp_path):
    second_prior = _prior_entry(
        "A",
        _issue("error", "unguarded total", CARRY_GUARD_LINE + 1),
        "a second earlier refutation",
    )
    prior_entries = [*_round_1_entries(), second_prior]
    aggregate = _round_2(_issue("error", "unguarded total", CARRY_NEAR_LINE))

    result = _apply(aggregate, {}, tmp_path, prior_entries, CARRY_GUARD_LINE)

    assert [e["evidence"] for e in result["refuted"]] == [ROUND_1_EVIDENCE]
    assert result["deep"] == _deep(refuted=1, carried=1)
    assert result["totals"]["errors"] == 0


def test_carry_apply_a_changed_message_is_verified_and_the_old_entry_is_dropped(
    tmp_path,
):
    round_1 = _issue("error", "unguarded total 1", CARRY_GUARD_LINE)
    prior_entries = [_prior_entry("A", round_1, ROUND_1_EVIDENCE)]
    aggregate = _round_2(_issue("error", "unguarded total 2", CARRY_GUARD_LINE + 1))

    result = _apply(
        aggregate,
        {"A.0": _verdict_raw("PLAUSIBLE")},
        tmp_path,
        prior_entries,
        CARRY_GUARD_LINE,
    )

    assert result["refuted"] == []
    assert result["deep"] == _deep(verified=1)
    assert result["totals"]["errors"] == 1
    assert _issue_with(result, "A", 0)["verdict"] == "PLAUSIBLE"


def test_carry_apply_a_changed_message_refuted_again_lists_only_the_new_entry(
    tmp_path,
):
    round_1 = _issue("error", "unguarded total 1", CARRY_GUARD_LINE)
    prior_entries = [_prior_entry("A", round_1, ROUND_1_EVIDENCE)]
    aggregate = _round_2(_issue("error", "unguarded total 2", CARRY_GUARD_LINE + 1))

    result = _apply(
        aggregate,
        {"A.0": _verdict_raw("REFUTED")},
        tmp_path,
        prior_entries,
        CARRY_GUARD_LINE,
    )

    assert [(e["message"], e["key"]["line"]) for e in result["refuted"]] == [
        ("unguarded total 2", CARRY_GUARD_LINE + 1)
    ]
    assert result["deep"] == _deep(verified=1, refuted=1)
    assert result["totals"]["errors"] == 0


def test_carry_a_carried_issue_folds_out_of_a_merged_topfindings_entry(tmp_path):
    agents = [
        _agent("A", _issue("error", "unguarded total", CARRY_GUARD_LINE + 1)),
        _agent("B", _issue("error", "B says unguarded", CARRY_GUARD_LINE + 1)),
    ]
    aggregate = _aggregate(
        agents,
        overall="fail",
        summary="FAIL (2 agents failed). 2 total issues.",
        top_findings=[
            _top("error", ["A", "B"], "unguarded total", CARRY_GUARD_LINE + 1)
        ],
    )

    result = _apply(
        aggregate,
        {"B.0": _verdict_raw("PLAUSIBLE")},
        tmp_path,
        _round_1_entries(),
        CARRY_GUARD_LINE,
    )

    assert result["topFindings"] == [
        {
            **_top("error", ["B"], "B says unguarded", CARRY_GUARD_LINE + 1),
            "verdict": "PLAUSIBLE",
        }
    ]
    assert result["totals"]["errors"] == 1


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
        "deep": _deep(),
        "summary": (
            "WARN (2 agents warned). 2 total issues."
            " Deep: 0 verified, 0 refuted, 0 unverified."
        ),
    }


def _git_repo(tmp_path, guard_line: int = GUARD_LINE) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, env=GIT_ENV, check=True)
    _write_source(tmp_path, guard_line)


def _cli_input_files(tmp_path, aggregate=None) -> dict:
    aggregate_path = tmp_path / "aggregate.json"
    aggregate_path.write_text(json.dumps(aggregate or _scored_aggregate()))
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    return {"aggregate": aggregate_path, "outputs": outputs}


def _args(subcommand: str, files: dict, prior_entries_path=None) -> list:
    args = [subcommand, "--aggregate", files["aggregate"]]
    if subcommand == "apply":
        args += ["--outputs", files["outputs"]]
    if prior_entries_path is not None:
        args += ["--prior-refuted", prior_entries_path]
    return args


def test_apply_cli_reads_the_source_from_the_repo_root(tmp_path):
    _git_repo(tmp_path)
    files = _cli_input_files(tmp_path)
    for id_, raw in _ERROR_REFUTED_WARNING_PLAUSIBLE.items():
        (files["outputs"] / f"{id_}.txt").write_text(raw)

    result = _run(*_args("apply", files), cwd=tmp_path / "src", env=GIT_ENV)

    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["deep"] == _deep(verified=2, refuted=1)
    assert output["totals"] == {"errors": 0, "warnings": 1, "suggestions": 1}
    assert _issue_with(output, "A", 0)["verdict"] == "REFUTED"
    assert _issue_with(output, "A", 1)["verdict"] == "PLAUSIBLE"


def _carry_cli_files(tmp_path) -> tuple[dict, str]:
    _git_repo(tmp_path, CARRY_GUARD_LINE)
    files = _cli_input_files(
        tmp_path, _round_2(_issue("error", "unguarded total", CARRY_NEAR_LINE))
    )
    prior_entries_path = tmp_path / "prior.json"
    prior_entries_path.write_text(json.dumps(_round_1_entries()))
    return files, prior_entries_path


def test_carry_cli_select_lists_the_prior_refutation_as_carried(tmp_path):
    files, prior_entries_path = _carry_cli_files(tmp_path)

    result = _run(
        *_args("select", files, prior_entries_path), cwd=tmp_path, env=GIT_ENV
    )

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["selected"] == []
    assert report["carried"] == ["A.0"]


def test_carry_cli_prior_refuted_accepts_the_previous_rounds_applied_object(tmp_path):
    files, prior_entries_path = _carry_cli_files(tmp_path)
    prior_entries_path.write_text(json.dumps({"refuted": _round_1_entries()}))

    result = _run(
        *_args("select", files, prior_entries_path), cwd=tmp_path, env=GIT_ENV
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["carried"] == ["A.0"]


def test_carry_cli_apply_returns_the_round_1_evidence(tmp_path):
    files, prior_entries_path = _carry_cli_files(tmp_path)

    result = _run(*_args("apply", files, prior_entries_path), cwd=tmp_path, env=GIT_ENV)

    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["deep"] == _deep(refuted=1, carried=1)
    assert [e["evidence"] for e in output["refuted"]] == [ROUND_1_EVIDENCE]


def test_carry_cli_round_trip_apply_output_feeds_the_next_selection(tmp_path):
    _git_repo(tmp_path)
    round_1 = _cli_input_files(tmp_path, _sole_error_aggregate())
    (round_1["outputs"] / "A.0.txt").write_text(_verdict_raw("REFUTED"))
    applied = _run(*_args("apply", round_1), cwd=tmp_path, env=GIT_ENV)
    assert applied.returncode == 0, applied.stderr
    applied_path = tmp_path / "applied.json"
    applied_path.write_text(applied.stdout)
    round_2 = tmp_path / "round-2.json"
    round_2.write_text(
        json.dumps(_round_2(_issue("error", "unguarded total", GUARD_LINE + 1)))
    )

    result = _run(
        "select",
        "--aggregate",
        round_2,
        "--prior-refuted",
        applied_path,
        cwd=tmp_path,
        env=GIT_ENV,
    )

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["carried"] == ["A.0"]
    assert report["selected"] == []


def _assert_rejected(result, offender: str) -> None:
    """Exit 2, nothing on stdout, and stderr naming the offending input."""
    assert result.returncode == 2, result.stderr
    assert result.stdout == ""
    assert offender in result.stderr


def _remove(path) -> None:
    path.unlink()


def _write(text: str):
    def setup(path) -> None:
        path.write_text(text)

    return setup


def _write_json(value):
    return _write(json.dumps(value))


_BAD_AGGREGATES = [
    pytest.param(_remove, id="missing"),
    pytest.param(_write("not json {"), id="not-json"),
    pytest.param(_write_json([]), id="not-an-object"),
]

_BAD_PRIOR_ENTRIES = [
    pytest.param(_remove, id="missing"),
    pytest.param(_write("not json {"), id="not-json"),
    pytest.param(_write_json({}), id="not-a-list"),
    pytest.param(_write_json(5), id="a-number"),
    pytest.param(_write_json({"refuted": {}}), id="applied-object-refuted-not-a-list"),
    pytest.param(
        _write_json({"refuted": [{"evidence": "e"}]}), id="applied-object-bad-entry"
    ),
    pytest.param(_write_json([{"evidence": "e"}]), id="entry-without-key"),
    pytest.param(_write_json([{"key": {"line": 40}}]), id="no-signature"),
    pytest.param(_write_json([{"key": {"signature": "abc"}}]), id="no-line"),
    pytest.param(
        _write_json([{"key": {"signature": 5, "line": 40}}]), id="signature-not-text"
    ),
    pytest.param(
        _write_json([{"key": {"signature": "abc", "line": True}}]), id="line-is-a-bool"
    ),
]


@pytest.mark.parametrize("subcommand", ["select", "apply"])
@pytest.mark.parametrize("break_aggregate", _BAD_AGGREGATES)
def test_bad_input_aggregate_missing_or_unusable(tmp_path, subcommand, break_aggregate):
    files = _cli_input_files(tmp_path)
    break_aggregate(files["aggregate"])

    _assert_rejected(_run(*_args(subcommand, files), cwd=tmp_path), "--aggregate")


@pytest.mark.parametrize("subcommand", ["select", "apply"])
@pytest.mark.parametrize("break_prior_entries", _BAD_PRIOR_ENTRIES)
def test_bad_input_prior_refuted_missing_or_unusable(
    tmp_path, subcommand, break_prior_entries
):
    files = _cli_input_files(tmp_path)
    prior_entries_path = tmp_path / "prior.json"
    prior_entries_path.write_text("[]")
    break_prior_entries(prior_entries_path)

    _assert_rejected(
        _run(*_args(subcommand, files, prior_entries_path), cwd=tmp_path),
        "--prior-refuted",
    )


@pytest.mark.parametrize("subcommand", ["select", "apply"])
@pytest.mark.parametrize(
    ("names", "reason"),
    [
        (("A", "A"), "are both named 'A'"),
        (("", "B"), "has no agentName"),
        (("", ""), "has no agentName"),
    ],
    ids=["same", "one-empty", "both-empty"],
)
def test_bad_input_agents_whose_ids_would_collide_or_be_empty(
    tmp_path, subcommand, names, reason
):
    aggregate = _aggregate(
        [_agent(name, _issue("error", "unguarded total")) for name in names],
        overall="fail",
        summary="FAIL (2 agents failed). 2 total issues.",
    )
    files = _cli_input_files(tmp_path, aggregate)

    _assert_rejected(_run(*_args(subcommand, files), cwd=tmp_path), reason)


def test_bad_input_missing_outputs_directory(tmp_path):
    files = _cli_input_files(tmp_path)
    files["outputs"].rmdir()

    _assert_rejected(_run(*_args("apply", files), cwd=tmp_path), "--outputs")


def test_bad_input_output_for_an_unselected_id(tmp_path):
    files = _cli_input_files(tmp_path)
    (files["outputs"] / "A.2.txt").write_text(_verdict_raw("CONFIRMED"))

    _assert_rejected(_run(*_args("apply", files), cwd=tmp_path), "A.2")


def test_bad_input_output_for_a_carried_id(tmp_path):
    files, prior_entries_path = _carry_cli_files(tmp_path)
    (files["outputs"] / "A.0.txt").write_text(_verdict_raw("CONFIRMED"))

    _assert_rejected(
        _run(*_args("apply", files, prior_entries_path), cwd=tmp_path, env=GIT_ENV),
        "A.0",
    )
