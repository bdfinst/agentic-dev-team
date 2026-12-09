"""Branch-diff reader for the PR-time review gate.

Reads the branch diff once (`read_branch_diff`). Every caller reads the diff
through it with the same flags and `DIFF_CONFIG_OVERRIDES`, so the roster
`/code-review` step 3 prints and the roster the gate recomputes come from the
same bytes. Rename detection is off: a renamed file counts as its deleted
source plus its added destination, so a code file renamed to `.md` is still a
code change.

The patch is read with `--text`, so a binary file would render as its raw
bytes. A binary with a blob over `BINARY_PATCH_CAP_BYTES` on either side, or
one that would take the binaries read so far past `BINARY_PATCH_TOTAL_BYTES`,
is left out of the patch and listed in `BranchDiff.omitted_binaries`; it stays in
`files`, `added` and `numstat`, so the gate hash and the run id do not change.
A caller that reads the patch for a signal must treat an omission as "the
patch is incomplete".

A leaf module: it imports nothing from the roster logic. Stdlib-only.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Sequence
from typing import NamedTuple, Protocol, runtime_checkable

import artifact_paths
import git_safe_diff
from name_status import evaluate_z as _evaluate_name_status_z

#: Git settings every roster read pins: paths arrive unquoted, so a
#: non-ASCII path still matches its lens globs.
DIFF_CONFIG_OVERRIDES = ("core.quotePath=false",)
#: Seconds one roster `git diff` may run before the read fails (closed).
DIFF_TIMEOUT_SECONDS = 60
BYTES_PER_MIB = 1_048_576
#: A binary with a pre- or post-image blob larger than this many bytes is
#: left out of the patch.
BINARY_PATCH_CAP_BYTES = BYTES_PER_MIB
#: Binaries are read into the patch in path order until their sizes (each
#: counted as its larger side) add up to this many bytes; one that would pass
#: it is left out too.
BINARY_PATCH_TOTAL_BYTES = 8 * BYTES_PER_MIB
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
_RAW_FLAGS = ["--raw", "-z", "--no-abbrev", _NO_RENAMES]
#: Every list read is NUL-separated: `core.quotePath=false` still C-quotes a
#: path with a `"`, a backslash or a tab, and a quoted name matches no file.
_NAME_STATUS_FLAGS = ["--name-status", "-z", _NO_RENAMES]
_NUMSTAT_FLAGS = ["--numstat", "-z", _NO_RENAMES]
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


@runtime_checkable
class DiffRunner(Protocol):
    """What `read_branch_diff` reads a diff through: `git diff <flags> <range>`
    as a callable that raises on any git failure, plus the two git calls the
    binary size probe needs."""

    def __call__(self, flags: list[str], pathspec: Sequence[str] = ()) -> str: ...

    def blob_sizes(self, blob_ids: list[str]) -> dict[str, int] | None: ...

    def toplevel(self) -> str | None: ...


class _UnmeasuredRunner:
    """A plain `run_diff(flags) -> stdout` callable as a `DiffRunner` that
    cannot measure blobs, so every binary in its diff is left out."""

    def __init__(self, run_diff: Callable[..., str]) -> None:
        self._run_diff = run_diff

    def __call__(self, flags: list[str], pathspec: Sequence[str] = ()) -> str:
        return (
            self._run_diff(flags, pathspec=pathspec)
            if pathspec
            else self._run_diff(flags)
        )

    def blob_sizes(self, blob_ids: list[str]) -> dict[str, int] | None:
        return None

    def toplevel(self) -> str | None:
        return None


def read_branch_diff(run_diff: DiffRunner | Callable[..., str]) -> BranchDiff:
    """Read the branch diff through `run_diff`, a `DiffRunner` (`git_diff_runner`
    builds one) or a plain `run_diff(flags) -> stdout` callable. A plain callable
    cannot measure blobs, so each binary it reports is left out. When a binary
    is left out, the patch read also passes `pathspec=[...]` to exclude it, so
    a plain callable must accept that keyword."""
    if not isinstance(run_diff, DiffRunner):
        run_diff = _UnmeasuredRunner(run_diff)
    changes = _evaluate_name_status_z(run_diff(_NAME_STATUS_FLAGS))
    stats = _numstat_records(run_diff(_NUMSTAT_FLAGS))
    omitted = _oversized_binaries(run_diff, _binary_paths(stats))
    exclusions = [f":(top,exclude,literal){path}" for path in omitted]
    patch = (
        run_diff(_PATCH_FLAGS, pathspec=exclusions)
        if exclusions
        else run_diff(_PATCH_FLAGS)
    )
    return BranchDiff(
        files=list(dict.fromkeys(f["path"] for f in changes["files"])),
        added=list(dict.fromkeys(changes["added"])),
        numstat="".join(
            f"{added}\t{deleted}\t{path}\n" for added, deleted, path in stats
        ),
        patch=patch,
        omitted_binaries=tuple(omitted),
    )


def _numstat_records(output: str) -> list[tuple[str, str, str]]:
    """`(added, deleted, path)` for each record of `--numstat -z` output
    (`<added>\\t<deleted>\\t<path>\\0`)."""
    records = []
    for record in output.split("\0"):
        added, _, rest = record.partition("\t")
        deleted, _, path = rest.partition("\t")
        if path:
            records.append((added, deleted, path))
    return records


def _binary_paths(stats: list[tuple[str, str, str]]) -> list[str]:
    """The binary files among numstat `stats`, which mark them `-`, `-`."""
    return list(
        dict.fromkeys(
            path for added, deleted, path in stats if added == "-" and deleted == "-"
        )
    )


def _oversized_binaries(run_diff: DiffRunner, binaries: list[str]) -> list[str]:
    """The `binaries` to leave out of the patch: one with a side over
    `BINARY_PATCH_CAP_BYTES`, or that would take the running total of those read
    so far past `BINARY_PATCH_TOTAL_BYTES`. When the size probe fails for any
    reason, or a binary has no `git diff --raw` line to measure, it counts as
    over: a smaller patch means more lenses, never fewer.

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
    omitted = []
    read_bytes = 0
    for path in binaries:
        size = sizes.get(path, BINARY_PATCH_CAP_BYTES + 1)
        if (
            size > BINARY_PATCH_CAP_BYTES
            or read_bytes + size > BINARY_PATCH_TOTAL_BYTES
        ):
            omitted.append(path)
        else:
            read_bytes += size
    return omitted


def _binary_sizes(run_diff: DiffRunner, binaries: set[str]) -> dict[str, int] | None:
    """The larger side's size of each of `binaries` that has a `--raw` line;
    `None` when the runner cannot measure blobs or a measurement fails."""
    blob_ids, worktree_files = _raw_side_blobs(run_diff(_RAW_FLAGS), binaries)
    sizes_by_blob = run_diff.blob_sizes(list(blob_ids)) if blob_ids else {}
    if sizes_by_blob is None:
        return None
    sizes: dict[str, int] = {}
    for blob_id, paths in blob_ids.items():
        for path in paths:
            sizes[path] = max(sizes.get(path, 0), sizes_by_blob[blob_id])
    if worktree_files:
        root = run_diff.toplevel()
        if root is None:
            return None
        for path in worktree_files:
            sizes[path] = max(sizes.get(path, 0), _worktree_size(root, path))
    return sizes


def _raw_side_blobs(
    raw: str, binaries: set[str]
) -> tuple[dict[str, list[str]], list[str]]:
    """From `git diff --raw -z` output (`:<meta>\\0<path>\\0`): the paths of
    `binaries` per committed blob id, and the paths whose side is the working
    tree. A side with mode `000000` does not exist and is skipped."""
    blob_ids: dict[str, list[str]] = {}
    worktree_files: list[str] = []
    tokens = raw.split("\0")
    for meta, path in zip(tokens[0::2], tokens[1::2], strict=False):
        fields = meta.lstrip(":").split()
        if path not in binaries or len(fields) < 5:
            continue
        old_mode, new_mode, old_id, new_id = fields[:4]
        for mode, blob_id in ((old_mode, old_id), (new_mode, new_id)):
            if mode == _ABSENT_MODE:
                continue
            if _is_worktree_blob(blob_id):
                worktree_files.append(path)
            else:
                blob_ids.setdefault(blob_id, []).append(path)
    return blob_ids, worktree_files


def _is_worktree_blob(blob_id: str) -> bool:
    """True for the all-zero id `git diff --raw` gives a side that is the
    working tree file, not a stored blob."""
    return not blob_id.strip(_WORKTREE_BLOB_ID_CHARACTER)


def _worktree_size(root: str, path: str) -> int:
    return os.lstat(os.path.join(root, path)).st_size


class GitDiffError(OSError):
    """A `git diff` that did not produce a diff. `argv` is the command shown
    to the user (`git diff <flags> <target>`); `completed` is git's finished
    process on a non-zero exit, or `None` when git did not launch or its output
    did not decode. Formatting git's message is the caller's job."""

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
                    encoding="utf-8",
                    errors="replace" if flags == _PATCH_FLAGS else None,
                    target=target,
                    timeout=self._timeout,
                    pathspec=(*self._pathspec, *pathspec),
                    config_overrides=DIFF_CONFIG_OVERRIDES,
                )
            except subprocess.TimeoutExpired as failure:
                raise subprocess.TimeoutExpired(argv, failure.timeout) from failure
            except UnicodeDecodeError as failure:
                raise GitDiffError(
                    f"git diff {' '.join(flags)} listed a file name that is "
                    f"not UTF-8 text: {failure}",
                    argv,
                ) from failure
            except OSError as failure:
                raise GitDiffError(str(failure), argv) from failure
            if completed.returncode != 0:
                raise GitDiffError(
                    f"git diff {' '.join(flags)} failed", argv, completed
                )
            out.append(completed.stdout)
        return "".join(out)

    def blob_sizes(self, blob_ids: list[str]) -> dict[str, int] | None:
        """Each blob's size in bytes, from one `git cat-file --batch-check`;
        `None` when git fails or a blob is missing."""
        output = git_safe_diff.git_stdout(
            self._cwd,
            ["cat-file", "--batch-check"],
            stdin="".join(f"{blob}\n" for blob in blob_ids),
            timeout=self._timeout,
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
        root = artifact_paths.git_toplevel(self._cwd, timeout=self._timeout)
        return str(root) if root is not None else None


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

    Raises `GitDiffError` (an `OSError`) on a non-zero exit, a launch
    failure, or a file list that is not UTF-8 text (only the patch read decodes
    lossily, so a path is never listed under a name git cannot match), and
    `subprocess.TimeoutExpired` past `timeout`; all carry the
    `git diff <flags> <target>` command."""
    return _GitDiffRunner(cwd, targets, timeout, pathspec)
