"""Tests for skills/code-review/scripts/write_pr_review_gate.py.

The script, not the orchestrating model, decides whether to write
`.claude/memory/.pr-review-passed`. It writes the branch-diff hash only when
the ledger evidence the PR hook checks passes and the review's own outcome
is a pass.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_PLUGIN = _REPO_ROOT / "plugins" / "dev-team"
_SCRIPT = _PLUGIN / "skills" / "code-review" / "scripts" / "write_pr_review_gate.py"
_HOOK = _PLUGIN / "hooks" / "pre_pr_review.py"
_REQUIRED_ROSTER = _PLUGIN / "skills" / "code-review" / "scripts" / "required_roster.py"

for _lib in (_PLUGIN / "tests" / "lib", _PLUGIN / "hooks" / "lib"):
    if str(_lib) not in sys.path:
        sys.path.insert(0, str(_lib))

import unimportable_module  # type: ignore[import-not-found]
from hermetic import hermetic_git_env  # type: ignore[import-not-found]
from review_gate_hash import (  # type: ignore[import-not-found]
    branch_diff_gate_hash,
)

_GATE = Path(".claude") / "memory" / ".pr-review-passed"
_LEDGER = Path(".claude") / "metrics" / "boundary-events.jsonl"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """`main` with one commit, then `feature` adding `a.ts`."""
    return _feature_repo(tmp_path, "a.ts")


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args], cwd=repo, env=hermetic_git_env(home=repo), check=True
    )


def _feature_repo(tmp_path: Path, path: str) -> Path:
    """`main` with one commit, then `feature` adding `path`."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@t")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / "base.txt").write_text("base\n")
    _git(tmp_path, "add", "base.txt")
    _git(tmp_path, "commit", "-q", "-m", "initial")
    _git(tmp_path, "checkout", "-q", "-b", "feature")
    target = tmp_path / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("v1\n")
    _git(tmp_path, "add", path)
    _git(tmp_path, "commit", "-q", "-m", "feature work")
    return tmp_path


def _roster(repo: Path) -> list[str]:
    """The roster the gate requires, from the CLI step 3 dispatches from."""
    completed = subprocess.run(
        ["python3", str(_REQUIRED_ROSTER), "--since", "main"],
        cwd=str(repo),
        env=hermetic_git_env(home=repo),
        capture_output=True,
        text=True,
        check=True,
    )
    lenses = json.loads(completed.stdout)["lenses"]
    assert len(lenses) >= 2, lenses
    return lenses


def _leave_gate_from_earlier_review(repo: Path) -> None:
    """A gate file an earlier review left, holding the current hash."""
    gate = repo / _GATE
    gate.parent.mkdir(parents=True, exist_ok=True)
    gate.write_text(branch_diff_gate_hash("main", cwd=repo) + "\n")


def _ledger(repo: Path, rows: list[tuple[str, str, str]]) -> str:
    """Append `(hook, decision, matched_rule)` rows bound to the branch diff;
    return the branch-diff hash."""
    subject_hash = branch_diff_gate_hash("main", cwd=repo)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    log = repo / _LEDGER
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as fh:
        for hook, decision, rule in rows:
            fh.write(
                json.dumps(
                    {
                        "ts": stamp,
                        "hook": hook,
                        "tool": "Agent" if decision == "record" else "Skill",
                        "decision": decision,
                        "matched_rule": rule,
                        "plugin_version": "0.0.0",
                        "subject_hash": subject_hash,
                    }
                )
                + "\n"
            )
    return subject_hash


def _dispatched(repo: Path, lenses: list[str]) -> str:
    return _ledger(repo, [("agent_dispatch_ledger", "record", lens) for lens in lenses])


def _env() -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
    }


def _run_gate_writer(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        ["python3", str(_SCRIPT), *args],
        cwd=str(repo),
        env=_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    # Shown by `pytest -rP`, so a reader of the output sees the real refusal.
    print(f"write_pr_review_gate.py {' '.join(args)}")
    print(f"exit code: {completed.returncode}")
    print(f"gate file exists: {(repo / _GATE).exists()}")
    print(f"stderr: {completed.stderr}")
    return completed


def _pr_create(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["python3", str(_HOOK)],
        input=json.dumps({"tool_input": {"command": "gh pr create"}, "cwd": str(repo)}),
        cwd=str(repo),
        env=_env(),
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("overall", ["pass", "warn"])
def test_a_full_panel_review_writes_the_gate_and_the_pr_hook_accepts_it(
    repo: Path, overall: str
) -> None:
    subject_hash = _dispatched(repo, _roster(repo))

    result = _run_gate_writer(repo, "--overall", overall)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (repo / _GATE).read_text().strip() == subject_hash
    assert _pr_create(repo).returncode == 0


def test_a_partial_panel_is_refused_naming_the_missing_lens(repo: Path) -> None:
    roster = _roster(repo)
    _dispatched(repo, roster[:-1])
    _leave_gate_from_earlier_review(repo)

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 1
    assert "lens-roster-incomplete" in result.stderr
    assert roster[-1] in result.stderr
    assert "PR_GATE_BYPASS_REASON" not in result.stderr
    assert not (repo / _GATE).exists()


def test_a_dispatch_failure_on_record_is_refused(repo: Path) -> None:
    roster = _roster(repo)
    _dispatched(repo, roster)
    _ledger(repo, [("code-review", "dispatch-failure", roster[0])])
    _leave_gate_from_earlier_review(repo)

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 1
    assert "dispatch-failure" in result.stderr
    assert not (repo / _GATE).exists()


@pytest.mark.parametrize(
    ("args", "reason"),
    [
        (["--overall", "fail"], "overall result is fail"),
        (["--overall", "warn", "--escalated"], "escalated"),
    ],
    ids=["overall-fail", "escalated-warn"],
)
def test_a_failing_or_escalated_review_is_refused(
    repo: Path, args: list[str], reason: str
) -> None:
    _dispatched(repo, _roster(repo))
    _leave_gate_from_earlier_review(repo)

    result = _run_gate_writer(repo, *args)

    assert result.returncode == 1
    assert reason in result.stderr
    assert not (repo / _GATE).exists()


def test_a_branch_diff_that_cannot_be_computed_is_refused(repo: Path) -> None:
    _dispatched(repo, _roster(repo))
    _leave_gate_from_earlier_review(repo)
    _git(repo, "branch", "-q", "-D", "main")

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 1
    assert "could not compute the branch diff" in result.stderr
    assert not (repo / _GATE).exists()


_DOC_ONLY_EVENT = ("code-review", "bypass", "doc-only-review-exempt")


def test_a_doc_only_diff_with_its_exemption_event_writes_the_gate(
    tmp_path: Path,
) -> None:
    repo = _feature_repo(tmp_path, "docs/guide.md")
    subject_hash = _ledger(repo, [_DOC_ONLY_EVENT])

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 0, result.stdout + result.stderr
    assert (repo / _GATE).read_text().strip() == subject_hash


def test_a_doc_only_event_does_not_cover_a_code_diff(repo: Path) -> None:
    _ledger(repo, [_DOC_ONLY_EVENT])
    _leave_gate_from_earlier_review(repo)

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 1
    assert "dispatch-evidence-missing" in result.stderr
    assert not (repo / _GATE).exists()


def test_a_refusal_removes_a_gate_file_left_by_an_earlier_review(repo: Path) -> None:
    subject_hash = _dispatched(repo, _roster(repo)[:1])
    (repo / _GATE).parent.mkdir(parents=True, exist_ok=True)
    (repo / _GATE).write_text(subject_hash + "\n")

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 1
    assert not (repo / _GATE).exists()


@pytest.mark.parametrize("failure", unimportable_module.FAILURES)
def test_an_unimportable_evidence_module_refuses_and_leaves_no_gate_file(
    repo: Path, failure: str
) -> None:
    """The evidence module fails to import with `ImportError` or with any
    other exception: either way the writer refuses."""
    _dispatched(repo, _roster(repo))
    _leave_gate_from_earlier_review(repo)
    runner = (
        unimportable_module.prelude("pr_review_evidence", failure)
        + "import runpy\n"
        + f"sys.argv = [{str(_SCRIPT)!r}, '--overall', 'pass']\n"
        + f"runpy.run_path({str(_SCRIPT)!r}, run_name='__main__')\n"
    )

    result = subprocess.run(
        ["python3", "-c", runner],
        cwd=str(repo),
        env=_env(),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "could not load the evidence check" in result.stderr
    assert "PR_GATE_BYPASS_REASON" not in result.stderr
    assert not (repo / _GATE).exists()


_BOUNDARY_EVENTS = Path(".claude") / "metrics" / "boundary-events.jsonl"
_WRITER_RULE = re.compile(r"not written — (\S+)")


def test_the_writer_and_the_hook_refuse_one_branch_with_the_same_rule(
    repo: Path,
) -> None:
    _dispatched(repo, _roster(repo)[:-1])
    _leave_gate_from_earlier_review(repo)

    hook_result = _pr_create(repo)
    writer_result = _run_gate_writer(repo, "--overall", "pass")

    events = [
        json.loads(line) for line in (repo / _BOUNDARY_EVENTS).read_text().splitlines()
    ]
    hook_rules = [
        event["matched_rule"]
        for event in events
        if event["hook"] == "pre_pr_review" and event["decision"] == "block"
    ]
    writer_rule = _WRITER_RULE.search(writer_result.stderr)
    assert hook_result.returncode == 2
    assert writer_result.returncode == 1
    assert writer_rule is not None, writer_result.stderr
    assert hook_rules == [writer_rule.group(1)] == ["lens-roster-incomplete"]


# -- The round ledger decides escalation ------------------------------------

_RUN_ID_CLI = _PLUGIN / "hooks" / "lib" / "review_run_id.py"
_ROUND_LEDGER = Path(".claude") / "memory" / "review-round-state.json"
_UNBLOCK = "fix the outstanding findings and rerun /dev-team:code-review"
_OTHER_CHANGESET = "round ledger ignored: it belongs to another changeset"
_OTHER_RUN_ID = "0123456789abcdef"


def _run_id(repo: Path) -> str:
    """The branch's run id, from the CLI step 6a calls."""
    completed = subprocess.run(
        ["python3", str(_RUN_ID_CLI), "--branch-diff"],
        cwd=str(repo),
        env=_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()


def _write_round_ledger(
    repo: Path,
    *,
    reason: str | None,
    run_id: str | None = None,
    age: timedelta = timedelta(hours=1),
    rounds: list[dict] | None = None,
) -> None:
    started_at = datetime.now(timezone.utc) - age
    ledger = repo / _ROUND_LEDGER
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text(
        json.dumps(
            {
                "run_id": run_id or _run_id(repo),
                "started_at": started_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "all_keys": [],
                "rounds": (
                    [{"round": 3, "reason": reason}] if rounds is None else rounds
                ),
            }
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    ("reason", "message"),
    [
        ("round-cap", "round cap reached"),
        (None, "fix loop unfinished"),
        ("stalled", "fix loop ended with stalled"),
    ],
    ids=["round-cap", "unfinished", "stalled"],
)
def test_an_unconverged_round_ledger_refuses_without_the_escalation_flag(
    repo: Path, reason: str | None, message: str
) -> None:
    _dispatched(repo, _roster(repo))
    _write_round_ledger(repo, reason=reason)
    _leave_gate_from_earlier_review(repo)

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 1
    assert message in result.stderr
    assert "round 3" in result.stderr
    assert _UNBLOCK in result.stderr
    assert not (repo / _GATE).exists()


def test_a_converged_round_ledger_writes_the_gate(repo: Path) -> None:
    subject_hash = _dispatched(repo, _roster(repo))
    _write_round_ledger(repo, reason="converged")

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 0, result.stdout + result.stderr
    assert (repo / _GATE).read_text().strip() == subject_hash


def test_a_converged_ledger_does_not_excuse_a_missing_lens(repo: Path) -> None:
    _dispatched(repo, _roster(repo)[:-1])
    _write_round_ledger(repo, reason="converged")
    _leave_gate_from_earlier_review(repo)

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 1
    assert "lens-roster-incomplete" in result.stderr
    assert not (repo / _GATE).exists()


def test_a_ledger_for_another_changeset_is_noted_and_leaves_the_decision_to_the_flag(
    repo: Path,
) -> None:
    subject_hash = _dispatched(repo, _roster(repo))
    _write_round_ledger(repo, reason="round-cap", run_id=_OTHER_RUN_ID)

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 0, result.stdout + result.stderr
    assert _OTHER_CHANGESET in result.stderr
    assert (repo / _GATE).read_text().strip() == subject_hash


def _arrange_no_ledger(repo: Path) -> None:
    """Leave the round ledger absent."""


def _arrange_a_malformed_ledger(repo: Path) -> None:
    (repo / _ROUND_LEDGER).parent.mkdir(parents=True, exist_ok=True)
    (repo / _ROUND_LEDGER).write_text("{not json", encoding="utf-8")


def _arrange_a_ledger_with_no_rounds(repo: Path) -> None:
    _write_round_ledger(repo, reason=None, rounds=[])


def _arrange_a_ledger_a_day_and_a_minute_old(repo: Path) -> None:
    _write_round_ledger(repo, reason="round-cap", age=timedelta(hours=24, minutes=1))


_UNUSABLE_LEDGERS = pytest.mark.parametrize(
    "arrange",
    [
        pytest.param(_arrange_no_ledger, id="absent"),
        pytest.param(_arrange_a_malformed_ledger, id="malformed"),
        pytest.param(_arrange_a_ledger_with_no_rounds, id="empty-rounds"),
        pytest.param(_arrange_a_ledger_a_day_and_a_minute_old, id="24h01m-old"),
    ],
)


@_UNUSABLE_LEDGERS
def test_an_unusable_round_ledger_is_no_evidence_so_the_gate_is_written(
    repo: Path, arrange
) -> None:
    subject_hash = _dispatched(repo, _roster(repo))
    arrange(repo)

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 0, result.stdout + result.stderr
    assert (repo / _GATE).read_text().strip() == subject_hash
    assert _OTHER_CHANGESET not in result.stderr


@_UNUSABLE_LEDGERS
def test_the_escalation_flag_refuses_over_an_unusable_round_ledger(
    repo: Path, arrange
) -> None:
    _dispatched(repo, _roster(repo))
    arrange(repo)
    _leave_gate_from_earlier_review(repo)

    result = _run_gate_writer(repo, "--overall", "pass", "--escalated")

    assert result.returncode == 1
    assert "escalated" in result.stderr
    assert not (repo / _GATE).exists()


def test_a_round_ledger_under_24_hours_old_still_refuses(repo: Path) -> None:
    """An hour inside the limit, because the writer reads the real clock. The
    `last_round_outcome` tests cover the exact limit with a fixed clock."""
    _dispatched(repo, _roster(repo))
    _write_round_ledger(repo, reason="round-cap", age=timedelta(hours=23))
    _leave_gate_from_earlier_review(repo)

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 1
    assert "round cap reached" in result.stderr
    assert not (repo / _GATE).exists()


def test_a_fix_loop_unfinished_at_round_two_refuses(repo: Path) -> None:
    _dispatched(repo, _roster(repo))
    _write_round_ledger(
        repo,
        reason=None,
        rounds=[{"round": 1, "reason": None}, {"round": 2, "reason": None}],
    )
    _leave_gate_from_earlier_review(repo)

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 1
    assert "fix loop unfinished at round 2" in result.stderr
    assert _UNBLOCK in result.stderr
    assert not (repo / _GATE).exists()


def test_a_report_only_review_that_stopped_at_round_one_writes_the_gate(
    repo: Path,
) -> None:
    """A round-1 ledger with no reason is a review that never entered the fix
    loop, not an escalation."""
    subject_hash = _dispatched(repo, _roster(repo))
    _write_round_ledger(repo, reason=None, rounds=[{"round": 1, "reason": None}])

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 0, result.stdout + result.stderr
    assert (repo / _GATE).read_text().strip() == subject_hash


@pytest.mark.parametrize("failure", unimportable_module.FAILURES)
def test_a_round_ledger_that_cannot_be_read_refuses_and_leaves_no_gate_file(
    repo: Path, failure: str
) -> None:
    """When the ledger reader fails to import, whether the review escalated is
    unknown, so the writer refuses."""
    _dispatched(repo, _roster(repo))
    _leave_gate_from_earlier_review(repo)
    runner = (
        unimportable_module.prelude("finding_signature", failure)
        + "import runpy\n"
        + f"sys.argv = [{str(_SCRIPT)!r}, '--overall', 'pass']\n"
        + f"runpy.run_path({str(_SCRIPT)!r}, run_name='__main__')\n"
    )

    result = subprocess.run(
        ["python3", "-c", runner],
        cwd=str(repo),
        env=_env(),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "could not read the round ledger" in result.stderr
    assert not (repo / _GATE).exists()


def test_a_round_ledger_file_that_raises_on_read_refuses_and_leaves_no_gate_file(
    repo: Path,
) -> None:
    """The file may hold a round cap, so failing to read it is not the same as
    having no ledger. The failure is injected: file modes do not stop root."""
    _dispatched(repo, _roster(repo))
    _leave_gate_from_earlier_review(repo)
    _write_round_ledger(repo, reason="converged")
    runner = f"""
import pathlib, runpy, sys
read_text = pathlib.Path.read_text
def denied(self, *args, **kwargs):
    if self.name == {_ROUND_LEDGER.name!r}:
        raise PermissionError(13, "Permission denied")
    return read_text(self, *args, **kwargs)
pathlib.Path.read_text = denied
sys.argv = [{str(_SCRIPT)!r}, "--overall", "pass"]
runpy.run_path({str(_SCRIPT)!r}, run_name="__main__")
"""

    result = subprocess.run(
        ["python3", "-c", runner],
        cwd=str(repo),
        env=_env(),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "could not read the round ledger" in result.stderr
    assert not (repo / _GATE).exists()


def test_the_escalation_flag_refuses_a_converged_review_with_a_full_panel(
    repo: Path,
) -> None:
    """`--escalated` can only make the check stricter: a ledger that converged
    does not open the gate for it."""
    _dispatched(repo, _roster(repo))
    _write_round_ledger(repo, reason="converged")
    _leave_gate_from_earlier_review(repo)

    result = _run_gate_writer(repo, "--overall", "pass", "--escalated")

    assert result.returncode == 1
    assert "escalated" in result.stderr
    assert not (repo / _GATE).exists()


def test_the_escalation_flag_refuses_over_a_ledger_for_another_changeset(
    repo: Path,
) -> None:
    _dispatched(repo, _roster(repo))
    _write_round_ledger(repo, reason="round-cap", run_id=_OTHER_RUN_ID)
    _leave_gate_from_earlier_review(repo)

    result = _run_gate_writer(repo, "--overall", "pass", "--escalated")

    assert result.returncode == 1
    assert not (repo / _GATE).exists()


# -- The real round ledger writer and the gate writer, end to end ------------

_FINDING_SIGNATURE = (
    _PLUGIN / "skills" / "code-review" / "scripts" / "finding_signature.py"
)


def _record_round(repo: Path, round_number: int, findings: list[dict]) -> dict:
    """Run `finding_signature.py` for one round the way `/code-review` step 6a
    does: this branch's run id, the findings on stdin, the repo's ledger."""
    completed = subprocess.run(
        [
            "python3",
            str(_FINDING_SIGNATURE),
            "--round",
            str(round_number),
            "--run-id",
            _run_id(repo),
            "--state",
            str(_ROUND_LEDGER),
        ],
        input=json.dumps(findings),
        cwd=str(repo),
        env=_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout)


def _new_finding(round_number: int) -> dict:
    """A finding no earlier round reported, so the loop has more to fix."""
    topics = ["unchecked cache lookup", "leaked file handle", "stale lock", "bad retry"]
    return {
        "agent": "correctness-review",
        "file": f"src/module_{'abcd'[round_number - 1]}.js",
        "line": 10,
        "rule": f"rule-{'abcd'[round_number - 1]}",
        "severity": "error",
        "confidence": "high",
        "message": topics[round_number - 1],
    }


def test_a_fix_loop_that_reaches_the_round_cap_in_the_real_ledger_refuses_the_gate(
    repo: Path,
) -> None:
    _dispatched(repo, _roster(repo))
    _leave_gate_from_earlier_review(repo)

    outcomes = [
        _record_round(repo, number, [_new_finding(number)]) for number in range(1, 5)
    ]
    result = _run_gate_writer(repo, "--overall", "pass")

    assert [o["terminate"] for o in outcomes] == [False, False, False, True]
    assert outcomes[-1]["reason"] == "round-cap"
    assert result.returncode == 1
    assert "round cap reached at round 4" in result.stderr
    assert not (repo / _GATE).exists()


def test_a_fix_loop_whose_last_allowed_round_finds_nothing_writes_the_gate(
    repo: Path,
) -> None:
    subject_hash = _dispatched(repo, _roster(repo))

    for number in range(1, 4):
        _record_round(repo, number, [_new_finding(number)])
    last = _record_round(repo, 4, [])
    result = _run_gate_writer(repo, "--overall", "pass")

    assert last["reason"] == "converged"
    assert result.returncode == 0, result.stdout + result.stderr
    assert (repo / _GATE).read_text().strip() == subject_hash


def test_a_fix_loop_that_converges_in_the_real_ledger_writes_the_gate(
    repo: Path,
) -> None:
    subject_hash = _dispatched(repo, _roster(repo))

    outcome = _record_round(repo, 1, [])
    result = _run_gate_writer(repo, "--overall", "pass")

    assert outcome["reason"] == "converged"
    assert result.returncode == 0, result.stdout + result.stderr
    assert (repo / _GATE).read_text().strip() == subject_hash


_REVIEW_SKILL = _PLUGIN / "skills" / "code-review" / "SKILL.md"


def _doc_only_commands() -> list[str]:
    """The bash blocks `/code-review` runs for a documentation-only diff."""
    text = _REVIEW_SKILL.read_text(encoding="utf-8")
    section = text.split("**1d. Documentation-only short-circuit.**")[1]
    section = section.split("\n### ")[0]
    return re.findall(r"```bash\n(.*?)```", section, re.DOTALL)


def _run_doc_only_path(repo: Path) -> None:
    for command in _doc_only_commands():
        subprocess.run(
            ["bash", "-c", command],
            cwd=str(repo),
            env={**_env(), "CLAUDE_PLUGIN_ROOT": str(_PLUGIN)},
            check=False,
        )


def _doc_only_exemption_hashes(repo: Path) -> list[str]:
    """The content hash of each doc-only exemption event on record."""
    lines = (repo / _BOUNDARY_EVENTS).read_text(encoding="utf-8").splitlines()
    events = [json.loads(line) for line in lines]
    return [
        event["subject_hash"]
        for event in events
        if event.get("matched_rule") == "doc-only-review-exempt"
    ]


def test_an_earlier_round_cap_does_not_refuse_a_doc_only_review(
    tmp_path: Path,
) -> None:
    repo = _feature_repo(tmp_path, "docs/guide.md")
    _write_round_ledger(repo, reason="round-cap")

    _run_doc_only_path(repo)

    written = (repo / _GATE).read_text().strip() if (repo / _GATE).exists() else None
    assert written == branch_diff_gate_hash("main", cwd=repo)


def test_the_doc_only_path_does_not_clear_a_code_branchs_round_cap(
    repo: Path,
) -> None:
    """The path runs when the review's target files are documentation, even if
    the branch also holds code a full panel reviewed up to the round cap."""
    _dispatched(repo, _roster(repo))
    _write_round_ledger(repo, reason="round-cap")

    _run_doc_only_path(repo)
    later = _run_gate_writer(repo, "--overall", "pass")

    assert _doc_only_exemption_hashes(repo) == [branch_diff_gate_hash("main", cwd=repo)]
    assert "round cap reached" in later.stderr
    assert not (repo / _GATE).exists()


def test_a_forced_review_of_a_doc_only_branch_still_refuses_at_the_round_cap(
    tmp_path: Path,
) -> None:
    """No exemption event: a panel reviewed the docs, so its round cap counts."""
    repo = _feature_repo(tmp_path, "docs/guide.md")
    _dispatched(repo, _roster(repo))
    _write_round_ledger(repo, reason="round-cap")

    result = _run_gate_writer(repo, "--overall", "pass")

    assert result.returncode == 1
    assert "round cap reached" in result.stderr
    assert not (repo / _GATE).exists()
