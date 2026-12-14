#!/usr/bin/env python3
"""boundary_events_write_guard.py — Claude Code PreToolUse hook.

`.claude/metrics/boundary-events.jsonl` is the plugin's boundary-level
accountability ledger (`hooks/lib/boundary_events.py`): every guard hook's
block/warn/bypass decision is recorded there, and rows carry only rule IDs from
closed vocabularies, never free text. A direct Write/Edit or Bash
write to that file bypasses `emit_boundary_event()` and could forge or corrupt
the record from inside the session. This hook blocks a file-tool call whose
path resolves to the ledger (or its pre-migration legacy path), and a Bash
command that may write to it. The ledger is append-only from the session's
side, so `rm` counts as a write.

The path match and the Bash write check live in `hooks/lib/protected_write.py`,
shared with `pr_gate_write_guard.py`; see it for what "may write" means. A Bash
command that names the ledger is allowed only as one plain read, so a pipeline
or a copy of it blocks. No script is sanctioned to write it from Bash.

Contract (docs/python-hook-contract.md):
    Input : PreToolUse JSON on stdin — for a file tool, `tool_input.file_path`,
            `path` or `notebook_path`; for Bash, `tool_input.command`
    Output: block message on stdout and stderr. The file-tool message names
            `emit_boundary_event()` as the remedy. The Bash message names the
            `hooks/lib/boundary_events.py` CLI instead, since the function is
            unreachable from a shell; it interpolates the live `--event`
            choices from `boundary_events.cli_event_names()`. The CLI cannot
            construct an arbitrary row by design.
    Exit  : 2 to block, 0 to allow. Fail-open: an uncaught crash returns 0 and
            is recorded as a `fail-open` event, like `pr_gate_write_guard.py`.
            Nothing is recorded when `hook_runner` itself cannot be imported.

Stdlib-only. See ADR 0014.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_LIB_DIR = Path(__file__).resolve().parent / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

from boundary_events import LOG_NAME as _LEDGER_NAME
from boundary_events import cli_event_names as _cli_event_names
from boundary_events import emit_boundary_event
from hook_output import block
from protected_write import ProtectedPath, artifact_locations, write_target_path
from stdin_json import payload_string, read_stdin_json  # type: ignore[import-not-found]

try:
    from hook_runner import guarded
except Exception:  # noqa: BLE001 - recording is optional; the hook runs without it

    def guarded(main, hook, on_error=None):
        """`hook_runner.guarded`'s stand-in: run `main()`, and return `on_error`
        (or re-raise when it is None) when it raises."""
        try:
            return main()
        except Exception:
            if on_error is None:
                raise
            return on_error


HOOK_NAME = "boundary_events_write_guard"
RULE_ID = "ledger-write-blocked"
# `rm` counts as a write: the ledger is append-only from the session's side.
_LEDGER = ProtectedPath(re.escape(_LEDGER_NAME), allow_delete=False)


def _ledger_locations(cwd: str) -> list[Path]:
    """The ledger under the repo root, and its pre-migration legacy path."""
    return artifact_locations("metrics", _LEDGER_NAME, cwd)


def targets_ledger(file_path: str, cwd: str) -> bool:
    """True when `file_path` (joined against `cwd` if not absolute) names the
    ledger or its legacy path. Not a bare `.claude/metrics/` prefix match, so
    `review-verdicts.jsonl` is unaffected."""
    return _LEDGER.targets_path(file_path, cwd, _ledger_locations)


def bash_command_may_write_to_ledger(command: str) -> bool:
    """True when `command` may write the ledger; see `ProtectedPath.bash_may_write`.
    A single plain read that names it (`cat`, `tail`, `grep`) is allowed."""
    return _LEDGER.bash_may_write(command)


def _block_and_record(
    cwd: str,
    tool: str,
    session_id: str | None,
    blocked_message: str,
    remedy_message: str,
) -> int:
    """Record the guard's own decision, write the block explanation, and
    return the block exit code."""
    emit_boundary_event(cwd, HOOK_NAME, tool, "block", RULE_ID, session_id)
    return block(
        (
            blocked_message,
            (
                "This file is the boundary-events accountability ledger (#859) — "
                "it is append-only from the session's perspective."
            ),
            remedy_message,
        )
    )


def _handle_bash_tool(payload: dict, cwd: str, session_id: str | None) -> int:
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str) or not bash_command_may_write_to_ledger(command):
        return 0

    events = "|".join(_cli_event_names())
    return _block_and_record(
        cwd,
        "Bash",
        session_id,
        f"BLOCKED: This Bash command writes to '.claude/metrics/{_LEDGER_NAME}', "
        "which is not allowed.",
        "Use 'python3 plugins/dev-team/hooks/lib/boundary_events.py "
        f"--event <{events}> "
        "--subject-hash <hash> ...' instead of writing to it from Bash — "
        "an arbitrary row isn't CLI-constructible by design (that CLI only "
        "accepts a closed --event vocabulary); this exact row needs a "
        "Python-side hook change instead.",
    )


def _handle_file_tool(
    payload: dict, cwd: str, tool: str, session_id: str | None
) -> int:
    file_path = write_target_path(payload.get("tool_input"))
    if not file_path or not targets_ledger(file_path, cwd):
        return 0

    return _block_and_record(
        cwd,
        tool,
        session_id,
        f"BLOCKED: Direct write to '{file_path}' is not allowed.",
        "Use emit_boundary_event() in plugins/dev-team/hooks/lib/boundary_events.py "
        "instead of writing to it directly.",
    )


def main() -> int:
    payload = read_stdin_json(gate=True)
    if payload is None:
        return 0

    cwd = payload_string(payload, "cwd") or "."
    tool = payload_string(payload, "tool_name") or "Write"
    session_id = payload_string(payload, "session_id")

    if tool == "Bash":
        return _handle_bash_tool(payload, cwd, session_id)
    return _handle_file_tool(payload, cwd, tool, session_id)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(guarded(main, HOOK_NAME, on_error=0))
