"""Tests for skills/refine-spec/scripts/worktree_diff.py.

Runs against a temporary git repository. Covers which paths a comparison
reports (created, deleted, modified again, restored, ignored, renamed,
agent-memory), the snapshot's handling of non-ASCII paths and symlinks, the
refusal of unsafe paths by both the snapshot writer and reader, and the
command line.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT

SCRIPTS = REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import workdir
import worktree_diff
from worktree_diff import WorktreeError

PATH_REFUSAL = (
    "path must be relative, inside the repository, "
    "and free of backslashes and drive letters"
)
MEMORY = ".claude/agent-memory/security-engineer/m.md"


@pytest.fixture(autouse=True)
def _isolated_git_config(monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"):
        monkeypatch.delenv(name, raising=False)


def _git(repo, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
    )


def _write(repo, relative: str, text: str) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "tester")
    _git(root, "config", "user.email", "tester@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    _write(root, "a.md", "original a\n")
    _write(root, "old.md", "original old\n")
    _write(root, ".gitignore", "build/\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root


def _compare(repo, tmp_path, before_state, change) -> tuple[list[str], list[str]]:
    work_dir = tmp_path / "work"
    before_state(repo)
    before = tmp_path / "before.json"
    after = tmp_path / "after.json"
    worktree_diff.write_snapshot(repo, before)
    change(repo)
    worktree_diff.write_snapshot(repo, after)
    worktree_diff.write_worktree_changes(before, after, work_dir)
    result = workdir.load_json(work_dir, workdir.WORKTREE_FILE)
    return result["changed"], result["agent_memory"]


def _nothing(repo):
    return None


def _modify_a(repo):
    _write(repo, "a.md", "modified a\n")


def _modify_a_again(repo):
    _write(repo, "a.md", "modified a again\n")


def _create(relative: str, text: str = "new\n"):
    return lambda repo: _write(repo, relative, text)


def _delete_old(repo):
    (repo / "old.md").unlink()


def _modify_then_restore(repo):
    _write(repo, "a.md", "modified a\n")
    _write(repo, "a.md", "original a\n")


@pytest.mark.parametrize(
    ("before_state", "change", "changed", "memory"),
    [
        pytest.param(_nothing, _create("notes.txt"), ["notes.txt"], [], id="created"),
        pytest.param(_modify_a, _nothing, [], [], id="already-modified-untouched"),
        pytest.param(_modify_a, _modify_a_again, ["a.md"], [], id="modified-again"),
        pytest.param(
            _nothing,
            _create("new/deep/file.txt"),
            ["new/deep/file.txt"],
            [],
            id="created-in-new-directories",
        ),
        pytest.param(_nothing, _delete_old, ["old.md"], [], id="tracked-deleted"),
        pytest.param(_nothing, _modify_then_restore, [], [], id="restored"),
        pytest.param(
            _nothing, _create("build/out.log"), [], [], id="ignored-path-created"
        ),
        pytest.param(_nothing, _create(MEMORY), [], [MEMORY], id="agent-memory"),
    ],
)
def test_comparison_reports_only_changes_made_during_the_review(
    repo, tmp_path, before_state, change, changed, memory
):
    assert _compare(repo, tmp_path, before_state, change) == (changed, memory)


def test_changed_and_agent_memory_paths_are_reported_apart(repo, tmp_path):
    def change(r):
        _write(r, "notes.txt", "x")
        _write(r, MEMORY, "y")

    assert _compare(repo, tmp_path, _nothing, change) == (["notes.txt"], [MEMORY])


def test_staged_rename_is_one_changed_path(repo, tmp_path):
    def rename(r):
        _git(r, "mv", "old.md", "renamed.md")

    assert _compare(repo, tmp_path, _nothing, rename) == (["renamed.md"], [])


def test_staged_rename_records_the_old_path_under_from(repo, tmp_path):
    _git(repo, "mv", "old.md", "renamed.md")
    out = tmp_path / "snap.json"

    worktree_diff.write_snapshot(repo, out)

    entry = json.loads(out.read_text(encoding="utf-8"))["entries"]["renamed.md"]
    assert entry["from"] == "old.md"


def test_non_ascii_path_is_reported_and_written_unescaped(repo, tmp_path):
    change = _create("café/日本語.md", "ünïcode ✓\n")

    assert _compare(repo, tmp_path, _nothing, change) == (["café/日本語.md"], [])
    raw = (tmp_path / "work" / workdir.WORKTREE_FILE).read_bytes().decode("utf-8")
    assert "café/日本語.md" in raw


def test_content_change_of_a_non_ascii_file_is_reported(repo, tmp_path):
    def before(r):
        _write(r, "café.md", "ünï ✓")

    def change(r):
        _write(r, "café.md", "ünï ✗")

    assert _compare(repo, tmp_path, before, change) == (["café.md"], [])


def test_content_change_with_the_same_status_is_reported(repo, tmp_path):
    def before(r):
        _write(r, "u.txt", "one")

    def change(r):
        _write(r, "u.txt", "two")

    assert _compare(repo, tmp_path, before, change) == (["u.txt"], [])


def test_untracked_file_deleted_during_the_review_is_reported(repo, tmp_path):
    def before(r):
        _write(r, "u.txt", "one")

    def change(r):
        (r / "u.txt").unlink()

    assert _compare(repo, tmp_path, before, change) == (["u.txt"], [])


needs_symlinks = pytest.mark.skipif(
    not hasattr(os, "symlink") or sys.platform == "win32",
    reason="symlinks need POSIX privileges",
)


@needs_symlinks
def test_symlink_is_hashed_by_its_target_path_not_followed(repo, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("one", encoding="utf-8")
    (repo / "link").symlink_to(outside)
    before = tmp_path / "before.json"
    after = tmp_path / "after.json"

    worktree_diff.write_snapshot(repo, before)
    outside.write_text("two", encoding="utf-8")
    worktree_diff.write_snapshot(repo, after)
    worktree_diff.write_worktree_changes(before, after, tmp_path / "work")

    entry = json.loads(before.read_text(encoding="utf-8"))["entries"]["link"]
    assert (
        entry["hash"]
        == worktree_diff.SYMLINK_PREFIX
        + hashlib.sha256(os.fsencode(outside)).hexdigest()
    )
    result = workdir.load_json(tmp_path / "work", workdir.WORKTREE_FILE)
    assert result["changed"] == []


@needs_symlinks
def test_symlink_pointed_elsewhere_is_reported(repo, tmp_path):
    first = tmp_path / "first.txt"
    second = tmp_path / "second.txt"

    def before(r):
        (r / "link").symlink_to(first)

    def change(r):
        (r / "link").unlink()
        (r / "link").symlink_to(second)

    assert _compare(repo, tmp_path, before, change) == (["link"], [])


def test_status_change_with_the_same_content_is_reported(repo, tmp_path):
    def stage_a(r):
        _git(r, "add", "a.md")

    assert _compare(repo, tmp_path, _modify_a, stage_a) == (["a.md"], [])


def test_change_in_the_tail_of_a_large_file_is_reported(repo, tmp_path, monkeypatch):
    monkeypatch.setattr(worktree_diff, "_READ_CHUNK", 4)

    def before(r):
        _write(r, "big.txt", "aaaaaaaaaaaa1")

    def change(r):
        _write(r, "big.txt", "aaaaaaaaaaaa2")

    assert _compare(repo, tmp_path, before, change) == (["big.txt"], [])


def test_paths_are_reported_in_sorted_order(repo, tmp_path):
    names = [f"file-{n}.txt" for n in (7, 3, 9, 1, 5, 8, 2, 6, 4)]

    def change(r):
        for name in names:
            _write(r, name, "x")

    assert _compare(repo, tmp_path, _nothing, change) == (sorted(names), [])


def test_a_sibling_of_the_agent_memory_directory_is_a_changed_path(repo, tmp_path):
    sibling = ".claude/agent-memory-other/f.md"

    assert _compare(repo, tmp_path, _nothing, _create(sibling)) == ([sibling], [])


@pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs a user that mode bits bind",
)
def test_unreadable_file_still_reports_a_later_change(repo, tmp_path):
    def before(r):
        _write(r, "locked.txt", "one")
        (r / "locked.txt").chmod(0)

    def change(r):
        (r / "locked.txt").chmod(0o600)
        _write(r, "locked.txt", "a longer text")
        (r / "locked.txt").chmod(0)

    try:
        assert _compare(repo, tmp_path, before, change) == (["locked.txt"], [])
    finally:
        (repo / "locked.txt").chmod(0o600)


def test_snapshot_records_status_and_hash_for_each_listed_path(repo, tmp_path):
    _write(repo, "a.md", "modified a\n")
    (repo / "old.md").unlink()
    out = tmp_path / "snap.json"

    worktree_diff.write_snapshot(repo, out)

    entries = json.loads(out.read_text(encoding="utf-8"))["entries"]
    assert set(entries) == {"a.md", "old.md"}
    assert entries["a.md"]["status"] == " M"
    assert entries["a.md"]["hash"] == hashlib.sha256(b"modified a\n").hexdigest()
    assert entries["old.md"] == {"status": " D", "hash": worktree_diff.DELETED}


def test_snapshot_from_a_subdirectory_uses_repository_relative_paths(
    repo, tmp_path, monkeypatch
):
    _write(repo, "sub/inner.txt", "x")
    monkeypatch.chdir(repo / "sub")
    out = tmp_path / "snap.json"

    worktree_diff.write_snapshot(None, out)

    assert set(json.loads(out.read_text(encoding="utf-8"))["entries"]) == {
        "sub/inner.txt"
    }


@pytest.mark.skipif(sys.platform == "win32", reason="name is not creatable")
@pytest.mark.parametrize("name", ["a\\b.txt", "C:evil.txt"])
def test_snapshot_refuses_a_path_compare_would_refuse(repo, tmp_path, name):
    _write(repo, name, "x")

    with pytest.raises(WorktreeError) as err:
        worktree_diff.write_snapshot(repo, tmp_path / "snap.json")

    assert str(err.value) == (f"working tree path {name!r}: {PATH_REFUSAL}")
    assert not (tmp_path / "snap.json").exists()


def test_snapshot_outside_a_repository_is_refused(tmp_path, monkeypatch):
    plain = tmp_path / "plain"
    plain.mkdir()
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))

    with pytest.raises(WorktreeError) as err:
        worktree_diff.write_snapshot(plain, tmp_path / "snap.json")

    assert str(err.value).startswith("git failed: ")
    assert "\n" not in str(err.value)


def test_snapshot_refuses_a_path_that_is_not_utf8(repo, tmp_path, monkeypatch):
    real_git = worktree_diff._git

    def fake_git(start, *args):
        if args[0] == "status":
            return b"?? a\xff.txt\0?? a\xfe.txt\0"
        return real_git(start, *args)

    monkeypatch.setattr(worktree_diff, "_git", fake_git)

    with pytest.raises(WorktreeError) as err:
        worktree_diff.write_snapshot(repo, tmp_path / "snap.json")

    assert str(err.value) == "working tree path b'a\\xff.txt': not valid UTF-8"


def _snapshot_file(tmp_path, content, name="snap.json"):
    path = tmp_path / name
    path.write_text(
        content if isinstance(content, str) else json.dumps(content),
        encoding="utf-8",
    )
    return path


def _entry(**fields):
    return {"status": "??", "hash": "h", **fields}


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("{not json", "not valid JSON"),
        ("[]", "must be a JSON object"),
        ({}, "has no entries object"),
        ({"entries": []}, "has no entries object"),
        ({"entries": {"a": "x"}}, "entry for 'a' must be a JSON object"),
        ({"entries": {"a": {"status": "??"}}}, "entry for 'a' has no hash"),
        ({"entries": {"a": {"hash": "h"}}}, "entry for 'a' has no status"),
        ({"entries": {"a": _entry(extra=1)}}, "entry for 'a' has unknown key extra"),
        (
            {"entries": {"a": _entry(**{"from": 3})}},
            "entry for 'a' has a from that is not a path string",
        ),
        (
            {"entries": {"../a": _entry()}},
            f"path '../a': {PATH_REFUSAL}",
        ),
        (
            {"entries": {"/a": _entry()}},
            f"path '/a': {PATH_REFUSAL}",
        ),
        (
            {"entries": {"a\\b": _entry()}},
            f"path 'a\\\\b': {PATH_REFUSAL}",
        ),
        (
            {"entries": {"C:x": _entry()}},
            f"path 'C:x': {PATH_REFUSAL}",
        ),
        (
            {"entries": {"a": _entry(**{"from": "D:/x"})}},
            f"path 'D:/x': {PATH_REFUSAL}",
        ),
    ],
)
def test_compare_refuses_a_malformed_snapshot(tmp_path, content, reason):
    bad = _snapshot_file(tmp_path, content, "bad.json")
    good = _snapshot_file(tmp_path, {"entries": {}}, "good.json")

    with pytest.raises(WorktreeError) as err:
        worktree_diff.write_worktree_changes(bad, good, tmp_path / "work")

    assert str(err.value).endswith(f": {reason}")
    assert str(err.value).startswith("snapshot ")
    assert "\n" not in str(err.value)
    assert not (tmp_path / "work" / workdir.WORKTREE_FILE).exists()


def test_compare_refuses_a_missing_snapshot(tmp_path):
    good = _snapshot_file(tmp_path, {"entries": {}})
    missing = tmp_path / "missing.json"

    with pytest.raises(WorktreeError) as err:
        worktree_diff.write_worktree_changes(good, missing, tmp_path / "work")

    assert str(err.value).endswith(": is missing")
    assert str(err.value).startswith("snapshot ")


def test_compare_refuses_a_non_utf8_snapshot(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_bytes(b'{"entries": {"\xff": {}}}')
    good = _snapshot_file(tmp_path, {"entries": {}})

    with pytest.raises(WorktreeError) as err:
        worktree_diff.write_worktree_changes(bad, good, tmp_path / "work")

    assert str(err.value).endswith(": unreadable (UnicodeDecodeError)")
    assert str(err.value).startswith("snapshot ")


def _run(*args: str, cwd=None):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "worktree_diff.py"), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=cwd,
        check=False,
    )


def test_cli_snapshot_then_compare_writes_worktree_json(repo, tmp_path):
    before = tmp_path / "before.json"
    after = tmp_path / "after.json"
    work_dir = tmp_path / "work"

    first = _run("snapshot", "--out", str(before), cwd=repo)
    _write(repo, "notes.txt", "x")
    _write(repo, MEMORY, "y")
    second = _run("snapshot", "--out", str(after), cwd=repo)
    third = _run(
        "compare",
        "--before",
        str(before),
        "--after",
        str(after),
        "--work-dir",
        str(work_dir),
    )

    assert [r.returncode for r in (first, second, third)] == [0, 0, 0]
    assert [r.stderr for r in (first, second, third)] == ["", "", ""]
    assert workdir.load_json(work_dir, workdir.WORKTREE_FILE) == {
        "changed": ["notes.txt"],
        "agent_memory": [MEMORY],
    }


def test_cli_snapshot_reads_the_repository_named_by_repo(repo, tmp_path):
    _write(repo, "notes.txt", "x")
    out = tmp_path / "snap.json"

    result = _run("snapshot", "--out", str(out), "--repo", str(repo), cwd=tmp_path)

    assert result.returncode == 0
    entries = json.loads(out.read_text(encoding="utf-8"))["entries"]
    assert set(entries) == {"notes.txt"}


def test_cli_reports_a_refusal_in_one_line(tmp_path):
    missing = tmp_path / "missing.json"

    result = _run(
        "compare",
        "--before",
        str(missing),
        "--after",
        str(missing),
        "--work-dir",
        str(tmp_path / "work"),
    )

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr.startswith("snapshot ")
    assert result.stderr.endswith(": is missing\n")
    assert result.stderr.count("\n") == 1


@pytest.mark.parametrize(
    "path", ["", "/a", "../a", "a/../b", "a\\b", "C:x", "D:/x", "a\0b"]
)
def test_a_path_that_could_leave_the_repository_is_not_repo_relative(path):
    assert not worktree_diff.is_repo_relative(path)


@pytest.mark.parametrize("path", ["a", "a/b.py", "café/naïve.py", "-dash.py"])
def test_a_plain_relative_path_is_repo_relative(path):
    assert worktree_diff.is_repo_relative(path)
