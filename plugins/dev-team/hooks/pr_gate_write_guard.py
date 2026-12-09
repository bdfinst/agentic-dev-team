#!/usr/bin/env python3
"""pr_gate_write_guard — Claude Code PreToolUse hook, blocking (#2619).

`.claude/memory/.pr-review-passed` is the gate file `pre_pr_review.py` reads
at `gh pr create`. Only `skills/code-review/scripts/write_pr_review_gate.py`
may write it, because that script writes only from ledger evidence. This hook
raises the cost of a session writing the file itself: a Write/Edit/NotebookEdit
whose path is the gate file, or a Bash command whose text writes to it
(redirect, `tee`, `cp`, `mv`, `dd`, `truncate`, `sed -i`, or a write-mode
Python `open()`). Reads and `rm` pass: removing a stale gate is the one thing
a session may do to the file directly.

The path and command matching is `hooks/lib/protected_write.py`, shared with
`boundary_events_write_guard.py`. It is lexical, not a sandbox: a computed
path or another interpreter can still write the file. The PR hook re-applies
the ledger checks at `gh pr create` regardless.

Contract (docs/python-hook-contract.md):
    Input : PreToolUse JSON on stdin — for Write/Edit/NotebookEdit,
            `tool_input.file_path`, `path` or `notebook_path`; for Bash,
            `tool_input.command`
    Output: on a block, the reason on stderr only (exit 2); nothing otherwise
    Exit  : 2 to block, 0 to allow; an uncaught crash re-raises (exit 1) and is
            recorded as fail-open.

Stdlib-only. See ADR 0014.
"""

from __future__ import annotations

import contextlib
import re
import sys
from pathlib import Path

_LIB_DIR = Path(__file__).resolve().parent / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

try:
    from hook_runner import guarded
except Exception:  # noqa: BLE001 - recording is optional; the hook runs without it

    def guarded(main, hook, on_error=None):
        try:
            return main()
        except Exception:
            if on_error is None:
                raise
            return on_error


import artifact_paths  # type: ignore[import-not-found]
from boundary_events import emit_boundary_event as _emit_boundary_event
from hook_output import block  # type: ignore[import-not-found]
from protected_write import ProtectedPath  # type: ignore[import-not-found]
from stdin_json import read_stdin_json  # type: ignore[import-not-found]

HOOK_NAME = "pr_gate_write_guard"
RULE_ID = "gate-file-write-blocked"
REASON = (
    "BLOCKED: .pr-review-passed is written only by the gate writer. Run: "
    'python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/'
    'write_pr_review_gate.py" --overall <pass|warn|fail>. '
    "To clear a stale gate, rm the file.\n"
)
# True when the reason names a way to lift the guard: the block then tells the
# model to ask the user.
USER_REMEDY = False

_PATH_FIELDS = ("file_path", "path", "notebook_path")
# `<name>.bak` and `<name>-old` are other files. `rm` is allowed.
_GATE = ProtectedPath(
    re.escape(artifact_paths.PR_REVIEW_GATE_FILE_NAME) + r"(?![\w.-])",
    allow_delete=True,
)


def emit_boundary_event(*args, **kwargs) -> None:
    """Local safety net (#859): a misbehaving recorder never affects this
    hook's exit code, stdout, or stderr."""
    with contextlib.suppress(Exception):
        _emit_boundary_event(*args, **kwargs)


def _gate_locations(cwd: str) -> list[Path]:
    """Where a write to the gate file lands: the file under the repo root, and
    the pre-migration legacy path `<project-root>/memory/<name>`, which
    `artifact_paths.resolve_file` moves into place on the PR hook's next read."""
    name = artifact_paths.PR_REVIEW_GATE_FILE_NAME
    gate_file = artifact_paths.resolve_file(
        "memory", name, Path(cwd) if cwd else Path.cwd(), migrate=False
    )
    return [gate_file, artifact_paths.project_root(start=cwd) / "memory" / name]


def _written_path(tool_input: object) -> str:
    """The path a Write/Edit/NotebookEdit targets, or an empty string."""
    if not isinstance(tool_input, dict):
        return ""
    for field in _PATH_FIELDS:
        value = tool_input.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def _blocks(tool: str, tool_input: object, cwd: str) -> bool:
    if tool == "Bash":
        command = tool_input.get("command") if isinstance(tool_input, dict) else None
        return isinstance(command, str) and _GATE.bash_writes(command)
    file_path = _written_path(tool_input)
    return bool(file_path) and _GATE.targets_path(file_path, cwd, _gate_locations)


def _string_field(payload: dict, key: str) -> str | None:
    value = payload.get(key)
    return value if isinstance(value, str) and value and "\0" not in value else None


def main() -> int:
    payload = read_stdin_json(gate=True)
    if payload is None:
        return 0
    cwd = _string_field(payload, "cwd") or "."
    tool = _string_field(payload, "tool_name") or "Write"
    if not _blocks(tool, payload.get("tool_input"), cwd):
        return 0
    emit_boundary_event(
        cwd, HOOK_NAME, tool, "block", RULE_ID, _string_field(payload, "session_id")
    )
    return block(REASON, stdout=False, user_remedy=USER_REMEDY)


if __name__ == "__main__":
    sys.exit(guarded(main, HOOK_NAME))
