"""proto_branch - the one definition of the prototype branch prefix.

A prototype lives on a `proto/<name>` branch that never leaves the machine.
Hooks and scripts import `PROTO_PREFIX` from here instead of repeating the
literal.

CLI: `proto_branch.py is-proto <ref>` exits 0 when `ref` names a prototype
branch as a push destination, 1 otherwise.

Stdlib only.
"""

from __future__ import annotations

import sys

PROTO_PREFIX = "proto/"
_HEAD_PREFIXES = ("refs/heads/", "heads/")


def is_proto_ref(ref: str) -> bool:
    """True when `ref`, read as a git push refspec, targets a prototype branch.

    Strips a leading `+` (force), keeps the destination of `src:dst` (the
    source side is local and never leaves), and drops `refs/heads/` or `heads/`.
    """
    destination = ref.removeprefix("+").rpartition(":")[2]
    for head in _HEAD_PREFIXES:
        if destination.startswith(head):
            destination = destination.removeprefix(head)
            break
    return destination.startswith(PROTO_PREFIX)


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] != "is-proto":
        print("usage: proto_branch.py is-proto <ref>", file=sys.stderr)
        return 2
    return 0 if is_proto_ref(argv[2]) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
