"""Read an issue's source file for the ``/code-review --deep`` refute pass.

A review issue names its file as text, and that text comes from a model. Both
``validate_verdict.py`` and ``refute_pass.py`` check a verifier's quote against
the file, so they share one reader that never leaves the repository: an
absolute path, a ``..`` escape, or a symlink pointing outside the root reads as
"unreadable".
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# Reach the sibling finding_signature.py regardless of cwd or sys.path mode.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from finding_signature import normalize_path

#: Seconds allowed for the repo-root lookup.
GIT_TIMEOUT_SECONDS = 5


def repo_root() -> Path:
    """The git top-level directory, or the working directory outside a repo."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return Path.cwd()
    return Path(proc.stdout.strip())


def read_lines(root: Path, file) -> list[str] | None:
    """The lines of ``file`` (a path relative to ``root``), or ``None`` when
    it is unnamed, missing, not a regular file, or resolves outside ``root``."""
    relative = normalize_path(file)
    if not relative:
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
