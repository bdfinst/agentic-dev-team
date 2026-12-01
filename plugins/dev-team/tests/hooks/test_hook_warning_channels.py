"""Warning-channel gate for the `PreToolUse` hooks.

On exit 0 the model never sees plain text, so a warning that should reach it is
one JSON object on stdout: the firing event, the warning in `additionalContext`,
and `systemMessage` only when the developer should see it too. Every registered
`PreToolUse` hook declares at least one non-block run in
`hook_cases.NON_BLOCK_CASES`; each run must write exactly its declared warning,
or nothing. The helper tests pin the cap, the once-per-key suppression and the
fail-open state; the hook tests pin each row's frequency.
"""

from __future__ import annotations

import json
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import pytest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))
_LIB_DIR = _TESTS_DIR.parents[1] / "hooks" / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

import hook_output  # type: ignore[import-not-found]
from hook_cases import (  # type: ignore[import-not-found]
    _LEDGER,
    NON_BLOCK_CASES,
    PLUGIN_ROOT,
    REGISTRY,
    HookResult,
    Invocation,
    NonBlockCase,
    Sandbox,
    _bash_call,
    _destructive_outside_careful_mode,
    _grep_in_a_codegraph_project,
    _plan_write_with_check_off,
    _protected_config_write,
    _repeated_command,
    _verify_command_with_threshold_zero,
)

_CAP = 10_000
_REGISTRATION_FILES = (
    PLUGIN_ROOT / "hooks" / "hooks.json",
    PLUGIN_ROOT / "settings.json",
)
_PERMISSION_KEYS = {"permissionDecision", "permissionDecisionReason", "decision"}


@pytest.fixture(autouse=True)
def _no_pending_findings():
    hook_output._pending.clear()
    yield
    hook_output._pending.clear()


def _pre_tool_use_hooks(registration: Path) -> set[str]:
    events = json.loads(registration.read_text(encoding="utf-8"))["hooks"]
    return {
        Path(part).name
        for group in events["PreToolUse"]
        for hook in group["hooks"]
        for part in hook["command"].replace('"', "").split()
        if part.endswith(".py")
    }


def _delivered(result: HookResult) -> dict:
    """The one JSON object a hook wrote to stdout."""
    assert result.stdout.endswith("\n") and result.stdout.count("\n") == 1, (
        result.stdout
    )
    return json.loads(result.stdout)


def _warning_of(result: HookResult) -> str:
    return _delivered(result)["hookSpecificOutput"]["additionalContext"]


def _as(invocation: Invocation, **payload: object) -> Invocation:
    return replace(invocation, payload={**invocation.payload, **payload})


# ---------------------------------------------------------------------------
# Every PreToolUse hook declares a non-block run, and each run is as declared
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("registration", _REGISTRATION_FILES, ids=lambda p: p.name)
def test_every_pre_tool_use_hook_declares_a_non_block_case(registration: Path) -> None:
    hooks = _pre_tool_use_hooks(registration)

    assert sorted(hooks - NON_BLOCK_CASES.keys()) == []
    assert all(NON_BLOCK_CASES[hook] for hook in hooks)


@pytest.mark.parametrize(
    ("hook", "case"),
    [
        pytest.param(hook, case, id=f"{hook.removesuffix('.py')}:{case.rule}")
        for hook, cases in NON_BLOCK_CASES.items()
        for case in cases
    ],
)
def test_a_non_block_run_writes_its_declared_warning_or_nothing(
    hook: str, case: NonBlockCase, tmp_path: Path
) -> None:
    sandbox = Sandbox(tmp_path)

    result = sandbox.run(hook, case.arrange(sandbox))

    label = f"{hook} [{case.rule}]"
    assert (result.returncode, result.stderr) == (0, ""), label
    if case.warning is None:
        assert result.stdout == "", label
        return
    output = _delivered(result)
    context = output["hookSpecificOutput"]
    assert set(output) == (
        {"hookSpecificOutput", "systemMessage"} if case.user else {"hookSpecificOutput"}
    ), label
    assert set(context) == {"hookEventName", "additionalContext"}, label
    assert context["hookEventName"] == case.event, label
    assert context["additionalContext"] == case.warning, label
    assert len(context["additionalContext"]) < _CAP, label
    assert not _PERMISSION_KEYS & (set(output) | set(context)), label
    if case.user:
        assert output["systemMessage"] == case.warning, label


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "arrange", [_protected_config_write, _destructive_outside_careful_mode]
)
def test_a_confirm_warning_says_it_did_not_hold_the_action(
    arrange, tmp_path: Path
) -> None:
    sandbox = Sandbox(tmp_path)
    hook = (
        "pre_tool_guard.py"
        if arrange is _protected_config_write
        else "destructive_guard.py"
    )

    warning = _warning_of(sandbox.run(hook, arrange(sandbox)))

    assert "was not held" in warning
    assert "Tell the user what changed" in warning


def test_verify_guard_at_threshold_zero_is_silent_and_still_records_the_warn_event(
    tmp_path: Path,
) -> None:
    sandbox = Sandbox(tmp_path)

    result = sandbox.run(
        "verify_guard.py", _verify_command_with_threshold_zero(sandbox)
    )

    assert result == HookResult(0, "", "")
    rows = [
        json.loads(line)
        for line in (sandbox.project / _LEDGER).read_text(encoding="utf-8").splitlines()
    ]
    assert [(row["hook"], row["decision"]) for row in rows] == [
        ("verify_guard", "warn")
    ]


def test_bash_retry_guard_warns_once_per_command_per_session(tmp_path: Path) -> None:
    sandbox = Sandbox(tmp_path)
    first = _repeated_command(sandbox)

    delivered = sandbox.run("bash_retry_guard.py", first)
    repeated = sandbox.run("bash_retry_guard.py", first)
    other_command = sandbox.run(
        "bash_retry_guard.py",
        _bash_call("npm ci", env={"DEV_TEAM_BASH_RETRY_THRESHOLD": "1"}),
    )
    other_session = sandbox.run("bash_retry_guard.py", _as(first, session_id="other"))

    assert "bash-retry-guard" in _warning_of(delivered)
    assert repeated == HookResult(0, "", "")
    assert "bash-retry-guard" in _warning_of(other_command)
    assert "bash-retry-guard" in _warning_of(other_session)


def test_a_second_agent_is_still_warned(tmp_path: Path) -> None:
    sandbox = Sandbox(tmp_path)
    first = _as(_repeated_command(sandbox), agent_id="agent-a")

    one = sandbox.run("bash_retry_guard.py", first)
    same_agent_again = sandbox.run("bash_retry_guard.py", first)
    another = sandbox.run("bash_retry_guard.py", _as(first, agent_id="agent-b"))

    assert "bash-retry-guard" in _warning_of(one)
    assert same_agent_again.stdout == ""
    assert "bash-retry-guard" in _warning_of(another)


@pytest.mark.parametrize(
    ("hook", "arrange"),
    [
        ("code_intelligence_nudge.py", _grep_in_a_codegraph_project),
        ("feature_record_guard.py", _plan_write_with_check_off),
    ],
)
def test_a_once_per_session_warning_repeats_only_in_a_new_session(
    hook: str, arrange, tmp_path: Path
) -> None:
    sandbox = Sandbox(tmp_path)
    invocation = arrange(sandbox)

    first = sandbox.run(hook, invocation)
    repeated = sandbox.run(hook, invocation)
    new_session = sandbox.run(hook, _as(invocation, session_id="another-session"))

    assert _warning_of(first)
    assert repeated == HookResult(0, "", "")
    assert _warning_of(new_session) == _warning_of(first)


def test_the_smoke_gate_blocks_a_whole_scope_run_without_jq_on_path(
    tmp_path: Path,
) -> None:
    sandbox = Sandbox(tmp_path)
    no_tools = tmp_path / "empty-bin"
    no_tools.mkdir()
    assert shutil.which("jq", path=str(no_tools)) is None
    case = next(
        case
        for case in REGISTRY["mutation_testing_smoke_gate.py"]
        if case.rule == "mutation-smoke-report-missing"
    )
    with_jq = sandbox.run("mutation_testing_smoke_gate.py", case.arrange(sandbox))

    without_jq = sandbox.run(
        "mutation_testing_smoke_gate.py",
        replace(case.arrange(sandbox), env={"PATH": str(no_tools)}),
    )

    assert with_jq.returncode == 2
    assert without_jq == with_jq


# ---------------------------------------------------------------------------
# The helper
# ---------------------------------------------------------------------------


def _payload(cwd: Path, session_id: str = "s1", agent_id: str = "") -> dict:
    return {"cwd": str(cwd), "session_id": session_id, "agent_id": agent_id}


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A directory outside any git repository, so state lands under it."""
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    return tmp_path


def _emitted(capsys: pytest.CaptureFixture[str]) -> dict | None:
    out = capsys.readouterr().out
    return json.loads(out) if out else None


def test_one_advice_is_one_json_object_naming_the_event(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.advise("PostToolUse", ["first", "second"])
    hook_output.emit_advice()

    assert _emitted(capsys) == {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": "first\nsecond",
        }
    }


def test_nothing_queued_writes_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    hook_output.emit_advice()

    assert capsys.readouterr().out == ""


def test_only_a_finding_for_the_user_sets_the_system_message(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.advise("PreToolUse", ["for the model"])
    hook_output.advise("PreToolUse", ["for both"], notify_user=True)
    hook_output.emit_advice()

    output = _emitted(capsys)
    assert (
        output["hookSpecificOutput"]["additionalContext"] == "for the model\nfor both"
    )
    assert output["systemMessage"] == "for both"


def test_emit_json_writes_one_object_on_one_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.emit_json({"systemMessage": "x"})

    assert capsys.readouterr().out == '{"systemMessage": "x"}\n'


@pytest.mark.parametrize("length", [1, 9_999])
def test_a_warning_under_the_cap_is_delivered_whole(
    length: int, capsys: pytest.CaptureFixture[str]
) -> None:
    text = "x" * length

    hook_output.advise("PreToolUse", [text])
    hook_output.emit_advice()

    assert _emitted(capsys)["hookSpecificOutput"]["additionalContext"] == text


def test_a_warning_of_exactly_the_cap_is_cut_and_says_so(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.advise("PreToolUse", ["x" * _CAP])
    hook_output.emit_advice()

    context = _emitted(capsys)["hookSpecificOutput"]["additionalContext"]
    assert len(context) < _CAP
    assert context.startswith("x" * 9_000)
    assert "cut" in context.splitlines()[-1]


def test_a_cut_keeps_the_first_finding_whole_and_drops_the_later_one(
    capsys: pytest.CaptureFixture[str],
) -> None:
    first, later = "a" * 5_000, "b" * 6_000
    hook_output.advise("PreToolUse", [first])
    hook_output.advise("PreToolUse", [later])
    hook_output.emit_advice()

    context = _emitted(capsys)["hookSpecificOutput"]["additionalContext"]
    assert len(context) < _CAP
    assert context.startswith(first + "\n")
    assert "b" not in context.split("\n", 1)[1].split("[")[0]
    assert "1 finding(s) removed or shortened" in context


def test_the_cap_also_bounds_what_the_user_sees(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.advise("PreToolUse", ["x" * _CAP], notify_user=True)
    hook_output.emit_advice()

    assert len(_emitted(capsys)["systemMessage"]) < _CAP


def test_a_second_agent_and_a_new_key_are_still_warned(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = hook_output.advise(
        "PreToolUse",
        ["w"],
        once_key="file.py:finding-1",
        payload=_payload(project, agent_id="a"),
    )
    repeat = hook_output.advise(
        "PreToolUse",
        ["w"],
        once_key="file.py:finding-1",
        payload=_payload(project, agent_id="a"),
    )
    other_agent = hook_output.advise(
        "PreToolUse",
        ["w"],
        once_key="file.py:finding-1",
        payload=_payload(project, agent_id="b"),
    )
    new_finding = hook_output.advise(
        "PreToolUse",
        ["w"],
        once_key="file.py:finding-2",
        payload=_payload(project, agent_id="a"),
    )
    other_session = hook_output.advise(
        "PreToolUse",
        ["w"],
        once_key="file.py:finding-1",
        payload=_payload(project, session_id="s2", agent_id="a"),
    )

    assert [first, repeat, other_agent, new_finding, other_session] == [
        True,
        False,
        True,
        True,
        True,
    ]


def test_a_daily_key_ignores_session_and_agent(project: Path) -> None:
    def advise(session_id: str, agent_id: str) -> bool:
        return hook_output.advise(
            "PostToolUse",
            ["w"],
            once_key="update",
            daily=True,
            payload=_payload(project, session_id=session_id, agent_id=agent_id),
        )

    assert [advise("s1", "a"), advise("s2", "b"), advise("s1", "a")] == [
        True,
        False,
        False,
    ]


def test_without_a_once_key_a_finding_always_repeats(project: Path) -> None:
    results = [
        hook_output.advise("PreToolUse", ["w"], payload=_payload(project))
        for _ in range(2)
    ]

    assert results == [True, True]


def test_state_that_cannot_be_written_never_loses_the_warning(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state_dir = project / ".claude" / "memory" / "hook-advice"
    state_dir.parent.mkdir(parents=True)
    state_dir.write_text("a file where the directory should be", encoding="utf-8")

    results = [
        hook_output.advise("PreToolUse", ["w"], once_key="k", payload=_payload(project))
        for _ in range(2)
    ]

    assert results == [True, True]
    assert capsys.readouterr().err == ""


def test_state_that_cannot_be_read_never_loses_the_warning(project: Path) -> None:
    payload = _payload(project)
    assert hook_output.advise("PreToolUse", ["w"], once_key="k", payload=payload)
    state_file = next((project / ".claude" / "memory" / "hook-advice").glob("*.json"))
    state_file.write_text("{not json", encoding="utf-8")

    assert hook_output.advise("PreToolUse", ["w"], once_key="k", payload=payload)
    assert not hook_output.advise("PreToolUse", ["w"], once_key="k", payload=payload)


def test_a_run_that_blocks_appends_pending_warnings_to_stderr_only(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.advise("PreToolUse", ["WARNING: heads up."])

    exit_code = hook_output.block(["BLOCKED: no."], user_remedy=True)

    captured = capsys.readouterr()
    assert exit_code == 2
    assert captured.out == "BLOCKED: no.\n"
    assert captured.err == (
        "BLOCKED: no.\nAsk the user. Do not lift this guard yourself.\nWARNING: heads up.\n"
    )


def test_a_suppressed_warning_is_not_added_to_a_block(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = _payload(project)
    hook_output.advise(
        "PreToolUse", ["WARNING: heads up."], once_key="k", payload=payload
    )
    hook_output.emit_advice()
    capsys.readouterr()

    hook_output.advise(
        "PreToolUse", ["WARNING: heads up."], once_key="k", payload=payload
    )
    hook_output.block(["BLOCKED: no."])

    assert capsys.readouterr().err == "BLOCKED: no.\n"


def test_a_block_clears_the_pending_warnings(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.advise("PreToolUse", ["WARNING: heads up."])
    hook_output.block(["BLOCKED: no."])
    capsys.readouterr()

    hook_output.emit_advice()

    assert capsys.readouterr().out == ""
