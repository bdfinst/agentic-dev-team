"""Unit tests for hooks/proto_push_guard.py, scaffolded by /hook-add.

The hook is blocking: it exits 2 with the reason on stderr and nothing on
stdout, and exits 0 with no output for a call it allows. An uncaught crash
re-raises (exit 1) and is recorded as fail-open. Replace these tests with ones
for the real condition.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_HOOK = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "proto_push_guard.py"
# Literal on purpose: the hook's own constants are not the oracle.
_STDERR = (
    "[BLOCK] proto_push_guard: placeholder block. Replace it with the real reason.\n"
)
_MARKER = "proto_push_guard_placeholder"
_TIMEOUT_SECONDS = 120


def _run(stdin: str, project: Path) -> subprocess.CompletedProcess[str]:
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


def _payload(tool_input: dict, project: Path) -> str:
    return json.dumps(
        {
            "session_id": "s",
            "cwd": str(project),
            "tool_name": "X",
            "tool_input": tool_input,
        }
    )


@pytest.mark.parametrize("stdin", ["", "{not json"], ids=["no-payload", "not-json"])
def test_it_allows_the_call_silently_without_a_usable_payload(
    stdin: str, tmp_path: Path
) -> None:
    done = _run(stdin, tmp_path)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_it_allows_a_call_that_does_not_trigger_it(tmp_path: Path) -> None:
    done = _run(_payload({"command": "ls"}, tmp_path), tmp_path)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_it_blocks_with_the_reason_on_stderr_only(tmp_path: Path) -> None:
    done = _run(_payload({"command": _MARKER}, tmp_path), tmp_path)

    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr == _STDERR
