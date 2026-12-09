"""Branch-diff reader for the PR-time review gate.

Reads the branch diff once (`read_branch_diff`). Every caller reads the diff
through it with the same flags and `DIFF_CONFIG_OVERRIDES`, so the roster
`/code-review` step 3 prints and the roster the gate recomputes come from the
same bytes. Rename detection is off: a renamed file counts as its deleted
source plus its added destination, so a code file renamed to `.md` is still a
code change.

The patch is read with `--text`, so a binary file would render as its raw
bytes. A binary with a blob over `BINARY_PATCH_CAP_BYTES` on either side is
left out of the patch and listed in `BranchDiff.omitted_binaries`; it stays in
`files`, `added` and `numstat`, so the gate hash and the run id do not change.
A caller that reads the patch for a signal must treat an omission as "the
patch is incomplete".

A leaf module: it imports nothing from the roster logic. Stdlib-only.
"""

from __future__ import annotations

import os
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
#: A binary with a pre- or post-image blob larger than this many bytes is
#: left out of the patch.
BINARY_PATCH_CAP_BYTES = 1_048_576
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
#: Blob ids of both sides of every changed file, unabbreviated.
_RAW_FLAGS = ["--raw", "--no-abbrev", _NO_RENAMES]
_ABSENT_MODE = "000000"
_WORKTREE_BLOB_ID_CHARACTER = "0"


class BranchDiff(NamedTuple):
    """One branch diff, as the roster needs it: paths, added paths, the
    `--numstat` lines, the patch, and the binary files left out of the patch
    for their size."""

    files: list[str]
    added: list[str]
    numstat: str
    patch: str
    omitted_binaries: tuple[str, ...] = ()


def read_branch_diff(run_diff: Callable[..., str]) -> BranchDiff:
    """Read the branch diff through `run_diff(flags) -> stdout`, which runs
    `git diff <flags> <range>` and raises on any git failure. When a binary is
    over the size cap, the patch read also passes `pathspec=[...]` to exclude
    it, so `run_diff` must accept that keyword (`git_diff_runner`'s does)."""
    changes = _evaluate_name_status(
        run_diff(["--name-status", _NO_RENAMES]).splitlines()
    )
    numstat = run_diff(["--numstat", _NO_RENAMES])
    omitted = _oversized_binaries(run_diff, _binary_paths(numstat))
    exclusions = [f":(top,exclude,literal){path}" for path in omitted]
    patch = (
        run_diff(_PATCH_FLAGS, pathspec=exclusions)
        if exclusions
        else run_diff(_PATCH_FLAGS)
    )
    return BranchDiff(
        files=list(dict.fromkeys(f["path"] for f in changes["files"])),
        added=list(dict.fromkeys(changes["added"])),
        numstat=numstat,
        patch=patch,
        omitted_binaries=tuple(omitted),
    )


def _binary_paths(numstat: str) -> list[str]:
    """The binary files in `--numstat` output, which marks them `-\\t-`."""
    binaries = []
    for line in numstat.splitlines():
        added, _, rest = line.partition("\t")
        deleted, _, path = rest.partition("\t")
        if added == "-" and deleted == "-" and path:
            binaries.append(path)
    return list(dict.fromkeys(binaries))


def _oversized_binaries(run_diff, binaries: list[str]) -> list[str]:
    """The `binaries` with a side over `BINARY_PATCH_CAP_BYTES`. When the size
    probe fails for any reason, every binary counts as over: a smaller patch
    means more lenses, never fewer.

    The probe reads both sides' blob ids from `git diff --raw`, then their
    sizes from one `git cat-file --batch-check`. A post-image that is the
    working tree (all-zero blob id, for uncommitted targets) is measured with
    `os.lstat`. A side with mode `000000` does not exist and is 0 bytes."""
    if not binaries:
        return []
    try:
        sizes = _binary_sizes(run_diff, set(binaries))
    except (OSError, ValueError, subprocess.SubprocessError):
        return binaries
    if sizes is None:
        return binaries
    return [
        path
        for path in binaries
        if sizes.get(path, BINARY_PATCH_CAP_BYTES + 1) > BINARY_PATCH_CAP_BYTES
    ]


def _binary_sizes(run_diff, binaries: set[str]) -> dict[str, int] | None:
    """The larger side's size of each of `binaries`; `None` when the runner
    cannot measure blobs."""
    blob_sizes = getattr(run_diff, "blob_sizes", None)
    toplevel = getattr(run_diff, "toplevel", None)
    if blob_sizes is None or toplevel is None:
        return None

    blob_ids: dict[str, list[str]] = {}
    worktree_files: list[str] = []
    for line in run_diff(_RAW_FLAGS).splitlines():
        meta, _, path = line.partition("\t")
        fields = meta.lstrip(":").split()
        if path not in binaries or len(fields) < 5:
            continue
        old_mode, new_mode, old_id, new_id = fields[:4]
        for mode, blob_id in ((old_mode, old_id), (new_mode, new_id)):
            if mode == _ABSENT_MODE:
                continue
            if blob_id.strip(_WORKTREE_BLOB_ID_CHARACTER):
                blob_ids.setdefault(blob_id, []).append(path)
            else:
                worktree_files.append(path)

    sizes_by_blob = blob_sizes(list(blob_ids)) if blob_ids else {}
    if sizes_by_blob is None:
        return None
    sizes = dict.fromkeys(binaries, 0)
    for blob_id, paths in blob_ids.items():
        for path in paths:
            sizes[path] = max(sizes[path], sizes_by_blob[blob_id])
    if worktree_files:
        root = toplevel()
        if root is None:
            return None
        for path in worktree_files:
            sizes[path] = max(sizes[path], os.lstat(os.path.join(root, path)).st_size)
    return sizes


class GitDiffError(OSError):
    """A `git diff` that did not produce a diff. `argv` is the command shown
    to the user (`git diff <flags> <target>`); `completed` is git's finished
    process on a non-zero exit, or `None` when git did not launch. Formatting
    git's message is the caller's job."""

    def __init__(self, message: str, argv: list[str], completed=None) -> None:
        super().__init__(message)
        self.argv = argv
        self.completed = completed


class _GitDiffRunner:
    """`git_diff_runner`'s result: a `run_diff` for `read_branch_diff`, plus
    the two git calls its size probe needs."""

    def __init__(self, cwd, targets, timeout: float, pathspec) -> None:
        self._cwd = cwd
        self._targets = targets
        self._timeout = timeout
        self._pathspec = tuple(pathspec)

    def __call__(self, flags: list[str], pathspec=()) -> str:
        out = []
        for target in self._targets:
            argv = ["git", "diff", *flags, *([target] if target else [])]
            try:
                completed = git_safe_diff.run_safe_git_diff(
                    flags,
                    cwd=self._cwd,
                    text=True,
                    target=target,
                    timeout=self._timeout,
                    pathspec=(*self._pathspec, *pathspec),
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

    def _git(self, args: list[str], stdin: str = "") -> str | None:
        """`git <args>` stdout in the diff's directory, or `None` on any
        failure or timeout."""
        try:
            completed = subprocess.run(
                ["git", *args],
                input=stdin,
                cwd=self._cwd,
                capture_output=True,
                text=True,
                check=False,
                timeout=self._timeout,
            )
        except (OSError, subprocess.SubprocessError, ValueError):
            return None
        return completed.stdout if completed.returncode == 0 else None

    def blob_sizes(self, blob_ids: list[str]) -> dict[str, int] | None:
        """Each blob's size in bytes, from one `git cat-file --batch-check`;
        `None` when git fails or a blob is missing."""
        output = self._git(
            ["cat-file", "--batch-check"], "".join(f"{blob}\n" for blob in blob_ids)
        )
        if output is None:
            return None
        sizes: dict[str, int] = {}
        for line in output.splitlines():
            blob_id, _, rest = line.partition(" ")
            kind, _, size = rest.partition(" ")
            if kind != "blob" or not size.isdigit():
                return None
            sizes[blob_id] = int(size)
        return sizes if set(sizes) >= set(blob_ids) else None

    def toplevel(self) -> str | None:
        """The repository's top directory, where `git diff` paths start."""
        output = self._git(["rev-parse", "--show-toplevel"])
        return output.strip() if output and output.strip() else None


def git_diff_runner(
    cwd,
    targets,
    *,
    timeout: float = DIFF_TIMEOUT_SECONDS,
    pathspec=(),
) -> _GitDiffRunner:
    """A `run_diff` for `read_branch_diff`: runs `git diff <target> <flags>`
    for each of `targets` (`"<base>...HEAD"`, `"--cached"`, or `None` for
    the working tree) and joins the output. `timeout` bounds each git call;
    `pathspec` is passed to git after `--`, and a call's own `pathspec=` is
    added to it.

    Raises `GitDiffError` (an `OSError`) on a non-zero exit or a launch
    failure, and `subprocess.TimeoutExpired` past `timeout`; both carry the
    `git diff <flags> <target>` command."""
    return _GitDiffRunner(cwd, targets, timeout, pathspec)
