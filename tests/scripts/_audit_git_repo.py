"""Shared by the test_audit and chk_test_shape tests: load the audit, run git, make a repo.

Named with a leading underscore like the other cross-file helpers in this
directory: a plain importable module, not a pytest plugin.
"""

from __future__ import annotations

import functools
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "test_audit.py"
GIT_TIMEOUT_SECONDS = 120
GIT_ENV_PREFIX = "GIT_"


@functools.cache
def load_audit_module():
    """scripts/test_audit.py loaded by path, once; its name would clash with a test module."""
    spec = importlib.util.spec_from_file_location("test_audit_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    # Python 3.10's dataclass looks its module up in sys.modules, so register first.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def clean_env() -> dict[str, str]:
    """The environment without GIT_*: hooks export GIT_DIR and friends, which redirect git."""
    return {k: v for k, v in os.environ.items() if not k.startswith(GIT_ENV_PREFIX)}


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", *args],
        check=True,
        capture_output=True,
        text=True,
        cwd=repo,
        env=clean_env(),
        timeout=GIT_TIMEOUT_SECONDS,
    )
    return result.stdout.strip()


def init_repo(path: Path) -> Path:
    """Create `path` as an empty git repo with a committer identity."""
    path.mkdir()
    git(path, "init", "-q")
    git(path, "config", "user.email", "audit@example.com")
    git(path, "config", "user.name", "Audit")
    return path
