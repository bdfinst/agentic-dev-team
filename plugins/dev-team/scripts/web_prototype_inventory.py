#!/usr/bin/env python3
"""web_prototype_inventory.py — a deterministic inventory of what a prototype built.

Reads `<base>...HEAD` in a git repository and prints one JSON object: how many
files and lines the prototype changed, and which of those files the inventory
could not classify. For a recognised stack the report also lists routes,
screens, flows, components, entities, clusters, and the scope check; those
arrive with the framework detectors.

Exit 0 on success, exit 2 on a git or I/O error (message on stderr, nothing on
stdout). Stdlib only (ADR 0014/0015).

Library: `build_report(changed, reader)` is pure over its inputs; only `main`
and `GitReader` touch git.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from typing import Protocol

EXIT_OK = 0
EXIT_ERROR = 2


@dataclass(frozen=True)
class ChangedFile:
    path: str
    added: int
    deleted: int


class Reader(Protocol):
    """Read access to the prototype's files at HEAD."""

    def read(self, path: str) -> str | None: ...


@dataclass
class Report:
    base: str
    files_changed: int = 0
    loc_added: int = 0
    loc_deleted: int = 0
    loc_delta: int = 0
    stack: list[str] = field(default_factory=list)
    unclassified: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def build_report(base: str, changed: list[ChangedFile], reader: Reader) -> Report:
    """Summarise `changed`. Pure: every file read goes through `reader`."""
    added = sum(c.added for c in changed)
    deleted = sum(c.deleted for c in changed)
    return Report(
        base=base,
        files_changed=len(changed),
        loc_added=added,
        loc_deleted=deleted,
        loc_delta=added - deleted,
        unclassified=sorted(c.path for c in changed),
    )


class GitError(Exception):
    """A git command failed; the message is git's own stderr."""


class GitReader:
    """`Reader` over a git repository, plus the git calls the CLI needs."""

    def __init__(self, repo: str) -> None:
        self._repo = repo

    def _git(self, *args: str) -> str:
        try:
            result = subprocess.run(
                ["git", "-C", self._repo, "-c", "core.quotepath=off", *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except OSError as exc:
            raise GitError(str(exc)) from exc
        if result.returncode != 0:
            raise GitError(result.stderr.strip() or f"git {args[0]} failed")
        return result.stdout

    def default_base(self) -> str:
        """The local default branch: `main`, else `master`."""
        for name in ("main", "master"):
            try:
                self._git("rev-parse", "--verify", "--quiet", f"refs/heads/{name}")
            except GitError:
                continue
            return name
        raise GitError("no local default branch: neither main nor master exists")

    def changed(self, base: str) -> list[ChangedFile]:
        out = self._git("diff", "--numstat", "--no-renames", "-z", f"{base}...HEAD")
        changed = []
        for record in filter(None, out.split("\0")):
            added, deleted, path = record.split("\t", 2)
            # Binary files report "-" for both counts.
            changed.append(
                ChangedFile(
                    path,
                    int(added) if added.isdigit() else 0,
                    int(deleted) if deleted.isdigit() else 0,
                )
            )
        return changed

    def read(self, path: str) -> str | None:
        try:
            return self._git("show", f"HEAD:{path}")
        except GitError:
            return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--repo", default=".", help="repository to inspect (default: .)"
    )
    parser.add_argument("--base", help="base ref (default: the local main or master)")
    args = parser.parse_args(argv)

    reader = GitReader(args.repo)
    try:
        base = args.base or reader.default_base()
        report = build_report(base, reader.changed(base), reader)
    except GitError as exc:
        print(f"web_prototype_inventory: {exc}", file=sys.stderr)
        return EXIT_ERROR
    print(json.dumps(report.to_dict(), indent=2))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
