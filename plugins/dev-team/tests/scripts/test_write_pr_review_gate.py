"""Tests for skills/code-review/scripts/write_pr_review_gate.py.

The script, not the orchestrating model, decides whether to write
`.claude/memory/.pr-review-passed`. It writes the branch-diff hash only when
the ledger evidence the PR hook checks passes and the review's own outcome
is a pass.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_PLUGIN = _REPO_ROOT / "plugins" / "dev-team"
_SCRIPT = _PLUGIN / "skills" / "code-review" / "scripts" / "write_pr_review_gate.py"
_HOOK = _PLUGIN / "hooks" / "pre_pr_review.py"
_SELECT_LENSES = _PLUGIN / "scripts" / "select_lenses.py"

for _lib in (_PLUGIN / "tests" / "lib", _PLUGIN / "hooks" / "lib"):
    if str(_lib) not in sys.path:
        sys.path.insert(0, str(_lib))

from hermetic import hermetic_git_env  # type: ignore[import-not-found]
from review_gate_hash import (  # type: ignore[import-not-found]
    branch_diff_gate_hash,
)

_GATE = Path(".claude") / "memory" / ".pr-review-passed"
_LEDGER = Path(".claude") / "metrics" / "boundary-events.jsonl"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """`main` with one commit, then `feature` adding `a.ts`."""
    env = hermetic_git_env(home=tmp_path)

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, env=env, check=True)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (tmp_path / "base.txt").write_text("base\n")
    git("add", "base.txt")
    git("commit", "-q", "-m", "initial")
    git("checkout", "-q", "-b", "feature")
    (tmp_path / "a.ts").write_text("v1\n")
    git("add", "a.ts")
    git("commit", "-q", "-m", "feature work")
    return tmp_path


def _roster(repo: Path) -> list[str]:
    completed = subprocess.run(
        ["python3", str(_SELECT_LENSES), "--files", "a.ts", "--added", "a.ts"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout)["lenses"]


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


def _write_gate(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["python3", str(_SCRIPT), *args],
        cwd=str(repo),
        env=_env(),
        capture_output=True,
        text=True,
        check=False,
    )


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

    result = _write_gate(repo, "--overall", overall)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (repo / _GATE).read_text().strip() == subject_hash
    assert _pr_create(repo).returncode == 0


def test_a_partial_panel_is_refused_naming_the_missing_lens(repo: Path) -> None:
    roster = _roster(repo)
    _dispatched(repo, roster[:-1])

    result = _write_gate(repo, "--overall", "pass")

    assert result.returncode == 1
    assert roster[-1] in result.stderr
    assert not (repo / _GATE).exists()


def test_a_dispatch_failure_on_record_is_refused(repo: Path) -> None:
    roster = _roster(repo)
    _dispatched(repo, roster)
    _ledger(repo, [("code-review", "dispatch-failure", roster[0])])

    result = _write_gate(repo, "--overall", "pass")

    assert result.returncode == 1
    assert not (repo / _GATE).exists()


@pytest.mark.parametrize(
    "args",
    [["--overall", "fail"], ["--overall", "warn", "--escalated"]],
    ids=["overall-fail", "escalated-warn"],
)
def test_a_failing_or_escalated_review_is_refused(repo: Path, args: list[str]) -> None:
    _dispatched(repo, _roster(repo))

    result = _write_gate(repo, *args)

    assert result.returncode == 1
    assert not (repo / _GATE).exists()


def test_a_refusal_removes_a_gate_file_left_by_an_earlier_review(repo: Path) -> None:
    subject_hash = _dispatched(repo, _roster(repo)[:1])
    (repo / _GATE).parent.mkdir(parents=True, exist_ok=True)
    (repo / _GATE).write_text(subject_hash + "\n")

    result = _write_gate(repo, "--overall", "pass")

    assert result.returncode == 1
    assert not (repo / _GATE).exists()
