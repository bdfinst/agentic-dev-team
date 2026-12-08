#!/usr/bin/env python3
"""Decide how /code-review brings a branch up to date with origin/<default>.

``decide`` is pure: it maps a snapshot of branch state to one action and runs
no git. The caller (the skill) maps its flags to ``skip_reason`` and
``since_ref``, so this module holds no flag vocabulary. Actions:
``skip | stop-dirty | in-progress | stale-state | rebase | merge``.

A local-only branch is rebased; a published branch (upstream, ``origin/<branch>``,
open PR, or a PR lookup that errored) gets the base merged in, so nothing is
ever force-pushed. No push or stash is ever requested.

``start`` runs the update: it fetches (with a timeout and git's own terminal
prompts disabled), refuses with
``error`` if the branch or HEAD changed meanwhile, then rebases or merges, recording the
branch, pre-update SHA and (once clean) post-update SHA in an update record. Results:
``rebased | merged | up-to-date | conflict | error | fetch-failed``, or a
non-update decision passed through untouched.

``continue_update`` finishes a resolved rebase or merge (or reports the next
conflicting commit), ``finish`` drops the record once the caller verified
the result, and ``abort`` restores the pre-update commit: native abort while a
rebase or merge is in progress, ``reset --hard`` for a completed update whose
record still matches the branch and HEAD.``continue_update`` and ``abort`` act on the record only when it names
the current branch, and ``abort`` never resets the default branch. ``finish``
discards whatever record there is, of any branch, and refuses only while an
update is in progress. Results: ``rebased |
merged | conflict | unresolved | error | nothing-to-continue``, ``finished |
in-progress | nothing-to-finish``, ``aborted | stale-state | nothing-to-abort``.

``resolve_since`` maps ``--since main`` to ``origin/<default>`` so a listing never
uses a stale local branch; the ``resolve-since`` subcommand prints that ref.

``probe`` is the I/O boundary: it reads that snapshot from git and ``gh``;
``gh`` is asked only when an open pull request could change the answer.
Every command is an argv list, never a shell string. The default base comes
only from ``review_gate_hash.default_base_ref()``, so the update base and the
review gate base cannot disagree.

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass

from sync_base_decide import (
    BranchState,
    Decision,
    SyncRecord,
    SyncResult,
    decide,
    resolve_since,
)
from sync_base_probe import probe, probe_and_decide
from sync_base_undo import abort, finish
from sync_base_update import continue_update, start

__all__ = [
    "COMMANDS",
    "BranchState",
    "Decision",
    "ResolvedSince",
    "SyncRecord",
    "SyncResult",
    "abort",
    "continue_update",
    "decide",
    "finish",
    "main",
    "probe",
    "resolve_since",
    "start",
]


@dataclass(frozen=True)
class ResolvedSince:
    """The ref a ``--since`` listing diffs against; None when none was given."""

    since: str | None


@dataclass(frozen=True)
class Command:
    """One subcommand: its help text, whether it takes the decision flags, and
    how it runs. A new subcommand is one entry in ``COMMANDS``."""

    help: str
    run: Callable[[argparse.Namespace], Decision | ResolvedSince]
    takes_decision_flags: bool = False


COMMANDS: dict[str, Command] = {
    "decide": Command(
        "print the update action for the current branch as JSON",
        lambda args: probe_and_decide(None, args.skip_reason, args.since)[1],
        takes_decision_flags=True,
    ),
    "start": Command(
        "update the branch from origin/<default> and print the result as JSON",
        lambda args: start(None, args.skip_reason, args.since),
        takes_decision_flags=True,
    ),
    "resolve-since": Command(
        "print the ref a --since listing must diff against as JSON (uses --since)",
        lambda args: ResolvedSince(resolve_since(probe(look_up_pr=False), args.since)),
        takes_decision_flags=True,
    ),
    "continue": Command(
        "finish a resolved rebase or merge and print the result as JSON",
        lambda args: continue_update(),
    ),
    "finish": Command(
        "drop the update record after the update was verified",
        lambda args: finish(),
    ),
    "abort": Command(
        "restore the pre-update branch and print the result as JSON",
        lambda args: abort(),
    ),
}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, command in COMMANDS.items():
        subparser = commands.add_parser(name, help=command.help)
        if command.takes_decision_flags:
            subparser.add_argument("--skip-reason", default=None)
            subparser.add_argument("--since", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    outcome = COMMANDS[args.command].run(args)
    print(json.dumps(dataclasses.asdict(outcome)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
