"""Branch-diff reader for the PR-time review gate.

Reads the branch diff once (`read_branch_diff`). Every caller reads the diff
through it with the same flags and `DIFF_CONFIG_OVERRIDES`, so the roster
`/code-review` step 3 prints and the roster the gate recomputes come from the
same bytes. Rename detection is off: a renamed file counts as its deleted
source plus its added destination, so a code file renamed to `.md` is still a
code change.

A leaf module: it imports nothing from the roster logic. Stdlib-only.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from typing import NamedTuple

import git_safe_diff
from name_status import evaluate as _evaluate_name_status

#: Git settings every roster read pins: paths arrive unquoted, so a
#: non-ASCII path still matches its lens globs.
DIFF_CONFIG_OVERRIDES = ("core.quotePath=false",)
#: Seconds one roster `git diff` may run before the read fails (closed).
DIFF_TIMEOUT_SECONDS = 60
#: Shared by every read: no rename pairs (see module docstring).
_NO_RENAMES = "--no-renames"
#: The patch is rendered the same way on every checkout: no external diff
#: driver, textconv filter, `-diff` attribute or `diff.context` setting can
#: hide the hunks the diff-signal gate reads.
_PATCH_FLAGS = [
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--text",
    "--unified=3",
    _NO_RENAMES,
]


class BranchDiff(NamedTuple):
    """One branch diff, as the roster needs it: paths, added paths, the
    `--numstat` lines, and the patch."""

    files: list[str]
    added: list[str]
    numstat: str
    patch: str


def read_branch_diff(run_diff: Callable[[list[str]], str]) -> BranchDiff:
    """Read the branch diff through `run_diff(flags) -> stdout`, which runs
    `git diff <flags> <range>` and raises on any git failure."""
    changes = _evaluate_name_status(
        run_diff(["--name-status", _NO_RENAMES]).splitlines()
    )
    return BranchDiff(
        files=list(dict.fromkeys(f["path"] for f in changes["files"])),
        added=list(dict.fromkeys(changes["added"])),
        numstat=run_diff(["--numstat", _NO_RENAMES]),
        patch=run_diff(_PATCH_FLAGS),
    )


class GitDiffError(OSError):
    """A `git diff` that did not produce a diff. `argv` is the command shown
    to the user (`git diff <flags> <target>`); `completed` is git's finished
    process on a non-zero exit, or `None` when git did not launch. Formatting
    git's message is the caller's job."""

    def __init__(self, message: str, argv: list[str], completed=None) -> None:
        super().__init__(message)
        self.argv = argv
        self.completed = completed


def git_diff_runner(
    cwd,
    targets,
    *,
    timeout: float = DIFF_TIMEOUT_SECONDS,
    pathspec=(),
) -> Callable[[list[str]], str]:
    """A `run_diff` for `read_branch_diff`: runs `git diff <target> <flags>`
    for each of `targets` (`"<base>...HEAD"`, `"--cached"`, or `None` for
    the working tree) and joins the output. `timeout` bounds each git call;
    `pathspec` is passed to git after `--`.

    Raises `GitDiffError` (an `OSError`) on a non-zero exit or a launch
    failure, and `subprocess.TimeoutExpired` past `timeout`; both carry the
    `git diff <flags> <target>` command."""

    def run_diff(flags: list[str]) -> str:
        out = []
        for target in targets:
            argv = ["git", "diff", *flags, *([target] if target else [])]
            try:
                completed = git_safe_diff.run_safe_git_diff(
                    flags,
                    cwd=cwd,
                    text=True,
                    target=target,
                    timeout=timeout,
                    pathspec=pathspec,
                    config_overrides=DIFF_CONFIG_OVERRIDES,
                )
            except subprocess.TimeoutExpired as failure:
                raise subprocess.TimeoutExpired(argv, failure.timeout) from failure
            except OSError as failure:
                raise GitDiffError(str(failure), argv) from failure
            if completed.returncode != 0:
                raise GitDiffError(
                    f"git diff {' '.join(flags)} failed", argv, completed
                )
            out.append(completed.stdout)
        return "".join(out)

    return run_diff
