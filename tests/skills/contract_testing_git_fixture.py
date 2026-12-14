"""The git fixture helpers that the contract-testing tests share.

A test builds a real git repo under `tmp_path`: it isolates git from the
caller's environment, writes the files, runs `init_repo`, and commits them with
`commit_all`.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

#: The variables that a git hook exports, which point a child git at the wrong repo.
GIT_ENV_NAMES = ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE")


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def isolate_git_env(monkeypatch) -> None:
    """Drop the variables of an outer git and read no user or system config."""
    for name in GIT_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def init_repo(root: Path) -> None:
    """`git init` in `root`, with a committer identity."""
    git(root, "init", "-q")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")


def commit_all(root: Path) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
