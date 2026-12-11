"""The environment for a git child process, shared by the contract-testing scripts."""

from __future__ import annotations

import os


def git_env() -> dict[str, str]:
    """The environment without the `GIT_*` variables, so a hook's exported
    `GIT_DIR` never points a child git at the wrong repository."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
