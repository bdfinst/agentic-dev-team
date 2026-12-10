#!/usr/bin/env python3
"""pr_gate_write_guard — Claude Code PreToolUse hook, blocking.

Two files under `.claude/memory/` are written only by their own scripts:

- `.pr-review-passed`, the gate file `pre_pr_review.py` reads at
  `gh pr create`. Only `skills/code-review/scripts/write_pr_review_gate.py`
  writes it, because that script writes only from ledger evidence. Removing a
  stale gate with `rm` stays allowed.
- `review-round-state.json`, the round ledger the gate writer reads to refuse
  an escalated review. Only `skills/code-review/scripts/finding_signature.py`
  writes it. Deleting it is blocked too: an absent ledger counts as no
  evidence.

The hook blocks a Write/Edit/MultiEdit/NotebookEdit whose path is one of the
files, and a Bash command that names one unless the whole command is a single
plain read, the sanctioned writer script's call, or for the gate file an `rm`
(see `hooks/lib/protected_write.py` for the exact forms). A `cp` or `mv` of a
protected file, or a pipeline that reads one, blocks.

This is a lexical guard, not a sandbox: a name built at run time still gets
past it, and a session can still call `finding_signature.py --round 1` to
reset the ledger. The PR hook re-applies the dispatch-ledger and roster
checks at `gh pr create` regardless.

Contract (docs/python-hook-contract.md):
    Input : PreToolUse JSON on stdin — for a file tool, `tool_input.file_path`,
            `path` or `notebook_path`; for Bash, `tool_input.command`
    Output: on a block, the reason on stderr only (exit 2); nothing otherwise
    Exit  : 2 to block, 0 to allow. Fail-open: an uncaught crash returns 0 and
            is recorded as a `fail-open` event, like the boundary-events guard.
            Nothing is recorded when `hook_runner` itself cannot be imported.

Stdlib-only. See ADR 0014.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

_LIB_DIR = Path(__file__).resolve().parent / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

import artifact_paths  # type: ignore[import-not-found]
from boundary_events import emit_boundary_event  # type: ignore[import-not-found]
from hook_output import block  # type: ignore[import-not-found]
from protected_write import (  # type: ignore[import-not-found]
    ProtectedPath,
    artifact_locations,
    write_target_path,
)
from stdin_json import payload_string, read_stdin_json  # type: ignore[import-not-found]

try:
    from hook_runner import guarded  # type: ignore[import-not-found]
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


HOOK_NAME = "pr_gate_write_guard"
GATE_RULE_ID = "gate-file-write-blocked"
ROUND_LEDGER_RULE_ID = "round-ledger-write-blocked"
GATE_REASON = (
    "BLOCKED: .pr-review-passed is written only by the gate writer. Run: "
    'python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/'
    'write_pr_review_gate.py" --overall <pass|warn|fail>. '
    "To clear a stale gate, rm the file.\n"
)
ROUND_LEDGER_REASON = (
    f"BLOCKED: {artifact_paths.ROUND_LEDGER_FILE_NAME} is written only by "
    "finding_signature.py (/dev-team:code-review step 6a). To reset the round "
    "ledger, rerun /dev-team:code-review.\n"
)
# True when the reason names a way to lift the guard: the block then tells the
# model to ask the user.
USER_REMEDY = False

_GATE_FILE_NAME = artifact_paths.PR_REVIEW_GATE_FILE_NAME
_ROUND_LEDGER_FILE_NAME = artifact_paths.ROUND_LEDGER_FILE_NAME
_CODE_REVIEW_SCRIPTS = (
    Path(__file__).resolve().parents[1] / "skills" / "code-review" / "scripts"
)


class _Rule(NamedTuple):
    protected: ProtectedPath
    file_name: str
    rule_id: str
    reason: str


# `<name>.bak` and `<name>-old` are other files, so each name ends at a
# boundary.
_RULES = (
    _Rule(
        ProtectedPath(
            re.escape(_GATE_FILE_NAME) + r"(?![\w.-])",
            allow_delete=True,
            sanctioned_scripts=(_CODE_REVIEW_SCRIPTS / "write_pr_review_gate.py",),
        ),
        _GATE_FILE_NAME,
        GATE_RULE_ID,
        GATE_REASON,
    ),
    _Rule(
        ProtectedPath(
            re.escape(_ROUND_LEDGER_FILE_NAME) + r"(?![\w.-])",
            sanctioned_scripts=(_CODE_REVIEW_SCRIPTS / "finding_signature.py",),
        ),
        _ROUND_LEDGER_FILE_NAME,
        ROUND_LEDGER_RULE_ID,
        ROUND_LEDGER_REASON,
    ),
)


def _locations_of(rule: _Rule) -> Callable[[str], list[Path]]:
    """Where the rule's file lands under `cwd`'s repo."""
    return lambda cwd: artifact_locations("memory", rule.file_name, cwd)


def _violated_rule(tool: str, tool_input: object, cwd: str) -> _Rule | None:
    """The first rule the call breaks, or None."""
    if tool == "Bash":
        command = tool_input.get("command") if isinstance(tool_input, dict) else None
        if not isinstance(command, str):
            return None
        return next((r for r in _RULES if r.protected.bash_may_write(command)), None)
    file_path = write_target_path(tool_input)
    if not file_path:
        return None
    return next(
        (
            r
            for r in _RULES
            if r.protected.targets_path(file_path, cwd, _locations_of(r))
        ),
        None,
    )


def main() -> int:
    payload = read_stdin_json(gate=True)
    if payload is None:
        return 0
    cwd = payload_string(payload, "cwd") or "."
    tool = payload_string(payload, "tool_name") or "Write"
    rule = _violated_rule(tool, payload.get("tool_input"), cwd)
    if rule is None:
        return 0
    emit_boundary_event(
        cwd,
        HOOK_NAME,
        tool,
        "block",
        rule.rule_id,
        payload_string(payload, "session_id"),
    )
    return block(rule.reason, stdout=False, user_remedy=USER_REMEDY)


if __name__ == "__main__":
    sys.exit(guarded(main, HOOK_NAME, on_error=0))
