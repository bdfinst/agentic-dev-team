"""The live gate's grade step turns "no pair was graded" into a skip, not a pass or a failure."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

from _repo_root import REPO_ROOT

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "agent-eval.yml"
BLOCK_START = "# Exit 3 means no pair was graded"
BLOCK_END = 'exit "$grade_status"'
# Prints the same `harness_errors=N` line the real grader prints (asserted in
# test_eval_grader.py); argv ends with the error count and the exit status.
STUB_GRADER = """\
import sys
print("grader output line")
if int(sys.argv[-2]):
    print(f"harness_errors={sys.argv[-2]}")
sys.exit(int(sys.argv[-1]))
"""


def _grade_step_script() -> str:
    text = WORKFLOW.read_text(encoding="utf-8")
    start = text.index(BLOCK_START)
    end = text.index(BLOCK_END, start) + len(BLOCK_END)
    return textwrap.dedent(text[start:end])


def _run_step(
    tmp_path, grader_exit: int, errors: int = 0
) -> subprocess.CompletedProcess:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "eval_grade.py").write_text(STUB_GRADER, encoding="utf-8")
    (tmp_path / "actuals.json").write_text("{}", encoding="utf-8")
    script = _grade_step_script().replace(
        '--only "$ONLY"', f'--only "$ONLY" {errors} {grader_exit}'
    )
    assert f"{errors} {grader_exit}" in script
    # `python3` in the step is the interpreter running these tests.
    script = script.replace("python3 ", f"{sys.executable} ")
    return subprocess.run(
        ["bash", "-e", "-c", script],
        cwd=tmp_path,
        env={**os.environ, "ONLY": "x"},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_no_graded_pair_is_a_skip_warning_that_names_the_error_count(tmp_path):
    result = _run_step(tmp_path, 3, errors=4)

    assert result.returncode == 0, result.stderr
    assert (
        "::warning title=live eval graded no pair::4 harness error(s)" in result.stdout
    )


def test_a_partial_dispatch_failure_warns_and_still_passes(tmp_path):
    result = _run_step(tmp_path, 0, errors=2)

    assert result.returncode == 0, result.stderr
    assert "::warning title=live eval had harness errors::2 pair(s)" in result.stdout
    assert "graded no pair" not in result.stdout


def test_a_clean_pass_raises_no_warning(tmp_path):
    result = _run_step(tmp_path, 0, errors=0)

    assert result.returncode == 0, result.stderr
    assert "::warning" not in result.stdout


def test_a_regression_with_harness_errors_still_fails_the_step(tmp_path):
    result = _run_step(tmp_path, 1, errors=2)

    assert result.returncode == 1
    assert "graded no pair" not in result.stdout


def test_grader_output_still_reaches_the_log(tmp_path):
    result = _run_step(tmp_path, 0, errors=1)

    assert "grader output line" in result.stdout


@pytest.mark.parametrize("grader_exit", [2])
def test_a_usage_error_passes_through(tmp_path, grader_exit):
    result = _run_step(tmp_path, grader_exit)

    assert result.returncode == grader_exit
    assert "graded no pair" not in result.stdout


def test_the_scope_reaches_the_grader_through_env_not_inline_expression():
    text = _grade_step_script()

    assert '--only "$ONLY"' in text
    assert "${{" not in text


def test_the_live_grade_is_limited_to_the_blocks_the_dispatch_writes():
    assert "--blocks agents,skills" in _grade_step_script()
