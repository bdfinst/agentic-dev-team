"""`branch_diff`: the branch-diff reader the PR gate, the lane and the roster
CLI share, exercised against a real temporary git repository."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_LIB_DIR = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

_TESTS_LIB = _REPO_ROOT / "plugins" / "dev-team" / "tests" / "lib"
if str(_TESTS_LIB) not in sys.path:
    sys.path.insert(0, str(_TESTS_LIB))

import branch_diff  # type: ignore[import-not-found]
import git_safe_diff  # type: ignore[import-not-found]
import pr_review_evidence  # type: ignore[import-not-found]
import review_run_id  # type: ignore[import-not-found]
from hermetic import hermetic_git_env  # type: ignore[import-not-found]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """`main` holds `app.py`; `feature` changes it and adds `docs/note.md`."""
    env = hermetic_git_env(home=tmp_path)

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
            cwd=tmp_path,
            env=env,
            check=True,
        )

    git("init", "-q", "-b", "main")
    (tmp_path / "app.py").write_text("x = 1\n")
    git("add", "app.py")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "feature")
    (tmp_path / "app.py").write_text("x = 2\n")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "note.md").write_text("note\n")
    git("add", "app.py", "docs/note.md")
    git("commit", "-q", "-m", "change")
    return tmp_path


def test_read_branch_diff_lists_changed_and_added_files(repo: Path) -> None:
    diff = branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )

    assert diff.files == ["app.py", "docs/note.md"]
    assert diff.added == ["docs/note.md"]


def test_read_branch_diff_reads_the_numstat(repo: Path) -> None:
    diff = branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )

    assert diff.numstat.splitlines() == ["1\t1\tapp.py", "1\t0\tdocs/note.md"]


def test_read_branch_diff_returns_a_patch_hunk_for_a_changed_file(repo: Path) -> None:
    diff = branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )

    assert "diff --git a/app.py b/app.py" in diff.patch
    assert "-x = 1\n+x = 2\n" in diff.patch


def test_a_non_zero_exit_raises_git_diff_error_with_the_argv_and_the_process(
    repo: Path,
) -> None:
    run_diff = branch_diff.git_diff_runner(str(repo), ["no-such-ref...HEAD"])

    with pytest.raises(branch_diff.GitDiffError, match="git diff --numstat") as raised:
        run_diff(["--numstat"])

    assert isinstance(raised.value, OSError)
    assert raised.value.argv == ["git", "diff", "--numstat", "no-such-ref...HEAD"]
    assert raised.value.completed.returncode != 0
    assert raised.value.completed.stderr


def _git_shim(
    tmp_path: Path,
    monkeypatch,
    *,
    fail: tuple[str, ...] = (),
    empty: tuple[str, ...] = (),
    reply: dict[str, str] | None = None,
    hang: bool = False,
) -> Path:
    """Put a `git` executable first on PATH that logs each call's arguments to
    the returned file, then fails (`fail`), prints nothing (`empty`), prints
    a fixed reply (`reply`), or hangs, for a call whose arguments contain the
    given word, and otherwise runs the real git. A real child process whose
    behavior the test chooses, for a failure that real git will not produce on
    demand."""
    real_git = shutil.which("git")
    shim_dir = tmp_path / "shim-bin"
    shim_dir.mkdir()
    log = tmp_path / "git-calls.log"
    lines = ["#!/bin/sh", f'echo "$*" >> "{log}"']
    lines += [f'case "$*" in *{word}*) exit 1;; esac' for word in fail]
    lines += [f'case "$*" in *{word}*) exit 0;; esac' for word in empty]
    lines += [
        f"case \"$*\" in *{word}*) echo '{text}'; exit 0;; esac"
        for word, text in (reply or {}).items()
    ]
    if hang:
        lines.append("exec /bin/sleep 30")
    lines.append(f'exec "{real_git}" "$@"')
    shim = shim_dir / "git"
    shim.write_text("\n".join(lines) + "\n")
    shim.chmod(0o755)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("PATH", f"{shim_dir}{os.pathsep}{os.environ['PATH']}")
    return log


def test_a_launch_failure_raises_git_diff_error_without_a_process(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(branch_diff.GitDiffError) as raised:
        branch_diff.git_diff_runner(str(tmp_path), ["main...HEAD"])(["--numstat"])

    assert raised.value.argv == ["git", "diff", "--numstat", "main...HEAD"]
    assert raised.value.completed is None
    assert isinstance(raised.value, OSError)


def test_a_timeout_reports_the_diff_argv_as_its_command(
    tmp_path: Path, monkeypatch
) -> None:
    _git_shim(tmp_path, monkeypatch, hang=True)

    with pytest.raises(subprocess.TimeoutExpired) as raised:
        branch_diff.git_diff_runner(str(tmp_path), ["main...HEAD"], timeout=0.2)(
            ["--numstat"]
        )

    assert raised.value.cmd == ["git", "diff", "--numstat", "main...HEAD"]
    assert raised.value.timeout == 0.2


def test_the_runner_pins_the_quote_path_setting(repo: Path, monkeypatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    (repo / "café.py").write_text("x = 1\n")
    _git(repo, "add", "café.py")
    _git(repo, "commit", "-q", "-m", "non-ascii name")

    names = branch_diff.git_diff_runner(str(repo), ["main...HEAD"])(["--name-only"])

    assert "café.py\n" in names


def test_the_runner_adds_a_call_s_pathspec_to_its_own(repo: Path) -> None:
    run_diff = branch_diff.git_diff_runner(
        str(repo), ["main...HEAD"], pathspec=[":(top,exclude)docs/note.md"]
    )

    assert run_diff(["--name-only"]) == "app.py\n"
    assert run_diff(["--name-only"], pathspec=[":(top,exclude)app.py"]) == ""


# -- The binary cap ---------------------------------------------------------

_MIB = 1_048_576
_BIG = "big.bin"


def _bytes(size: int) -> bytes:
    """A binary payload of exactly `size` bytes (a NUL byte marks it binary)."""
    return b"\x00" * size


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=repo,
        env=hermetic_git_env(home=repo),
        check=True,
    )


def _binary_branch(repo: Path, before: int | None, after: int | None) -> Path:
    """`main` holds `app.py` and, when `before` is a size, `big.bin`; `feature`
    changes `app.py` and takes `big.bin` to `after` bytes (`None`: deleted)."""
    _git(repo, "init", "-q", "-b", "main")
    (repo / "app.py").write_text("x = 1\n")
    _git(repo, "add", "app.py")
    if before is not None:
        (repo / _BIG).write_bytes(_bytes(before))
        _git(repo, "add", _BIG)
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "feature")
    (repo / "app.py").write_text("x = 2\n")
    if after is None:
        _git(repo, "rm", "-q", _BIG)
    else:
        (repo / _BIG).write_bytes(_bytes(after))
        _git(repo, "add", _BIG)
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-q", "-m", "change")
    return repo


def _read(repo: Path) -> branch_diff.BranchDiff:
    return branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )


@pytest.mark.parametrize(
    ("before", "after", "omitted"),
    [
        pytest.param(None, _MIB, False, id="added-at-the-cap"),
        pytest.param(None, _MIB + 1, True, id="added-over-the-cap"),
        pytest.param(2 * _MIB, None, True, id="deleted-from-2-mib"),
        pytest.param(_MIB + 1, 1024, True, id="shrinks-from-over-the-cap"),
        pytest.param(_MIB, None, False, id="deleted-from-the-cap"),
        pytest.param(2 * _MIB, 2 * _MIB + 1, True, id="grows-from-2-mib"),
    ],
)
def test_the_binary_cap_applies_to_either_side_at_1048576_bytes(
    tmp_path: Path, before: int | None, after: int | None, omitted: bool
) -> None:
    diff = _read(_binary_branch(tmp_path, before, after))

    assert (_BIG in diff.patch) is not omitted
    assert diff.omitted_binaries == ((_BIG,) if omitted else ())
    assert "diff --git a/app.py b/app.py" in diff.patch


_PNG = b"\x89PNG\r\n\x1a\n" + b"\xff" * 2048


def test_an_under_cap_binary_that_is_not_utf8_is_read_into_the_patch(
    tmp_path: Path,
) -> None:
    repo = _binary_branch(tmp_path, None, 1024)
    (repo / _BIG).write_bytes(_PNG)
    _git(repo, "add", _BIG)
    _git(repo, "commit", "-q", "-m", "png")

    diff = _read(repo)

    assert diff.omitted_binaries == ()
    assert _BIG in diff.patch
    assert diff.files == ["app.py", _BIG]


def test_a_path_that_is_not_utf8_fails_closed_instead_of_reading_a_mangled_name(
    repo: Path,
) -> None:
    """A lossy decode of a name would list a path git cannot match, and an
    exclusion built from it would drop nothing. The name is added to the index
    directly: a macOS filesystem refuses to hold such a file."""
    env = hermetic_git_env(home=repo)
    blob = (
        subprocess.run(
            ["git", "hash-object", "-w", "--stdin"],
            cwd=repo,
            env=env,
            input=b"x\n",
            capture_output=True,
            check=True,
        )
        .stdout.decode()
        .strip()
    )
    subprocess.run(
        [
            "git",
            "update-index",
            "--add",
            "--cacheinfo",
            f"100644,{blob},".encode() + b"caf\xe9.txt",
        ],
        cwd=repo,
        env=env,
        check=True,
    )
    _git(repo, "commit", "-q", "-m", "latin-1 name")

    with pytest.raises(
        branch_diff.GitDiffError, match="listed a file name that is not UTF-8 text"
    ) as raised:
        _read(repo)

    assert raised.value.completed is None
    assert "codec can't decode" in str(raised.value)


def _add_binaries(repo: Path, sizes: dict[str, int]) -> None:
    for name, size in sizes.items():
        (repo / name).write_bytes(_bytes(size))
    _git(repo, "add", *sizes)
    _git(repo, "commit", "-q", "-m", "binaries")


# `core.quotePath=false` still leaves `"`, `\\` and a tab C-quoted in line
# output, so each read is NUL-separated and a path is never quoted.
_AWKWARD_NAMES = ['a"b.bin', "a\\b.bin", "tab\tname.bin"]


@pytest.mark.parametrize("name", _AWKWARD_NAMES, ids=["quote", "backslash", "tab"])
def test_an_over_cap_binary_with_an_awkward_name_is_omitted_by_its_real_name(
    tmp_path: Path, name: str
) -> None:
    repo = _binary_branch(tmp_path, None, 1024)
    (repo / name).write_bytes(_bytes(_MIB + 1))
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", "awkward name")

    diff = _read(repo)

    assert diff.omitted_binaries == (name,)
    assert name in diff.files
    assert name in diff.added
    assert f"diff --git a/{name}" not in diff.patch
    assert _BIG in diff.patch


@pytest.mark.parametrize("name", _AWKWARD_NAMES, ids=["quote", "backslash", "tab"])
def test_an_under_cap_binary_with_an_awkward_name_is_measured_and_read(
    tmp_path: Path, name: str
) -> None:
    repo = _binary_branch(tmp_path, None, 1024)
    (repo / name).write_bytes(_bytes(2048))
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", "awkward name")

    diff = _read(repo)

    assert diff.omitted_binaries == ()
    assert name in diff.files


def test_the_diff_reads_file_names_as_utf_8_whatever_the_locale(
    repo: Path, tmp_path: Path
) -> None:
    (repo / "café.py").write_text("x = 1\n")
    _git(repo, "add", "café.py")
    _git(repo, "commit", "-q", "-m", "non-ascii name")
    script = (
        "import sys; sys.path.insert(0, sys.argv[1]); import branch_diff; "
        "d = branch_diff.read_branch_diff("
        "branch_diff.git_diff_runner(sys.argv[2], ['main...HEAD'])); "
        "print('|'.join(d.files))"
    )
    env = {
        **hermetic_git_env(home=tmp_path),
        "LC_ALL": "C",
        "PYTHONUTF8": "0",
        "PYTHONCOERCECLOCALE": "0",
        "PYTHONIOENCODING": "utf-8",
    }

    done = subprocess.run(
        [sys.executable, "-c", script, str(_LIB_DIR), str(repo)],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )

    assert done.stdout.strip() == "app.py|café.py|docs/note.md", done.stderr


def test_binaries_are_read_until_their_total_would_pass_the_budget(
    repo: Path, monkeypatch
) -> None:
    """In path order, a binary that would push the running total past the
    budget is left out, however small it is; one that lands exactly on the
    budget is read."""
    monkeypatch.setattr(branch_diff, "BINARY_PATCH_TOTAL_BYTES", 3000)
    _add_binaries(repo, {"a.bin": 1000, "b.bin": 2000, "c.bin": 1, "d.bin": 1})

    diff = _read(repo)

    assert diff.omitted_binaries == ("c.bin", "d.bin")
    assert "diff --git a/a.bin b/a.bin" in diff.patch
    assert "diff --git a/b.bin b/b.bin" in diff.patch


def test_a_binary_over_the_budget_does_not_use_up_the_budget_of_a_later_one(
    repo: Path, monkeypatch
) -> None:
    monkeypatch.setattr(branch_diff, "BINARY_PATCH_TOTAL_BYTES", 3000)
    _add_binaries(repo, {"a.bin": 2000, "b.bin": 2000, "c.bin": 1000})

    diff = _read(repo)

    assert diff.omitted_binaries == ("b.bin",)


def test_an_omitted_binary_stays_in_the_file_lists_and_the_numstat(
    tmp_path: Path,
) -> None:
    repo = _binary_branch(tmp_path, None, _MIB + 1)

    diff = _read(repo)

    assert diff.files == ["app.py", _BIG]
    assert diff.added == [_BIG]
    assert f"-\t-\t{_BIG}" in diff.numstat.splitlines()


def test_a_binary_with_a_literal_glob_character_in_its_name_is_omitted_by_name(
    tmp_path: Path,
) -> None:
    repo = _binary_branch(tmp_path, None, _MIB)
    (repo / "[a-z].bin").write_bytes(_bytes(_MIB + 1))
    _git(repo, "--literal-pathspecs", "add", "[a-z].bin")
    _git(repo, "commit", "-q", "-m", "glob name")
    # `big.bin` is within the cap; the glob-named file is not.
    diff = _read(repo)

    assert diff.omitted_binaries == ("[a-z].bin",)
    assert _BIG in diff.patch


def test_a_failed_size_probe_omits_every_binary(tmp_path: Path, monkeypatch) -> None:
    repo = _binary_branch(tmp_path, None, 1024)
    _git_shim(tmp_path, monkeypatch, fail=("cat-file",))

    diff = _read(repo)

    assert diff.omitted_binaries == (_BIG,)
    assert _BIG not in diff.patch
    assert _BIG in diff.files


@pytest.mark.parametrize(
    "probe_output",
    ["0123456789abcdef missing", "garbled", "0123456789abcdef blob twelve", ""],
    ids=["missing-blob", "garbled-line", "non-numeric-size", "no-output"],
)
def test_a_size_probe_answer_that_cannot_be_read_omits_every_binary(
    tmp_path: Path, monkeypatch, probe_output: str
) -> None:
    repo = _binary_branch(tmp_path, None, 1024)
    _git_shim(tmp_path, monkeypatch, reply={"cat-file": probe_output})

    diff = _read(repo)

    assert diff.omitted_binaries == (_BIG,)
    assert _BIG not in diff.patch


def test_a_working_tree_binary_is_omitted_when_git_names_no_top_directory(
    tmp_path: Path, monkeypatch
) -> None:
    repo = _binary_branch(tmp_path, 1024, 1024)
    (repo / _BIG).write_bytes(_bytes(2048))
    _git_shim(tmp_path, monkeypatch, empty=("--show-toplevel",))

    diff = branch_diff.read_branch_diff(branch_diff.git_diff_runner(str(repo), [None]))

    assert diff.omitted_binaries == (_BIG,)


def test_a_binary_with_no_raw_line_counts_as_over_the_cap(
    tmp_path: Path, monkeypatch
) -> None:
    """If `git diff --raw` lists nothing for a binary, its size is unknown, and
    an unknown size is not a small one."""
    repo = _binary_branch(tmp_path, None, 1024)
    _git_shim(tmp_path, monkeypatch, empty=("--raw",))

    diff = _read(repo)

    assert diff.omitted_binaries == (_BIG,)
    assert _BIG not in diff.patch


def test_a_runner_that_cannot_measure_blobs_omits_every_binary() -> None:
    """`run_diff` is the injected seam: a plain callable cannot measure blobs."""

    def run_diff(flags: list[str], pathspec=()) -> str:
        if "--name-status" in flags:
            return "A\0x.bin\0"
        if "--numstat" in flags:
            return "-\t-\tx.bin\0"
        return ""

    diff = branch_diff.read_branch_diff(run_diff)

    assert diff.omitted_binaries == ("x.bin",)


def test_a_working_tree_post_image_is_measured_on_disk(tmp_path: Path) -> None:
    repo = _binary_branch(tmp_path, 1024, 1024)
    (repo / _BIG).write_bytes(_bytes(_MIB + 1))
    working_tree = branch_diff.git_diff_runner(str(repo), [None])

    diff = branch_diff.read_branch_diff(working_tree)

    assert diff.omitted_binaries == (_BIG,)


def test_a_working_tree_post_image_at_the_cap_is_read(tmp_path: Path) -> None:
    repo = _binary_branch(tmp_path, 1024, 1024)
    (repo / _BIG).write_bytes(_bytes(_MIB))
    working_tree = branch_diff.git_diff_runner(str(repo), [None])

    diff = branch_diff.read_branch_diff(working_tree)

    assert diff.omitted_binaries == ()
    assert _BIG in diff.patch


def test_a_working_tree_binary_that_cannot_be_measured_is_omitted(
    tmp_path: Path, monkeypatch
) -> None:
    """The measurement fails with an `OSError` when the file is not where git
    says the repository's top directory is."""
    repo = _binary_branch(tmp_path, 1024, 1024)
    (repo / _BIG).write_bytes(_bytes(2048))
    _git_shim(
        tmp_path,
        monkeypatch,
        reply={"--show-toplevel": str(tmp_path / "elsewhere")},
    )

    diff = branch_diff.read_branch_diff(branch_diff.git_diff_runner(str(repo), [None]))

    assert diff.omitted_binaries == (_BIG,)
    assert _BIG not in diff.patch


def _probe_calls(log: Path) -> list[str]:
    return [line for line in log.read_text().splitlines() if "cat-file" in line]


def test_the_size_probe_batches_every_blob_into_one_git_call(
    tmp_path: Path, monkeypatch
) -> None:
    repo = _binary_branch(tmp_path, None, 1024)
    (repo / "second.bin").write_bytes(_bytes(2048))
    _git(repo, "add", "second.bin")
    _git(repo, "commit", "-q", "-m", "second")
    log = _git_shim(tmp_path, monkeypatch)

    diff = _read(repo)

    assert len(_probe_calls(log)) == 1
    assert diff.omitted_binaries == ()


def test_a_diff_with_no_binary_never_probes_blob_sizes(
    repo: Path, tmp_path_factory, monkeypatch
) -> None:
    log = _git_shim(tmp_path_factory.mktemp("shim"), monkeypatch)

    assert _read(repo).omitted_binaries == ()
    assert _probe_calls(log) == []


def test_an_omission_changes_neither_the_gate_hash_nor_the_run_id(
    tmp_path: Path, monkeypatch
) -> None:
    """The gate hash and the run id name the changeset, not the patch the
    roster reads, so leaving a binary out of the patch must not move them."""
    repo = _binary_branch(tmp_path, None, 2 * _MIB)
    results = {}
    for label, cap in (
        ("capped", branch_diff.BINARY_PATCH_CAP_BYTES),
        ("uncapped", 10**9),
    ):
        monkeypatch.setattr(branch_diff, "BINARY_PATCH_CAP_BYTES", cap)
        gate_hash, diff = pr_review_evidence.read_gate_inputs(str(repo))
        results[label] = (gate_hash, review_run_id.review_run_id(diff.files), diff)

    assert results["capped"][2].omitted_binaries == (_BIG,)
    assert results["uncapped"][2].omitted_binaries == ()
    assert results["capped"][:2] == results["uncapped"][:2]
    assert results["capped"][2].files == results["uncapped"][2].files


def test_preparing_the_gate_resolves_the_gate_file_without_creating_anything(
    repo: Path,
) -> None:
    prepared = pr_review_evidence.prepare_gate(str(repo))

    assert prepared is not None
    assert prepared.gate_file == repo / ".claude" / "memory" / ".pr-review-passed"
    assert not (repo / ".claude").exists()
    assert prepared.diff.files == ["app.py", "docs/note.md"]


# -- git_safe_diff.git_stdout ------------------------------------------------


def test_git_stdout_returns_the_output_of_a_successful_call(repo: Path) -> None:
    assert (
        git_safe_diff.git_stdout(
            repo, ["rev-parse", "--abbrev-ref", "HEAD"], timeout=30
        )
        == "feature\n"
    )


def test_git_stdout_is_none_for_a_non_zero_exit(repo: Path) -> None:
    assert (
        git_safe_diff.git_stdout(repo, ["rev-parse", "no-such-ref"], timeout=30) is None
    )


def test_git_stdout_is_none_when_git_does_not_answer_in_time(
    tmp_path: Path, monkeypatch
) -> None:
    _git_shim(tmp_path, monkeypatch, hang=True)

    assert git_safe_diff.git_stdout(tmp_path, ["status"], timeout=0.2) is None


def test_git_stdout_is_none_for_output_that_is_not_utf8(repo: Path) -> None:
    (repo / "latin1.txt").write_bytes(b"caf\xe9\n")
    _git(repo, "add", "latin1.txt")
    _git(repo, "commit", "-q", "-m", "latin1")

    assert (
        git_safe_diff.git_stdout(repo, ["show", "HEAD:latin1.txt"], timeout=30) is None
    )


def test_git_stdout_is_none_when_git_cannot_be_launched(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))

    assert git_safe_diff.git_stdout(tmp_path, ["status"], timeout=30) is None
