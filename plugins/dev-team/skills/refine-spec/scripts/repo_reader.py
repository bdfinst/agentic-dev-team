"""Read the repository file a finding's repo citation names.

A repo citation is `{"path", "line", "quote"}`. Its path comes from model
output, so it is treated as untrusted data: the file must resolve, with every
symlink followed, to a tracked regular file inside the repository, hold UTF-8
text, and be at most 1 MiB. Anything else is a rejection reason, never an
exception.

`GitRepoReader` is the one reader. Callers inject it as a plain callable
`reader(path) -> RepoRead`, so the checks that consume it need no repository.
The repository root is resolved on the first path that needs it.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

from worktree_diff import is_repo_relative

MAX_FILE_BYTES = 1024 * 1024
GIT_TIMEOUT_SECONDS = 30

NO_PATH = "repo citation names no path"
OUTSIDE = "repo path outside the repository"
NO_REPOSITORY = "not inside a git repository"
_NOT_FOUND = "repo file not found: {path}"
_NOT_REGULAR = "repo path is not a regular file: {path}"
_NOT_TRACKED = "repo file not tracked: {path}"
_TOO_LARGE = "repo file too large: {path}"
_NOT_UTF8 = "repo file is not UTF-8 text: {path}"
_UNREADABLE = "repo file is not readable: {path}"


class RepoRead(NamedTuple):
    """A repo file's text, or the reason it cannot be cited."""

    text: str | None
    error: str | None


RepoReader = Callable[[Any], RepoRead]


def _read_regular_bytes(path: Path) -> bytes | None:
    """Return up to `MAX_FILE_BYTES + 1` bytes of `path`, or None if not a regular file.

    The open never follows a link in the final path component or waits on a
    pipe. The checks that ran before it can be outdated by the time it runs,
    so the opened file is checked again by its descriptor.
    """
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    descriptor = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            return None
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            return handle.read(MAX_FILE_BYTES + 1)
    finally:
        os.close(descriptor)


def _failed(template: str, path: str) -> RepoRead:
    return RepoRead(None, template.format(path=path))


class GitRepoReader:
    """Read tracked files of the repository that holds `cwd`.

    Each path is read once; later citations of it reuse the first result.
    """

    def __init__(self, cwd: Path | str | None = None) -> None:
        self._cwd = Path.cwd() if cwd is None else Path(cwd)
        self._root: Path | None = None
        self._root_resolved = False
        self._reads: dict[str, RepoRead] = {}

    def __call__(self, path: Any) -> RepoRead:
        if not isinstance(path, str) or not path:
            return RepoRead(None, NO_PATH)
        if not is_repo_relative(path):
            return RepoRead(None, OUTSIDE)
        if path not in self._reads:
            self._reads[path] = self._read(path)
        return self._reads[path]

    def _git(self, *args: str) -> subprocess.CompletedProcess[bytes] | None:
        try:
            return subprocess.run(
                ["git", "-C", str(self._root or self._cwd), *args],
                capture_output=True,
                check=False,
                timeout=GIT_TIMEOUT_SECONDS,
            )
        except (OSError, subprocess.SubprocessError):
            return None

    def _repository_root(self) -> Path | None:
        if not self._root_resolved:
            self._root_resolved = True
            result = self._git("rev-parse", "--show-toplevel")
            if result is not None and result.returncode == 0:
                top = result.stdout.decode("utf-8", "replace").strip()
                try:
                    self._root = Path(top).resolve(strict=True)
                except (OSError, RuntimeError):
                    self._root = None
        return self._root

    def _is_tracked(self, relative: str) -> bool:
        result = self._git(
            "--literal-pathspecs", "ls-files", "--error-unmatch", "--", relative
        )
        return result is not None and result.returncode == 0

    def _read(self, path: str) -> RepoRead:
        root = self._repository_root()
        if root is None:
            return RepoRead(None, NO_REPOSITORY)
        try:
            resolved = (root / path).resolve(strict=True)
        except (OSError, RuntimeError):
            return _failed(_NOT_FOUND, path)
        if not resolved.is_relative_to(root):
            return RepoRead(None, OUTSIDE)
        if not resolved.is_file():
            return _failed(_NOT_REGULAR, path)
        if not self._is_tracked(resolved.relative_to(root).as_posix()):
            return _failed(_NOT_TRACKED, path)
        try:
            data = _read_regular_bytes(resolved)
        except OSError:
            return _failed(_UNREADABLE, path)
        if data is None:
            return _failed(_NOT_REGULAR, path)
        if len(data) > MAX_FILE_BYTES:
            return _failed(_TOO_LARGE, path)
        try:
            return RepoRead(data.decode("utf-8-sig"), None)
        except UnicodeDecodeError:
            return _failed(_NOT_UTF8, path)
