#!/usr/bin/env python3
"""proto_push_guard — Claude Code PreToolUse hook, blocking.

Scaffolded by /hook-add. It signals a block with exit 2 and gives the model the
reason on stderr, through `block`. (On PostToolUse the call has already run.) Replace the placeholder condition in
`_blocks` and the placeholder reason. When the reason changes, change the
`message` of its block case in `hook_cases.REGISTRY` and the constant in the
hook's unit test.

Contract (docs/python-hook-contract.md):
    Input : PreToolUse JSON on stdin
    Output: on a block, the reason on stderr only (exit 2); nothing otherwise
    Exit  : 2 to block, 0 to allow; an uncaught crash re-raises (exit 1) and is
            recorded as fail-open.
"""

from __future__ import annotations

import json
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


from hook_output import block  # type: ignore[import-not-found]
from stdin_json import read_stdin_json  # type: ignore[import-not-found]

REASON = (
    "[BLOCK] proto_push_guard: placeholder block. Replace it with the real reason.\n"
)
# True when the reason names a way to lift the guard: the block then tells the
# model to ask the user.
USER_REMEDY = False
_MARKER = "proto_push_guard_placeholder"


def _blocks(payload: dict) -> bool:
    """Placeholder condition: the call mentions the marker. Replace it."""
    return _MARKER in json.dumps(payload.get("tool_input") or {})


def main() -> int:
    payload = read_stdin_json(gate=True)
    if payload is None or not _blocks(payload):
        return 0
    return block(REASON, stdout=False, user_remedy=USER_REMEDY)


if __name__ == "__main__":
    sys.exit(guarded(main, "proto_push_guard"))
