"""Read an issue's source file for the ``/code-review --deep`` refute pass.

A review issue names its file as text, and that text comes from a model. Both
``validate_verdict.py`` and ``refute_pass.py`` check a verifier's quote against
the file, so they share one reader that never leaves the repository: an
absolute path, a ``..`` escape, or a symlink pointing outside the root reads as
"unreadable".
"""

from __future__ import annotations

import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

# Reach the sibling finding_signature.py regardless of cwd or sys.path mode.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

_HOOKS_LIB_DIR = _HERE.parents[2] / "hooks" / "lib"
if str(_HOOKS_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_LIB_DIR))

from artifact_paths import git_toplevel  # type: ignore[import-not-found]
from finding_signature import normalize_path

#: Seconds allowed for the repo-root lookup.
GIT_TIMEOUT_SECONDS = 5


def repo_root() -> Path:
    """The git top-level directory, or the working directory outside a repo."""
    return git_toplevel(timeout=GIT_TIMEOUT_SECONDS) or Path.cwd()


def _stays_inside_the_root(relative: str) -> bool:
    """True when ``relative`` is a plain relative path under both POSIX and
    Windows rules: no root, drive, or UNC share, and no ``..`` part. Checked
    on the text alone, so a hostile name never reaches the filesystem."""
    for pure in (PurePosixPath(relative), PureWindowsPath(relative)):
        if pure.is_absolute() or pure.anchor or ".." in pure.parts:
            return False
    return True


def read_lines(root: Path, file) -> list[str] | None:
    """The lines of ``file`` (a path relative to ``root``), or ``None`` when
    it is unnamed, rooted, on a drive or UNC share, holds a ``..`` part,
    is missing, is not a regular file, or resolves outside ``root`` (a
    symlink)."""
    relative = normalize_path(file)
    if not relative or not _stays_inside_the_root(relative):
        return None
    try:
        base = root.resolve()
        candidate = (base / relative).resolve()
        if not candidate.is_relative_to(base) or not candidate.is_file():
            return None
        text = candidate.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return None
    return text.splitlines()
