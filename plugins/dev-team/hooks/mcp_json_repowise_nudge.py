#!/usr/bin/env python3
"""mcp_json_repowise_nudge — Claude Code SessionStart hook (#1747).

`project-init/SKILL.md`'s `.mcp.json` standing check can only relocate a
stale, git-tracked `repowise` entry when someone actually runs
`/project-init` (or `/setup`). For an already-initialized project, nobody
is prompted to do that — the entry sits untouched indefinitely. This hook
is that proactive nudge, mirroring `pending_review_notify.py`'s /
`repo_review_nudge.py`'s shape: read a small state signal, print a one-line
stdout notice, fail-open, stdlib-only.

Shares its detection predicate — `hooks/lib/mcp_json_repowise.py::detect()`
— with the standing check itself (invoked from skill markdown via that
module's own CLI), so the two can never disagree on what counts as "needs
fixing" (#1747's single-commit requirement: this hook is meaningless
without that module's `relocate()` existing, so the two ship together).

Nudges every session until the condition clears (no snooze/debounce) — same
posture as the existing pending-review-queue and repo-review nudges.

Contract (docs/python-hook-contract.md):
    Input : SessionStart JSON on stdin (hook_event_name, cwd, model, ...).
    Output: notification text on stdout. Exit 0 always.
    Posture: fail-open — a buggy notifier must never block a session; this
        hook only ever suggests, it never gates.

Stdlib-only.
"""

from __future__ import annotations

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


from stdin_json import read_stdin_json, resolve_cwd  # type: ignore[import-not-found]

try:
    from mcp_json_repowise import detect  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover

    def detect(cwd):  # type: ignore[misc]
        return None


_NUDGE_MESSAGE = (
    "⚠️ .mcp.json is git-tracked and registers repowise with a "
    "machine-specific path (breaks for every other clone/teammate) — run "
    "/project-init (or /setup) to relocate it to local scope\n"
)


def main() -> int:
    payload = read_stdin_json()
    if payload is None:
        return 0
    cwd = resolve_cwd(payload)

    if detect(Path(cwd)) is None:
        return 0

    sys.stdout.write(_NUDGE_MESSAGE)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(guarded(main, "mcp_json_repowise_nudge", on_error=0))
