#!/usr/bin/env python3
"""boundary_events_write_guard.py — Claude Code PreToolUse hook (#2171).

`.claude/metrics/boundary-events.jsonl` is the plugin's boundary-level
accountability ledger (`hooks/lib/boundary_events.py`, #859) — every guard
hook's block/warn/bypass decision is recorded there, and that module's own
docstring states rows must never carry free text (command text, prompt
text, file paths, reasons), only rule IDs from closed vocabularies. A
direct `Write` or `Edit` tool call targeting that file bypasses
`emit_boundary_event()` entirely and could forge or corrupt that record
from inside the session — this hook raises the cost of that forgery the
same way `pre_tool_guard.py` raises it for other sensitive paths, by
blocking a Write/Edit whose `file_path`/`path` resolves to the ledger.

Step 1.1 of plans/2164-verdict-ledger-writer.md added the Write/Edit
path-match guard. Step 1.2 extends this same module to also inspect Bash
`tool_input.command` text for write-shaped commands (redirect, `tee`,
`sed -i`, `cp`/`mv`/`rm`/`truncate`/`dd`, or a write/append/exclusive-mode
Python `open()`) that target the ledger by filename, in any path form —
see `bash_command_writes_to_ledger()`. The write-shape patterns and the path
match live in `hooks/lib/protected_write.py`, shared with
`pr_gate_write_guard.py`. The hook is registered in `settings.json`'s existing `Write|Edit`
and `Bash` `PreToolUse` matcher groups.

Contract (docs/python-hook-contract.md):
    Input : PreToolUse JSON on stdin — for Write/Edit, `tool_input.file_path`
            or `tool_input.path`, resolved relative to `cwd` when not
            absolute; for Bash, `tool_input.command`
    Output: block message on stdout and stderr. The Write/Edit-path message names
            `emit_boundary_event()` (`hooks/lib/boundary_events.py`) as the
            remedy — a Python-only function unreachable from a shell
            command. The Bash-path message instead names the
            `hooks/lib/boundary_events.py` CLI's actual invocable shape
            (`python3 plugins/dev-team/hooks/lib/boundary_events.py --event
            <event> --subject-hash <hash> ...`, #1461) — the message
            interpolates the live `<event>` choice set from
            `boundary_events.cli_event_names()` rather than restating it
            here, so this docstring never drifts the way the message
            itself used to (review finding, #2171). `--event` is a flag
            drawn from a closed `choices` set, not a positional, and most
            events require `--subject-hash`; the CLI cannot construct an
            arbitrary row by design — a genuinely custom row still needs
            `emit_boundary_event()` called from a hook (plan-review-ux
            finding, Step 1.2, corrected by review).
    Exit  : 2 to block, 0 to allow. Fail-open on any exception (malformed
            payload, unreadable cwd, unresolvable repo root) — never raises.

Path matching is lexical only (`os.path.abspath` — `.`/`..` collapsing, no
symlink following): a symlink-escape sandbox is explicitly out of scope
(plan Step 1.1 TEST note) — this guard raises the cost of forgery, it does
not sandbox the filesystem. One narrow exception: `ProtectedPath.targets_path()`
resolves the `cwd` anchor itself via `os.path.realpath` before joining a
relative `file_path` against it (review finding — see its own docstring)
so that anchor stays symmetric with the ledger side, which
already passes through `git rev-parse --show-toplevel`'s own symlink
resolution via `artifact_paths.resolve_file()`/`project_root()`. Everything
beyond that single anchor — the rest of the joined path, and all Bash
command-text matching below — stays purely lexical, no further symlink
following.

Stdlib-only. See ADR 0014.
"""

from __future__ import annotations

import contextlib
import re
import sys
from pathlib import Path

_HOOK_DIR = Path(__file__).resolve().parent
_LIB_DIR = _HOOK_DIR / "lib"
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


import artifact_paths
from boundary_events import LOG_NAME as _LEDGER_NAME
from boundary_events import cli_event_names as _cli_event_names
from boundary_events import emit_boundary_event as _emit_boundary_event
from hook_output import block
from protected_write import ProtectedPath
from stdin_json import read_stdin_json  # type: ignore[import-not-found]

# `rm` counts as a write: the ledger is append-only from the session's side.
_LEDGER = ProtectedPath(re.escape(_LEDGER_NAME), allow_delete=False)


def emit_boundary_event(*args, **kwargs) -> None:
    """Local safety net (#859): even a misbehaving helper must never affect
    this hook's exit code, stdout, or stderr."""
    # fail-open by design
    with contextlib.suppress(Exception):
        _emit_boundary_event(*args, **kwargs)


def _extract_file_path(tool_input: object) -> str:
    """Return `tool_input.file_path`, `tool_input.path`, or empty string —
    mirrors `pre_tool_guard._extract_file_path`'s field-preference order."""
    if not isinstance(tool_input, dict):
        return ""
    file_path = tool_input.get("file_path")
    if isinstance(file_path, str) and file_path:
        return file_path
    path = tool_input.get("path")
    if isinstance(path, str) and path:
        return path
    return ""


def _ledger_locations(cwd: str) -> list[Path]:
    """The paths a write to the ledger can land on: the ledger
    `emit_boundary_event()` resolves under the repo root, and the
    pre-migration legacy path `<project-root>/metrics/boundary-events.jsonl`
    (review finding, #2171): `resolve_file(..., migrate=True)`, the default
    every `emit_boundary_event()` call uses, `shutil.move`s an untracked file
    at that legacy path into the ledger the *next* time anything emits,
    whenever the new-location file does not yet exist. Guarding only the
    new-location path would let a Write/Edit plant a forged file at the legacy
    path that a later, entirely legitimate `emit_boundary_event()` call then
    silently promotes into ledger history."""
    ledger = artifact_paths.resolve_file(
        "metrics", _LEDGER_NAME, Path(cwd) if cwd else Path.cwd(), migrate=False
    )
    legacy_ledger = artifact_paths.project_root(start=cwd) / "metrics" / _LEDGER_NAME
    return [ledger, legacy_ledger]


def targets_ledger(file_path: str, cwd: str) -> bool:
    """True when `file_path` (joined against `cwd` if not absolute) names the
    ledger or its legacy path — see `_ledger_locations`. Not a bare
    `.claude/metrics/` prefix match, so `review-verdicts.jsonl`, Slice 2's own
    store, is unaffected. The matching itself is `ProtectedPath.targets_path`."""
    return _LEDGER.targets_path(file_path, cwd, _ledger_locations)


def _extract_command(tool_input: object) -> str:
    """Return `tool_input.command`, or empty string — mirrors
    `destructive_guard._extract_command`'s field access."""
    if not isinstance(tool_input, dict):
        return ""
    command = tool_input.get("command")
    return command if isinstance(command, str) else ""


def bash_command_writes_to_ledger(command: str) -> bool:
    """True when `command` is write-shaped AND targets the ledger by
    filename, in any path form. A read-shaped command referencing the same
    filename (`cat`, `grep`, `tail`, `head`, a read-mode `open()`) never
    matches, so it is allowed without a separate read-allowlist check.
    Heuristic, not a sandbox — see `ProtectedPath.bash_writes` (#2171's Out
    of Scope)."""
    return _LEDGER.bash_writes(command)


def _block_and_record(
    cwd: str,
    tool: str,
    session_id: str | None,
    blocked_message: str,
    remedy_message: str,
) -> int:
    """Shared block sequence for both `main()` branches: record the guard's
    own decision (every sibling guard does — see the module docstring),
    write the block explanation, and return the block exit code."""
    emit_boundary_event(
        cwd,
        "boundary_events_write_guard",
        tool,
        "block",
        "ledger-write-blocked",
        session_id,
    )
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
    command = _extract_command(payload.get("tool_input"))
    if not bash_command_writes_to_ledger(command):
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


def _handle_write_edit_tool(
    payload: dict, cwd: str, tool: str, session_id: str | None
) -> int:
    file_path = _extract_file_path(payload.get("tool_input"))
    if not file_path:
        return 0

    if not targets_ledger(file_path, cwd):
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

    raw_cwd = payload.get("cwd")
    cwd = (
        raw_cwd if isinstance(raw_cwd, str) and raw_cwd and "\0" not in raw_cwd else "."
    )
    raw_tool = payload.get("tool_name")
    tool = raw_tool if isinstance(raw_tool, str) and raw_tool else "Write"
    raw_session_id = payload.get("session_id")
    session_id = raw_session_id if isinstance(raw_session_id, str) else None

    if tool == "Bash":
        return _handle_bash_tool(payload, cwd, session_id)

    return _handle_write_edit_tool(payload, cwd, tool, session_id)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(guarded(main, "boundary_events_write_guard", on_error=0))
