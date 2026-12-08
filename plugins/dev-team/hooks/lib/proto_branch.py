"""proto_branch - the one definition of the prototype branch prefix.

A prototype lives on a `proto/<name>` branch that never leaves the machine.
Hooks and scripts import `PROTO_PREFIX` from here instead of repeating the
literal, and `branch_name` instead of repeating the `refs/heads/` prefix.

CLI: `proto_branch.py is-proto-destination <ref>` exits 0 when `ref` names a
prototype branch as a push destination, 1 otherwise.

Stdlib only.
"""

from __future__ import annotations

import sys

PROTO_PREFIX = "proto/"
HEADS_PREFIX = "refs/heads/"
_HEAD_PREFIXES = (HEADS_PREFIX, "heads/")


def branch_name(ref: str) -> str:
    """`ref` as a branch name: a leading `+` (force), then `refs/heads/` or
    `heads/`, dropped."""
    ref = ref.removeprefix("+")
    for head in _HEAD_PREFIXES:
        if ref.startswith(head):
            return ref.removeprefix(head)
    return ref


def is_proto_destination(ref: str) -> bool:
    """True when `ref`, read as a git push refspec, targets a prototype branch.

    Keeps the destination of `src:dst` (the source side is local and never
    leaves), and reads it as a branch name.
    """
    return branch_name(ref.rpartition(":")[2]).startswith(PROTO_PREFIX)


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] != "is-proto-destination":
        print("usage: proto_branch.py is-proto-destination <ref>", file=sys.stderr)
        return 2
    return 0 if is_proto_destination(argv[2]) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
