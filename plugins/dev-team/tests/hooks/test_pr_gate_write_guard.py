"""Unit tests for hooks/pr_gate_write_guard.py (#2619).

The hook blocks a direct write to `.claude/memory/.pr-review-passed`: it exits
2 with the reason on stderr and nothing on stdout, and exits 0 with no output
for a call it allows. Only `write_pr_review_gate.py` writes that file.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_PLUGIN = _REPO_ROOT / "plugins" / "dev-team"
_HOOK = _PLUGIN / "hooks" / "pr_gate_write_guard.py"
# Literals on purpose: the hook's own constants are not the oracle.
_GATE = ".claude/memory/.pr-review-passed"
_RULE = "gate-file-write-blocked"
_TIMEOUT_SECONDS = 120


def _run(payload: dict | str, project: Path) -> subprocess.CompletedProcess[str]:
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run(
        [sys.executable, str(_HOOK)],
        input=stdin,
        capture_output=True,
        text=True,
        cwd=project,
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)},
        check=False,
        timeout=_TIMEOUT_SECONDS,
    )


def _call(tool: str, tool_input: dict, project: Path) -> dict:
    return {
        "session_id": "s",
        "cwd": str(project),
        "tool_name": tool,
        "tool_input": tool_input,
    }


def _bash(command: str, project: Path) -> dict:
    return _call("Bash", {"command": command}, project)


def _blocked_events(project: Path) -> list[dict]:
    ledger = project / ".claude" / "metrics" / "boundary-events.jsonl"
    if not ledger.is_file():
        return []
    rows = [json.loads(line) for line in ledger.read_text().splitlines()]
    return [row for row in rows if row["hook"] == "pr_gate_write_guard"]


def _assert_blocked(done: subprocess.CompletedProcess[str]) -> None:
    assert done.returncode == 2, done.stderr
    assert done.stdout == ""
    assert "write_pr_review_gate.py" in done.stderr
    assert "--overall" in done.stderr


_BLOCKED_COMMANDS = [
    f"echo abc > {_GATE}",
    f"echo abc >> {_GATE}",
    f"tee {_GATE}",
    f"cp x {_GATE}",
    f"mv x {_GATE}",
    f"dd of={_GATE}",
    f"truncate -s 0 {_GATE}",
    f"sed -i s/a/b/ {_GATE}",
    f"python3 -c \"open('{_GATE}','w')\"",
    f"python3 -c \"open('{_GATE}','a')\"",
    f"python3 -c \"open('{_GATE}','wb')\"",
    f"python3 -c \"open('{_GATE}','x')\"",
    f"echo abc > $PWD/{_GATE}",
    f"python3 write_pr_review_gate.py --overall pass; cp x {_GATE}",
]


@pytest.mark.parametrize("command", _BLOCKED_COMMANDS)
def test_a_bash_command_that_writes_the_gate_file_is_blocked(
    command: str, tmp_path: Path
) -> None:
    _assert_blocked(_run(_bash(command, tmp_path), tmp_path))


@pytest.mark.parametrize(
    ("tool", "field"),
    [
        ("Write", "file_path"),
        ("Edit", "file_path"),
        ("NotebookEdit", "notebook_path"),
    ],
)
def test_a_file_tool_that_targets_the_gate_file_is_blocked(
    tool: str, field: str, tmp_path: Path
) -> None:
    done = _run(_call(tool, {field: _GATE}, tmp_path), tmp_path)

    _assert_blocked(done)


def test_an_absolute_path_to_the_gate_file_is_blocked(tmp_path: Path) -> None:
    done = _run(
        _call("Write", {"file_path": str(tmp_path / _GATE)}, tmp_path), tmp_path
    )

    _assert_blocked(done)


def test_a_block_is_recorded_under_the_gate_rule_without_the_path(
    tmp_path: Path,
) -> None:
    _run(_bash(f"echo abc > {_GATE}", tmp_path), tmp_path)

    events = _blocked_events(tmp_path)
    assert [(e["decision"], e["matched_rule"], e["tool"]) for e in events] == [
        ("block", _RULE, "Bash")
    ]
    assert _GATE not in json.dumps(events)


@pytest.mark.parametrize(
    "command",
    [
        f"cat {_GATE}",
        f"rm -f {_GATE}",
        "echo x > .claude/memory/other-file",
        f"echo x > {_GATE}.bak",
        (
            "python3 plugins/dev-team/skills/code-review/scripts/"
            "write_pr_review_gate.py --overall pass"
        ),
    ],
)
def test_a_read_a_delete_a_look_alike_or_the_writer_is_allowed(
    command: str, tmp_path: Path
) -> None:
    done = _run(_bash(command, tmp_path), tmp_path)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
    assert _blocked_events(tmp_path) == []


@pytest.mark.parametrize(
    "payload",
    [
        "",
        "{not json",
        json.dumps({"tool_name": "Bash", "tool_input": {}}),
        json.dumps({"tool_name": "Write", "tool_input": {"file_path": "src/a.py"}}),
    ],
    ids=["no-payload", "not-json", "no-command", "ordinary-write"],
)
def test_it_allows_a_call_it_cannot_read_or_that_does_not_touch_the_gate_file(
    payload: str, tmp_path: Path
) -> None:
    done = _run(payload, tmp_path)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


@pytest.mark.parametrize(
    "registry",
    [_PLUGIN / "settings.json", _PLUGIN / "hooks" / "hooks.json"],
    ids=["settings", "hooks-json"],
)
def test_it_is_registered_for_every_tool_that_can_write_the_gate_file(
    registry: Path,
) -> None:
    groups = json.loads(registry.read_text())["hooks"]["PreToolUse"]
    matchers = [
        set(group["matcher"].split("|"))
        for group in groups
        if any("pr_gate_write_guard.py" in hook["command"] for hook in group["hooks"])
    ]

    covered = set().union(*matchers) if matchers else set()
    assert {"Write", "Edit", "NotebookEdit", "Bash"} <= covered
