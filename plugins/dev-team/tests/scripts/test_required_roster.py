"""Tests for skills/code-review/scripts/required_roster.py.

The CLI prints the roster `/code-review` step 3 dispatches and the PR gate
requires: the resolver's lenses narrowed by the change-shape, change-size,
and diff-signal gates, with each dropped lens named by its gate.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from _repo_root import REPO_ROOT as _REPO_ROOT

_SCRIPT = (
    _REPO_ROOT
    / "plugins"
    / "dev-team"
    / "skills"
    / "code-review"
    / "scripts"
    / "required_roster.py"
)
_TESTS_LIB = _REPO_ROOT / "plugins" / "dev-team" / "tests" / "lib"
if str(_TESTS_LIB) not in sys.path:
    sys.path.insert(0, str(_TESTS_LIB))

from hermetic import hermetic_git_env  # type: ignore[import-not-found]


def _branch_adding(tmp_path: Path, path: str, content: str) -> Path:
    env = hermetic_git_env(home=tmp_path)

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, env=env, check=True)

    git("init", "-q", "-b", "main")
    git(
        "-c",
        "user.email=t@t",
        "-c",
        "user.name=t",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "i",
    )
    git("checkout", "-q", "-b", "feature")
    target = tmp_path / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    git("add", path)
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "f")
    return tmp_path


def _roster(repo: Path) -> dict:
    completed = subprocess.run(
        ["python3", str(_SCRIPT), "--since", "main"],
        cwd=str(repo),
        env=hermetic_git_env(home=repo),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout)


def test_a_small_diff_drops_scope_always_lenses_outside_the_fast_path_panel(
    tmp_path: Path,
) -> None:
    result = _roster(_branch_adding(tmp_path, "a.ts", "v1\n"))

    assert result["skipped"]["structure-review"] == "change-size"
    assert "structure-review" not in result["lenses"]
    assert "security-review" in result["lenses"]


def test_a_small_diff_to_gate_machinery_keeps_the_full_panel(tmp_path: Path) -> None:
    result = _roster(_branch_adding(tmp_path, "hooks/a.py", "x = 1\n"))

    assert "change-size" not in result["skipped"].values()
    assert "structure-review" in result["lenses"]
