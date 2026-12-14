"""`review_run_id`: the one review run-id hash, in its function and CLI forms."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_PLUGIN = _REPO_ROOT / "plugins" / "dev-team"
_SCRIPT = _PLUGIN / "hooks" / "lib" / "review_run_id.py"

for _lib in (_PLUGIN / "tests" / "lib", _PLUGIN / "hooks" / "lib"):
    if str(_lib) not in sys.path:
        sys.path.insert(0, str(_lib))

import pr_review_evidence  # type: ignore[import-not-found]
import review_run_id  # type: ignore[import-not-found]
from hermetic import hermetic_git_env  # type: ignore[import-not-found]

_HEX16 = re.compile(r"[0-9a-f]{16}")


def _cli(*args: str, stdin: str = "", cwd: Path | None = None):
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        input=stdin,
        cwd=str(cwd) if cwd else None,
        env=hermetic_git_env(home=cwd or _REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_id_is_independent_of_path_order() -> None:
    assert review_run_id.review_run_id(["b.py", "a.py"]) == review_run_id.review_run_id(
        ["a.py", "b.py"]
    )


def test_the_id_is_sixteen_lowercase_hex_characters() -> None:
    assert _HEX16.fullmatch(review_run_id.review_run_id(["a.py"]))


def test_the_id_equals_the_shell_recipe_step_6a_used_before() -> None:
    # printf '%s\n' b.py a.py a.py | sort | sha256sum | cut -c1-16
    assert review_run_id.review_run_id(["b.py", "a.py", "a.py"]) == "a4a661e222d681ec"


def test_list_mode_hashes_the_paths_on_stdin() -> None:
    result = _cli(stdin="b.py\na.py\na.py\n")

    assert result.returncode == 0, result.stderr
    assert result.stdout == "a4a661e222d681ec\n"


def test_list_mode_exits_one_with_one_line_on_empty_input() -> None:
    result = _cli(stdin="")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.count("\n") == 1
    assert "no file paths on stdin" in result.stderr


@pytest.mark.parametrize(
    "stdin", ["\n\n", "   \n\t\n", " \n"], ids=["newlines", "whitespace", "space"]
)
def test_list_mode_with_only_blank_lines_exits_one(stdin: str) -> None:
    result = _cli(stdin=stdin)

    assert result.returncode == 1
    assert result.stdout == ""
    assert "no file paths on stdin" in result.stderr


def test_list_mode_ignores_blank_lines_between_paths() -> None:
    assert _cli(stdin="b.py\n\na.py\n").stdout == _cli(stdin="a.py\nb.py\n").stdout


@pytest.fixture
def branch_repo(tmp_path: Path) -> Path:
    """`main` with one commit, then `feature` adding `b.py` and `a.py`."""
    env = hermetic_git_env(home=tmp_path)

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
            cwd=tmp_path,
            env=env,
            check=True,
        )

    git("init", "-q", "-b", "main")
    (tmp_path / "base.txt").write_text("base\n")
    git("add", "base.txt")
    git("commit", "-q", "-m", "initial")
    git("checkout", "-q", "-b", "feature")
    for name in ("b.py", "a.py"):
        (tmp_path / name).write_text("x = 1\n")
    git("add", "a.py", "b.py")
    git("commit", "-q", "-m", "feature work")
    return tmp_path


def test_branch_diff_mode_prints_the_id_the_gate_writer_computes(
    branch_repo: Path,
) -> None:
    result = _cli("--branch-diff", cwd=branch_repo)

    diff = pr_review_evidence.read_gate_inputs(str(branch_repo)).diff
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == review_run_id.review_run_id(diff.files)
    assert sorted(diff.files) == ["a.py", "b.py"]


def test_branch_diff_mode_exits_one_when_the_branch_diff_cannot_be_read(
    tmp_path: Path,
) -> None:
    result = _cli("--branch-diff", cwd=tmp_path)

    assert result.returncode == 1
    assert "could not compute the branch diff" in result.stderr


def test_branch_diff_mode_exits_one_on_a_branch_with_no_changes(
    branch_repo: Path,
) -> None:
    subprocess.run(
        ["git", "branch", "-q", "-f", "main", "feature"],
        cwd=branch_repo,
        env=hermetic_git_env(home=branch_repo),
        check=True,
    )

    result = _cli("--branch-diff", cwd=branch_repo)

    assert result.returncode == 1
    assert result.stdout == ""
    assert "could not compute the branch diff" in result.stderr


_BASH_BLOCK = re.compile(r"```bash\n(.*?)```", re.DOTALL)
_RUN_ID_LINE = re.compile(r"^RUN_ID=.*$", re.MULTILINE)


def _documented_run_id_lines(markdown: Path) -> list[tuple[str, str]]:
    """Each `RUN_ID=` line in a bash block of `markdown`, paired with the
    paragraph that introduces the block."""
    text = markdown.read_text(encoding="utf-8")
    return [
        (text[: block.start()].rstrip().rsplit("\n\n", 1)[-1], line)
        for block in _BASH_BLOCK.finditer(text)
        for line in _RUN_ID_LINE.findall(block.group(1))
    ]


def test_only_review_run_id_py_defines_the_run_id_hash() -> None:
    definers = [
        path.relative_to(_PLUGIN).as_posix()
        for path in sorted(_PLUGIN.rglob("*.py"))
        if not {"tests", "node_modules"} & set(path.relative_to(_PLUGIN).parts)
        and re.search(
            r"^\s*def \w*run_id\w*\(files\b", path.read_text("utf-8"), re.MULTILINE
        )
    ]

    assert definers == ["hooks/lib/review_run_id.py"]


def test_every_documented_run_id_comes_from_review_run_id_py() -> None:
    lines = [
        line
        for markdown in sorted(_PLUGIN.rglob("*.md"))
        if "node_modules" not in markdown.parts
        for _, line in _documented_run_id_lines(markdown)
    ]

    assert lines
    assert [line for line in lines if "/hooks/lib/review_run_id.py" not in line] == []


@pytest.mark.parametrize(
    ("condition", "hashed_files"),
    [("When step 9 will run", ["a.py", "b.py"]), ("Otherwise", ["base.txt"])],
    ids=[
        "step-9-will-run-hashes-the-branch-diff",
        "otherwise-hashes-the-listed-target-files",
    ],
)
def test_step_6a_picks_the_run_id_mode_by_whether_step_9_will_run(
    condition: str, hashed_files: list[str], branch_repo: Path
) -> None:
    skill = _PLUGIN / "skills" / "code-review" / "SKILL.md"
    [line] = [
        line for intro, line in _documented_run_id_lines(skill) if condition in intro
    ]

    result = subprocess.run(
        [
            "bash",
            "-c",
            line.replace("<target files>", "base.txt") + '\nprintf %s "$RUN_ID"',
        ],
        cwd=branch_repo,
        env={
            **hermetic_git_env(home=branch_repo),
            "CLAUDE_PLUGIN_ROOT": str(_PLUGIN),
        },
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == review_run_id.review_run_id(hashed_files)
