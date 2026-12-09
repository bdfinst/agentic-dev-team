"""Content checks for stryker-xunit-v2-shim/SKILL.md.

Covers the read-before-edit preamble, the canonical bash invocations that exist
to cut command-retry churn, and the operator remediation gate. The canonical
shim and no-shim-floor commands are run through
`hooks/stryker_xunit_shim_guard.py`; the gate's choices and its guard hook are
compared with `hooks/lib/xunit_v3_operator_gate.py` and `settings.json`.
"""

from __future__ import annotations

import itertools
import json
import re
import subprocess
import sys

from skill_doc_helpers import PLUGIN_ROOT

from _repo_root import REPO_ROOT

_LIB_DIR = PLUGIN_ROOT / "hooks" / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

import xunit_v3_operator_gate

GUARD = PLUGIN_ROOT / "hooks" / "stryker_xunit_shim_guard.py"
_GUARD_TIMEOUT_SECONDS = 30
_V3_CSPROJ = (
    '<Project><ItemGroup><PackageReference Include="xunit.v3" /></ItemGroup></Project>'
)
_V2_SHIM_CSPROJ = (
    '<Project><ItemGroup><PackageReference Include="xunit" /></ItemGroup></Project>'
)
_TEST_PROJECT = "Acme.Tests"

SKILL = (
    REPO_ROOT / "plugins" / "dev-team" / "skills" / "stryker-xunit-v2-shim" / "SKILL.md"
)


def _text() -> str:
    return SKILL.read_text(encoding="utf-8")


def test_read_before_edit_list_names_all_three_artifacts_together() -> None:
    text = _text()
    for phrase in ("mutant-survivors report", "shim config", "step files"):
        assert phrase in text, f"read-before-edit list is missing {phrase!r}"

    idx1 = text.index("mutant-survivors report")
    idx2 = text.index("shim config")
    idx3 = text.index("step files")
    span_start = min(idx1, idx2, idx3)
    span_end = max(idx1, idx2, idx3)
    assert span_end - span_start < 500, (
        "the three read-before-edit items should be co-located in one list, "
        "not scattered across the file"
    )


# --- canonical bash invocations (#1777) -------------------------------------
#
# The churn this cuts was measured, not guessed: 25 retried bash commands and 26
# Bash tool errors against this skill's workflow, with zero repeated verify runs
# ruling out a test-retry loop. The value is entirely in the commands being
# present, correct, and pasteable.


def _bash_blocks() -> list[str]:
    return re.findall(r"```bash\n(.*?)```", _text(), re.DOTALL)


def _cd_then_stryker_pairs() -> set[tuple[str, str]]:
    """The distinct `(cd line, dotnet-stryker line)` adjacent command lines."""
    pairs: set[tuple[str, str]] = set()
    for block in _bash_blocks():
        lines = [
            line
            for line in block.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        pairs |= {
            (cd, run)
            for cd, run in itertools.pairwise(lines)
            if cd.startswith("cd tests/") and run.startswith("dotnet-stryker")
        }
    return pairs


def _guard_exit_code(tmp_path, command: str) -> tuple[int, str]:
    """Run the guard hook on `command` in a repo holding a xunit.v3 project and
    its v2 shim; return its exit code and stdout."""
    real = tmp_path / "tests" / _TEST_PROJECT
    shim = tmp_path / "tests" / f"{_TEST_PROJECT}.Mutation"
    real.mkdir(parents=True, exist_ok=True)
    shim.mkdir(parents=True, exist_ok=True)
    (real / f"{_TEST_PROJECT}.csproj").write_text(_V3_CSPROJ, encoding="utf-8")
    (shim / f"{_TEST_PROJECT}.Mutation.csproj").write_text(
        _V2_SHIM_CSPROJ, encoding="utf-8"
    )
    payload = {
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "cwd": str(tmp_path),
    }
    proc = subprocess.run(
        [sys.executable, str(GUARD)],
        input=json.dumps(payload),
        env={
            "PATH": "/usr/bin:/bin",
            "PYTHONDONTWRITEBYTECODE": "1",
            "DEV_TEAM_STRYKER_NET_VERSION": "4.16.0",
        },
        capture_output=True,
        text=True,
        timeout=_GUARD_TIMEOUT_SECONDS,
        check=False,
    )
    return proc.returncode, proc.stdout


def _command(cd: str, run: str) -> str:
    return f"{cd} && {run}".replace("<TestProject>", _TEST_PROJECT)


def test_the_one_correct_mutation_run_passes_the_guard_from_the_shim_dir(
    tmp_path,
) -> None:
    ((cd, run),) = [
        pair for pair in _cd_then_stryker_pairs() if pair[1] == "dotnet-stryker"
    ]
    assert cd.endswith(".Mutation")
    assert _guard_exit_code(tmp_path, _command(cd, run)) == (0, "")
    real_dir_run = _command(cd.removesuffix(".Mutation"), run)
    assert _guard_exit_code(tmp_path, real_dir_run)[0] == 2


def test_the_no_shim_floor_command_passes_the_guard_only_with_its_runner_flag(
    tmp_path,
) -> None:
    ((cd, run),) = [pair for pair in _cd_then_stryker_pairs() if "-t mtp" in pair[1]]
    assert _guard_exit_code(tmp_path, _command(cd, run)) == (0, "")
    assert _guard_exit_code(tmp_path, _command(cd, run.split(" -t ")[0]))[0] == 2


# contract-pin: command: runnable dotnet-stryker examples never offer --coverage-analysis, which dotnet-stryker rejects as an unknown option; stryker_xunit_shim_guard.py's floor instruction sets it in stryker-config.json instead
def test_coverage_analysis_is_never_offered_as_a_cli_flag() -> None:
    # It is config-file-only in Stryker.NET; presenting it as a flag manufactures
    # exactly the failed-command-then-retry cycle #1777 measured. It may appear
    # only inside the don't-do-this table.
    for block in _bash_blocks():
        assert "--coverage-analysis" not in block, (
            "a runnable example offers --coverage-analysis, which does not exist"
        )


# contract-pin: command: dotnet-stryker --solution is the flag the Don't table says never to pass; stryker_xunit_shim_guard.py blocks the solution-mode run it causes
def test_the_wrong_forms_table_shows_the_solution_flag_as_a_dont() -> None:
    assert re.search(r"^\| `dotnet-stryker --solution ", _text(), re.MULTILINE)


# --- operator remediation gate (#1791) --------------------------------------


# contract-pin: anchor: Step 1a heading, the operator consent gate the model follows before any dotnet-stryker run; agents/mutation-kill.md sends the agent to this step
def test_operator_gate_step_is_documented() -> None:
    assert re.search(r"^### Step 1a \u2014 Operator gate", _text(), re.MULTILINE), (
        "the always-ask operator gate step is missing"
    )


def _step_1a_section() -> str:
    text = _text()
    return text.split("### Step 1a", 1)[1].split("### Step 2", 1)[0]


def test_gate_choice_table_lists_the_choices_the_operator_gate_accepts() -> None:
    documented = re.findall(r"^\| `(\w+)` \|", _step_1a_section(), re.MULTILINE)
    assert tuple(documented) == xunit_v3_operator_gate.VALID_CHOICES


def test_step_1a_names_the_guard_hook_that_exists_and_is_registered() -> None:
    names = set(re.findall(r"`(\w+\.py)`", _step_1a_section()))
    assert "stryker_xunit_shim_guard.py" in names
    assert (PLUGIN_ROOT / "hooks" / "stryker_xunit_shim_guard.py").is_file()
    settings = json.loads((PLUGIN_ROOT / "settings.json").read_text(encoding="utf-8"))
    registered = [
        hook["command"]
        for group in settings["hooks"]["PreToolUse"]
        for hook in group["hooks"]
    ]
    assert "sh hooks/py.sh hooks/stryker_xunit_shim_guard.py" in registered


# contract-pin: command: operator consent gate (Step 1a) the model follows: the operator, not the agent, picks the remediation before dotnet-stryker runs
def test_the_skill_no_longer_tells_the_agent_to_decide_alone() -> None:
    # The pre-#1791 text said to "say so and stop rather than forcing it" on a
    # heavy AutoFixture suite -- i.e. the agent silently picking one of the four
    # options. That instruction must not come back.
    text = _text()
    assert "stop rather than forcing it" not in text
    assert "it is theirs to pick" in text
