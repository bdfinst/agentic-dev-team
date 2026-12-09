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

_HOOKS_LIB = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
if str(_HOOKS_LIB) not in sys.path:
    sys.path.insert(0, str(_HOOKS_LIB))

import branch_diff  # type: ignore[import-not-found]
import review_roster_coverage  # type: ignore[import-not-found]
from hermetic import hermetic_git_env  # type: ignore[import-not-found]

_required_roster_module = review_roster_coverage._import_required_roster()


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


_CONFIG_DISABLING_SECURITY_REVIEW = json.dumps(
    {"agents": {"security-review": {"enabled": False}}}
)


def _commit_on(repo: Path, branch: str, path: str, content: str) -> None:
    """Commit `path` on `branch`, then return to `feature`."""
    env = hermetic_git_env(home=repo)

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=repo, env=env, check=True)

    git("checkout", "-q", branch)
    (repo / path).write_text(content)
    git("add", path)
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", path)
    git("checkout", "-q", "feature")


def _rebase_feature_onto_main(repo: Path) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "rebase", "-q", "main"],
        cwd=repo,
        env=hermetic_git_env(home=repo),
        check=True,
    )


def test_a_lens_the_merge_base_review_config_disables_is_not_required(
    tmp_path: Path,
) -> None:
    repo = _branch_adding(tmp_path, "a.ts", "v1\n")
    assert "security-review" in _roster(repo)["lenses"]
    _commit_on(repo, "main", "review-config.json", _CONFIG_DISABLING_SECURITY_REVIEW)
    _rebase_feature_onto_main(repo)

    result = _roster(repo)

    assert "security-review" not in result["lenses"]
    assert result["skipped"]["security-review"] == "review-config"


def test_a_review_config_the_branch_adds_does_not_narrow_its_roster(
    tmp_path: Path,
) -> None:
    repo = _branch_adding(tmp_path, "a.ts", "v1\n")
    _commit_on(repo, "feature", "review-config.json", _CONFIG_DISABLING_SECURITY_REVIEW)

    assert "security-review" in _roster(repo)["lenses"]


def test_an_uncommitted_review_config_does_not_narrow_the_roster(
    tmp_path: Path,
) -> None:
    repo = _branch_adding(tmp_path, "a.ts", "v1\n")
    (repo / "review-config.json").write_text(_CONFIG_DISABLING_SECURITY_REVIEW)

    assert "security-review" in _roster(repo)["lenses"]


def test_a_malformed_review_config_disables_nothing(tmp_path: Path) -> None:
    repo = _branch_adding(tmp_path, "a.ts", "v1\n")
    expected = _roster(repo)["lenses"]
    _commit_on(repo, "main", "review-config.json", "{not json")
    _rebase_feature_onto_main(repo)

    assert _roster(repo)["lenses"] == expected


def test_an_unreadable_registry_yields_no_roster(monkeypatch) -> None:
    monkeypatch.setattr(
        _required_roster_module.select_lenses,
        "resolve_lenses",
        lambda *a, **k: (["security-review"], ["unreadable-registry: gone"]),
    )

    assert (
        _required_roster_module.required_roster(["a.ts"], ["a.ts"], "1\t0\ta.ts\n", "")
        is None
    )


def test_an_empty_roster_for_a_non_empty_diff_is_unresolvable(monkeypatch) -> None:
    monkeypatch.setattr(
        _required_roster_module,
        "required_roster",
        lambda *a, **k: {"lenses": [], "skipped": {}},
    )
    diff = branch_diff.BranchDiff(["a.ts"], ["a.ts"], "1\t0\ta.ts\n", "")

    assert review_roster_coverage.roster_for(diff, None) is None


def test_a_non_ascii_path_reaches_the_roster_unquoted(tmp_path: Path) -> None:
    repo = _branch_adding(tmp_path, "src/café.ts", "v1\n")

    diff = branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )

    assert diff.files == ["src/café.ts"]


def test_a_code_file_renamed_to_markdown_still_counts_as_code(tmp_path: Path) -> None:
    repo = _branch_adding(tmp_path, "src/auth.py", "def check():\n    return 1\n")
    env = hermetic_git_env(home=repo)
    subprocess.run(["git", "branch", "-q", "-f", "main"], cwd=repo, env=env, check=True)
    (repo / "docs").mkdir()
    subprocess.run(
        ["git", "mv", "src/auth.py", "docs/auth.md"], cwd=repo, env=env, check=True
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "-q",
            "-m",
            "mv",
        ],
        cwd=repo,
        env=env,
        check=True,
    )

    diff = branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )

    assert sorted(diff.files) == ["docs/auth.md", "src/auth.py"]


def test_a_binary_diff_attribute_does_not_hide_the_patch(tmp_path: Path) -> None:
    repo = _branch_adding(tmp_path, "src/app.py", "import os\n")
    (repo / ".git" / "info").mkdir(parents=True, exist_ok=True)
    (repo / ".git" / "info" / "attributes").write_text("* -diff\n")

    diff = branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )

    assert "+import os" in diff.patch


def test_a_config_main_adds_after_the_branch_point_is_not_read_yet(
    tmp_path: Path,
) -> None:
    repo = _branch_adding(tmp_path, "a.ts", "v1\n")
    _commit_on(repo, "main", "review-config.json", _CONFIG_DISABLING_SECURITY_REVIEW)

    assert "security-review" in _roster(repo)["lenses"]


def test_a_zero_context_setting_does_not_strip_the_patch(tmp_path: Path) -> None:
    repo = _branch_adding(tmp_path, "src/app.py", "a = 1\nb = 2\nc = 3\n")
    env = hermetic_git_env(home=repo)
    subprocess.run(["git", "branch", "-q", "-f", "main"], cwd=repo, env=env, check=True)
    _commit_on(repo, "feature", "src/app.py", "a = 1\nb = 20\nc = 3\n")
    subprocess.run(
        ["git", "config", "diff.context", "0"], cwd=repo, env=env, check=True
    )

    diff = branch_diff.read_branch_diff(
        branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
    )

    assert "\n a = 1\n" in diff.patch


# -- A binary left out of the patch turns the diff-signal gate off ----------

_TWO_MIB = 2 * 1024 * 1024
# Large enough to miss the change-size fast path, so only the diff-signal gate
# can narrow the roster.
_COMMENT_ONLY_APP = "".join(f"# comment {i}\n" for i in range(600)) + "x = 1\n"


def _comment_only_branch(tmp_path: Path, binary_size: int | None) -> Path:
    """`feature` adds comment lines to `app.py` and, when `binary_size` is
    given, a `big.bin` of that many NUL bytes."""
    repo = _branch_adding(tmp_path, "app.py", "x = 1\n")
    env = hermetic_git_env(home=repo)
    subprocess.run(["git", "branch", "-q", "-f", "main"], cwd=repo, env=env, check=True)
    (repo / "app.py").write_text(_COMMENT_ONLY_APP)
    paths = ["app.py"]
    if binary_size is not None:
        (repo / "big.bin").write_bytes(b"\x00" * binary_size)
        paths.append("big.bin")
    subprocess.run(["git", "add", *paths], cwd=repo, env=env, check=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "c"],
        cwd=repo,
        env=env,
        check=True,
    )
    return repo


def _cli(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["python3", str(_SCRIPT), "--since", "main"],
        cwd=str(repo),
        env=hermetic_git_env(home=repo),
        capture_output=True,
        text=True,
        check=False,
    )


def test_without_a_binary_the_diff_signal_gate_skips_lenses(tmp_path: Path) -> None:
    repo = _comment_only_branch(tmp_path, None)

    done = _cli(repo)

    assert done.returncode == 0, done.stderr
    skipped = json.loads(done.stdout)["skipped"]
    assert set(skipped.values()) == {_required_roster_module.GATE_DIFF_SIGNAL}
    assert done.stderr == ""


def test_an_omitted_binary_turns_the_diff_signal_gate_off_and_the_cli_says_so(
    tmp_path: Path,
) -> None:
    repo = _comment_only_branch(tmp_path, _TWO_MIB)

    done = _cli(repo)

    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["skipped"] == {}
    assert done.stderr == (
        "diff-signal gate not applied: 1 binary file(s) over 1 MiB omitted: big.bin\n"
    )


def test_roster_for_skips_no_lens_under_the_diff_signal_gate_for_an_omitted_binary(
    tmp_path: Path,
) -> None:
    (tmp_path / "capped").mkdir()
    (tmp_path / "plain").mkdir()
    capped = _comment_only_branch(tmp_path / "capped", _TWO_MIB)
    plain = _comment_only_branch(tmp_path / "plain", None)

    def roster(repo: Path) -> list[str]:
        diff = branch_diff.read_branch_diff(
            branch_diff.git_diff_runner(str(repo), ["main...HEAD"])
        )
        return review_roster_coverage.roster_for(diff, str(repo))

    assert {"arch-review", "concurrency-review"} <= set(roster(capped))
    assert not {"arch-review", "concurrency-review"} & set(roster(plain))


def test_the_cli_fails_when_a_non_empty_diff_leaves_no_lens(
    monkeypatch, capsys
) -> None:
    diff = branch_diff.BranchDiff(["a.ts"], ["a.ts"], "1\t0\ta.ts\n", "")
    monkeypatch.setattr(
        _required_roster_module,
        "required_roster",
        lambda *a, **k: {"lenses": [], "skipped": {}},
    )
    monkeypatch.setattr(
        _required_roster_module.branch_diff, "read_branch_diff", lambda runner: diff
    )

    assert _required_roster_module.main(["--since", "main"]) == 1
    assert "the lens roster could not be computed" in capsys.readouterr().err
