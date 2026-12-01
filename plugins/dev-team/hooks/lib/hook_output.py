"""hook_output — the one writer of an exit-2 block reason.

On exit 2 Claude Code gives the model stderr as the reason for the block, so
every blocking hook writes its message there through `block()`.
`stryker_xunit_shim_guard` also keeps a local fallback `block()` for when
this module cannot be imported.
Source: https://code.claude.com/docs/en/hooks.md

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence

BLOCK_EXIT_CODE = 2
_USER_REMEDY_LINE = "Ask the user. Do not lift this guard yourself."


def block(
    lines: Sequence[str] | str, stdout: bool = True, user_remedy: bool = False
) -> int:
    """Write the block message to stderr, and to stdout when `stdout`, then
    return the blocking exit code.

    A sequence is written one line per item. A single string is an already
    formatted message and is written verbatim. `user_remedy` marks a message
    that names a way to lift the guard: stderr then ends by telling the model
    to ask the user. Write errors propagate to the caller.
    """
    message = (
        lines if isinstance(lines, str) else "".join(f"{line}\n" for line in lines)
    )
    reason = message
    if user_remedy:
        separator = "" if message.endswith("\n") else "\n"
        reason = f"{message}{separator}{_USER_REMEDY_LINE}\n"
    sys.stderr.write(reason)
    if stdout:
        sys.stdout.write(message)
    return BLOCK_EXIT_CODE
