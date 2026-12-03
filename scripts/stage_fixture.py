#!/usr/bin/env python3
"""Copy an eval fixture under an opaque name and print the staged path.

A fixture's stem often reveals its verdict (`clean`, `all-criteria-met`), and the
agent under test sees the path it is given. `/agent-eval` dispatches against the
staged path this prints, never the real one. The stem stays the key everywhere
else.

Usage: stage_fixture.py <fixture-path> <staging-dir>

`<staging-dir>` must be private to the current user: one that does not exist is
created with mode 0700; an existing one must be a real directory the user owns
that no other user can write to (`mktemp -d` makes one). Run one invocation at
a time per staging dir. Only a fixture's top-level name is made opaque: keep the
stem out of file names nested inside a directory fixture.
"""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

_PACKAGE_PARENT = Path(__file__).resolve().parent / "lib"
if str(_PACKAGE_PARENT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_PARENT))

from model_effort.fixtures import stage_copy
from model_effort.session import EXIT_OK, EXIT_USAGE

PRIVATE_DIR_MODE = 0o700
GROUP_OR_OTHER_WRITE_BITS = stat.S_IWGRP | stat.S_IWOTH


def _staging_dir_problem(staging_dir: Path) -> str | None:
    """Why `staging_dir` is unsafe to stage into, or None when it is private to this user."""
    if not staging_dir.exists() and not staging_dir.is_symlink():
        return None
    if staging_dir.is_symlink() or not staging_dir.is_dir():
        return f"staging-dir must be a real directory: {staging_dir}"
    status = staging_dir.stat()
    if hasattr(os, "getuid") and status.st_uid != os.getuid():
        return f"staging-dir is not owned by you: {staging_dir}"
    if status.st_mode & GROUP_OR_OTHER_WRITE_BITS:
        return f"staging-dir is writable by other users: {staging_dir}"
    return None


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return EXIT_USAGE
    fixture_arg, staging_arg = argv
    if not fixture_arg.strip():
        print("fixture-path must not be empty", file=sys.stderr)
        return EXIT_USAGE
    if not staging_arg.strip():
        print("staging-dir must not be empty", file=sys.stderr)
        return EXIT_USAGE
    fixture = Path(fixture_arg)
    if not fixture.exists():
        print(f"no such fixture: {fixture}", file=sys.stderr)
        return EXIT_USAGE
    staging_dir = Path(staging_arg)
    problem = _staging_dir_problem(staging_dir)
    if problem:
        print(problem, file=sys.stderr)
        return EXIT_USAGE
    staging_dir.mkdir(mode=PRIVATE_DIR_MODE, parents=True, exist_ok=True)
    # Checked again: a path that was absent above may have been created by someone else since.
    problem = _staging_dir_problem(staging_dir)
    if problem:
        print(problem, file=sys.stderr)
        return EXIT_USAGE
    print(stage_copy(fixture, staging_dir))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
