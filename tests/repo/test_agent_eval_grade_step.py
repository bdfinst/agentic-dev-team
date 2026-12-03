"""The live gate's grade step turns "no pair was graded" into a skip, not a pass or a failure."""

from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

from _repo_root import REPO_ROOT

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "agent-eval.yml"
BLOCK_START = "# Exit 3 means no pair was graded"
BLOCK_END = 'exit "$grade_status"'
STUB_GRADER = """\
import sys
print("  ! a::b: no_output")
sys.exit(int(sys.argv[-1]))
"""


def _grade_step_script() -> str:
    text = WORKFLOW.read_text(encoding="utf-8")
    start = text.index(BLOCK_START)
    end = text.index(BLOCK_END, start) + len(BLOCK_END)
    return textwrap.dedent(text[start:end]).replace("${{ steps.scope.outputs.only }}", "x")


def _run_step(tmp_path, grader_exit: int) -> subprocess.CompletedProcess:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "eval_grade.py").write_text(STUB_GRADER, encoding="utf-8")
    (tmp_path / "actuals.json").write_text("{}", encoding="utf-8")
    script = _grade_step_script().replace('--only "x"', f'--only "x" {grader_exit}')
    # `python3` in the step is the interpreter running these tests.
    script = script.replace("python3 ", f"{sys.executable} ")
    return subprocess.run(
        ["bash", "-e", "-c", script],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_no_graded_pair_is_a_skip_warning_that_names_the_error_count(tmp_path):
    result = _run_step(tmp_path, 3)

    assert result.returncode == 0, result.stderr
    assert "::warning title=live eval graded no pair::1 harness error(s)" in result.stdout


@pytest.mark.parametrize("grader_exit", [0, 1, 2])
def test_every_other_grader_status_passes_through(tmp_path, grader_exit):
    result = _run_step(tmp_path, grader_exit)

    assert result.returncode == grader_exit
    assert "graded no pair" not in result.stdout
