"""Shared harness for the base-sync tests: real git repositories with a bare
origin, a ``gh`` stub on PATH, and the builders the test modules compose.

The autouse fixtures (``hermetic_git``, ``gh_stub``) take effect only in a test
module that imports them, so every module that runs git imports both.
"""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from skill_doc_helpers import PLUGIN_ROOT

SCRIPTS_DIR = PLUGIN_ROOT / "skills" / "code-review" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(PLUGIN_ROOT / "hooks" / "lib"))
import sync_base
from review_gate_hash import branch_diff_gate_hash, default_base_ref
from sync_base import BranchState, SyncRecord, SyncResult, decide, probe, start
from sync_base_decide import MERGE, REBASE
from sync_base_update import OUTCOME

# Importing the code under test here, after the sys.path setup above, lets a test
# module take it from this module and so never import it before the path is set.
__all__ = [
    "MERGE",
    "OUTCOME",
    "REBASE",
    "SyncRecord",
    "branch_diff_gate_hash",
    "decide",
    "default_base_ref",
    "probe",
    "start",
    "sync_base",
]


HEAD = "a" * 40


def clean_branch(**overrides) -> BranchState:
    """A feature branch behind origin/main: local-only unless overridden."""
    return dataclasses.replace(
        BranchState(branch="feature/x", default_base="origin/main", head_sha=HEAD),
        **overrides,
    )


class Repo:
    """A working clone with a bare ``origin``; ``git()`` runs in the clone."""

    def __init__(self, root: Path) -> None:
        self.origin = root / "origin.git"
        self.path = root / "work"

    def git(self, *args: str, cwd: Path | None = None) -> str:
        done = subprocess.run(
            ["git", *args],
            cwd=cwd or self.path,
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.strip()

    def commit(self, name: str, text: str = "x\n") -> str:
        (self.path / name).parent.mkdir(parents=True, exist_ok=True)
        (self.path / name).write_text(text)
        self.git("add", name)
        self.git("commit", "-q", "-m", f"add {name}")
        return self.git("rev-parse", "HEAD")


@pytest.fixture(autouse=True)
def hermetic_git(monkeypatch):
    # A hook that runs the suite (pre-push) exports these, which would point
    # every git command below at the outer repository.
    for key in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_PREFIX",
        # Outranks any editor config, so a test sets it deliberately or not at all.
        "GIT_EDITOR",
    ):
        monkeypatch.delenv(key, raising=False)
    for key, value in {
        # Tests assert on git's own messages.
        "LC_ALL": "C",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }.items():
        monkeypatch.setenv(key, value)


class GhStub:
    """A ``gh`` script on PATH whose ``pr list`` answer the test chooses."""

    SCRIPT = """#!/bin/sh
printf '%s\\n' "$@" > "$GH_STUB_ARGS"
case "$GH_STUB_MODE" in
  open) echo '[{"number":7}]' ;;
  none) echo '[]' ;;
  garbage) echo 'not json' ;;
  object) echo '{}' ;;
  hang) printf '%s' '[{"number":7}]'; exec sleep 5 ;;
  *) echo 'gh: boom' >&2; exit 1 ;;
esac
"""

    def __init__(self, bin_dir: Path, monkeypatch) -> None:
        self.bin_dir = bin_dir
        self.args_file = bin_dir / "gh-args.txt"
        self.monkeypatch = monkeypatch
        gh = bin_dir / "gh"
        gh.write_text(self.SCRIPT)
        gh.chmod(0o755)
        monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
        monkeypatch.setenv("GH_STUB_ARGS", str(self.args_file))
        self.answer("none")

    def answer(self, mode: str) -> None:
        self.monkeypatch.setenv("GH_STUB_MODE", mode)

    @property
    def args(self) -> list[str]:
        return self.args_file.read_text().split()


@pytest.fixture(autouse=True)
def gh_stub(tmp_path_factory, monkeypatch) -> GhStub:
    return GhStub(tmp_path_factory.mktemp("bin"), monkeypatch)


def make_repo(root: Path, default: str = "main", set_head: bool = True) -> Repo:
    """A clone on ``default`` with one commit pushed to a bare origin."""
    repo = Repo(root)
    subprocess.run(
        ["git", "init", "-q", "--bare", "-b", default, str(repo.origin)], check=True
    )
    repo.path.mkdir()
    repo.git("init", "-q", "-b", default)
    repo.git("remote", "add", "origin", str(repo.origin))
    repo.commit("README.md")
    repo.git("push", "-q", "origin", default)
    repo.git("fetch", "-q", "origin")
    if set_head:
        repo.git("remote", "set-head", "origin", default)
    return repo


@pytest.fixture
def repo(tmp_path) -> Repo:
    made = make_repo(tmp_path)
    made.git("switch", "-q", "-c", "feature/x")
    return made


def conflicting_branch(repo: Repo, update: str, linked: Path | None = None) -> Path:
    """Leave a feature branch mid-``update`` (rebase or merge) with a conflict.

    The branch lives in the clone, or in the linked worktree at ``linked``.
    Returns the directory the update ran in.
    """
    repo.commit("f.txt", "base\n")
    repo.git("push", "-q", "origin", "main")
    if linked is None:
        where = repo.path
        repo.git("switch", "-q", "-c", "feature/x", "main")
        repo.commit("f.txt", "feature\n")
        repo.git("switch", "-q", "main")
        repo.commit("f.txt", "main\n")
        repo.git("switch", "-q", "feature/x")
    else:
        where = linked
        repo.git("worktree", "add", "-q", "-b", "feature/y", str(linked), "main")
        (linked / "f.txt").write_text("feature\n")
        repo.git("commit", "-q", "-am", "feature edit", cwd=linked)
        repo.commit("f.txt", "main\n")
    done = subprocess.run(
        ["git", update, "main"], cwd=where, capture_output=True, check=False
    )
    assert done.returncode != 0
    return where


def record_file(repo: Repo, cwd: Path) -> Path:
    git_path = Path(
        repo.git("rev-parse", "--git-path", "code-review-sync.json", cwd=cwd)
    )
    return git_path if git_path.is_absolute() else cwd / git_path


def write_record(repo: Repo, cwd: Path, **fields: str) -> None:
    record_file(repo, cwd).write_text(json.dumps(fields))


@pytest.fixture
def main_repo(tmp_path) -> Repo:
    return make_repo(tmp_path)


SCRIPT = PLUGIN_ROOT / "skills" / "code-review" / "scripts" / "sync_base.py"


def run_cli(
    repo: Repo, *args: str, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd or repo.path,
        capture_output=True,
        text=True,
        check=False,
    )


def push_landed_from_another_clone(repo: Repo) -> str:
    """Land ``landed.txt`` on ``origin/main`` without the working clone seeing it.

    Returns the landed commit."""
    other = repo.path.parent / "other"
    subprocess.run(["git", "clone", "-q", str(repo.origin), str(other)], check=True)
    (other / "landed.txt").write_text("x\n")
    repo.git("add", "landed.txt", cwd=other)
    repo.git("commit", "-q", "-m", "landed", cwd=other)
    repo.git("push", "-q", "origin", "main", cwd=other)
    return repo.git("rev-parse", "HEAD", cwd=other)


@pytest.fixture
def behind_main(repo) -> Repo:
    """``feature/x`` sits one commit behind ``origin/main``."""
    repo.git("switch", "-q", "main")
    repo.commit("landed.txt")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "feature/x")
    return repo


def during_fetch(repo: Repo, script: str) -> None:
    """Run ``script`` in a shell while the clone fetches, then serve the fetch."""
    wrapper = repo.path.parent / "upload-pack.sh"
    wrapper.write_text(f'#!/bin/sh\n{script}\nexec git-upload-pack "$@"\n')
    wrapper.chmod(0o755)
    repo.git("config", "remote.origin.uploadpack", str(wrapper))


def origin_refs(repo: Repo) -> str:
    return repo.git("for-each-ref", cwd=repo.origin)


def is_ancestor(repo: Repo, older: str, newer: str = "HEAD") -> bool:
    done = subprocess.run(
        ["git", "merge-base", "--is-ancestor", older, newer],
        cwd=repo.path,
        check=False,
    )
    return done.returncode == 0


def conflicting_edits(repo: Repo, published: bool = False, name: str = "f.txt") -> str:
    """Leave ``feature/x`` and ``origin/main`` with conflicting edits to ``name``.

    Returns the branch tip. The branch is checked out and no update has run.
    """
    repo.git("switch", "-q", "main")
    repo.commit(name, "base\n")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "-C", "feature/x")
    own = repo.commit(name, "feature\n")
    if published:
        repo.git("push", "-q", "-u", "origin", "feature/x")
    repo.git("switch", "-q", "main")
    repo.commit(name, "main\n")
    repo.git("push", "-q", "origin", "main")
    repo.git("switch", "-q", "feature/x")
    return own


def resolve(repo: Repo, text: str = "resolved\n", name: str = "f.txt") -> None:
    (repo.path / name).write_text(text)
    repo.git("add", name)


def tree_snapshot(repo: Repo) -> tuple[str, str, str]:
    """HEAD, the index (with modes and SHAs) and the working-tree status."""
    return (
        repo.git("rev-parse", "HEAD"),
        repo.git("ls-files", "-s"),
        repo.git("status", "--porcelain"),
    )


def in_progress(repo: Repo) -> bool:
    state = probe(repo.path)
    return state.rebase_in_progress or state.merge_in_progress


BOTH_PUBLICATION_STATES = pytest.mark.parametrize(
    "published", [False, True], ids=["rebase", "merge"]
)

UPDATE_KINDS = pytest.mark.parametrize(
    ("published", "outcome"),
    [(False, "rebased"), (True, "merged")],
    ids=["rebase", "merge"],
)


def conflicted_by_hand(repo: Repo, published: bool = False) -> str:
    """Leave an update in progress that this tool did not start: no state file.

    Returns the branch tip from before the update."""
    own = conflicting_edits(repo, published)
    git_args = ("merge", "--no-edit") if published else ("rebase",)
    done = subprocess.run(
        ["git", *git_args, "origin/main"],
        cwd=repo.path,
        capture_output=True,
        check=False,
    )
    assert done.returncode != 0
    return own


def completed_update(repo: Repo) -> SyncResult:
    """A conflict-resolved rebase that ``continue`` finished; the state file stays."""
    conflicting_edits(repo)
    start(repo.path)
    resolve(repo)
    return sync_base.continue_update(repo.path)
