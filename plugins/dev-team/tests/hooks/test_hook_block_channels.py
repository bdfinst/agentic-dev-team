"""Block-channel gate for the registered hooks.

Every hook in either registration file must be declared in
`hook_cases.REGISTRY`. Every declared block case must exit 2 with its block
message on stderr, keep any stdout message unchanged, and address a guard
lifting remedy to the user. Every hook that can block also has an allowed call
that writes nothing to stderr.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import pytest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from hook_cases import (  # type: ignore[import-not-found]
    ALLOW_STATES,
    PLUGIN_ROOT,
    REGISTRY,
    BlockCase,
    HookResult,
    Invocation,
    Sandbox,
)

# Literal on purpose, like the baselines: never imported from the hooks.
_USER_REMEDY_LINE = "Ask the user. Do not lift this guard yourself."

_REGISTRATION_FILES = (
    PLUGIN_ROOT / "hooks" / "hooks.json",
    PLUGIN_ROOT / "settings.json",
)
_HOOKS_PATH_RE = re.compile(r"hooks/([\w./-]+\.(?:py|sh))")
_LAUNCHER = "py.sh"


def _hook_script(command: str) -> str:
    """The one hook a registration command runs, as a path under `hooks/`."""
    scripts = [s for s in _HOOKS_PATH_RE.findall(command) if s != _LAUNCHER]
    if len(scripts) != 1:
        raise ValueError(f"expected one hook script in command: {command!r}")
    return scripts[0]


def _registered_hooks(registration: Path) -> set[str]:
    events = json.loads(registration.read_text(encoding="utf-8"))["hooks"]
    return {
        _hook_script(hook["command"])
        for groups in events.values()
        for group in groups
        for hook in group["hooks"]
    }


def _undeclared_hooks(registration: Path) -> list[str]:
    return sorted(_registered_hooks(registration) - REGISTRY.keys())


def _assert_block_channels(hook: str, case: BlockCase, result: HookResult) -> None:
    label = f"{hook} [{case.name}]"
    stderr_lines = result.stderr.splitlines()
    missing = [line for line in case.message.splitlines() if line not in stderr_lines]

    assert result.returncode == 2, f"{label}: {result.stderr}"
    assert result.stdout == (case.message if case.on_stdout else ""), label
    assert missing == [], f"{label}: stderr lacks lines of the block reason"
    assert (_USER_REMEDY_LINE in stderr_lines) == case.user_remedy, (
        f"{label}: the ask-the-user line on stderr must match `user_remedy`"
    )


def _registration_with(tmp_path: Path, command: str) -> Path:
    registration = tmp_path / "hooks.json"
    group = {"matcher": "Bash", "hooks": [{"type": "command", "command": command}]}
    registration.write_text(
        json.dumps({"hooks": {"PreToolUse": [group]}}), encoding="utf-8"
    )
    return registration


@pytest.mark.parametrize("registration", _REGISTRATION_FILES, ids=lambda p: p.name)
def test_every_registered_hook_is_declared(registration: Path) -> None:
    assert _undeclared_hooks(registration) == [], (
        f"declare these hooks of {registration.name} in hook_cases.REGISTRY"
    )


def test_every_declared_hook_is_registered() -> None:
    registered = set().union(*map(_registered_hooks, _REGISTRATION_FILES))

    assert sorted(REGISTRY.keys() - registered) == []


@pytest.mark.parametrize(
    "command",
    [
        'sh "${CLAUDE_PLUGIN_ROOT}/hooks/py.sh" "${CLAUDE_PLUGIN_ROOT}/hooks/new_guard.py"',
        "sh hooks/py.sh hooks/new_guard.py",
    ],
    ids=["plugin-form", "settings-form"],
)
def test_an_undeclared_hook_is_named(tmp_path: Path, command: str) -> None:
    registration = _registration_with(tmp_path, command)

    assert _undeclared_hooks(registration) == ["new_guard.py"]


@pytest.mark.parametrize(
    "command",
    [
        "echo hello",
        "sh hooks/py.sh",
        "sh hooks/py.sh hooks/first.py hooks/second.py",
    ],
    ids=["no-hook-path", "launcher-only", "two-hooks"],
)
def test_a_command_without_exactly_one_hook_script_is_rejected(
    tmp_path: Path, command: str
) -> None:
    registration = _registration_with(tmp_path, command)

    with pytest.raises(ValueError, match=re.escape(repr(command))):
        _registered_hooks(registration)


@pytest.mark.parametrize(
    ("hook", "case"),
    [
        pytest.param(hook, case, id=f"{hook.removesuffix('.py')}:{case.name}")
        for hook, cases in REGISTRY.items()
        for case in cases
    ],
)
def test_block_case_explains_itself_on_its_channels(
    hook: str, case: BlockCase, tmp_path: Path
) -> None:
    sandbox = Sandbox(tmp_path)

    result = sandbox.run(hook, case.arrange(sandbox))

    _assert_block_channels(hook, case, result)


def test_a_stdout_only_block_fails_the_gate_naming_hook_and_case(
    tmp_path: Path,
) -> None:
    hooks_dir = tmp_path / "hooks"
    hooks_dir.mkdir()
    (hooks_dir / "print_only.py").write_text(
        "import sys\nprint('BLOCKED: no.')\nsys.exit(2)\n", encoding="utf-8"
    )
    case = BlockCase(
        rule="print-only",
        arrange=lambda _sandbox: Invocation({}, hooks_dir=hooks_dir),
        message="BLOCKED: no.\n",
    )
    sandbox = Sandbox(tmp_path / "sandbox")
    result = sandbox.run("print_only.py", case.arrange(sandbox))

    with pytest.raises(AssertionError, match=r"print_only\.py \[print-only\]"):
        _assert_block_channels("print_only.py", case, result)


def test_every_blocking_hook_has_an_allow_state() -> None:
    blocking = {hook for hook, cases in REGISTRY.items() if cases}

    assert ALLOW_STATES.keys() == blocking


@pytest.mark.parametrize("hook", sorted(ALLOW_STATES))
def test_an_allowed_call_stays_quiet_on_stderr(hook: str, tmp_path: Path) -> None:
    sandbox = Sandbox(tmp_path)

    result = sandbox.run(hook, ALLOW_STATES[hook](sandbox))

    assert (result.returncode, result.stderr) == (0, "")


def _run_without_hooks_lib(hook: str, case: BlockCase, tmp_path: Path) -> HookResult:
    """Run `case` from a copy of the hooks directory that has no `lib/`."""
    sandbox = Sandbox(tmp_path)
    invocation = case.arrange(sandbox)
    hooks_dir = sandbox.copy_hooks(tmp_path / "plugin-without-lib")
    shutil.rmtree(hooks_dir / "lib")
    return sandbox.run(hook, replace(invocation, hooks_dir=hooks_dir))


@pytest.mark.parametrize("rule", ["shim-exists", "version-unknown"])
def test_shim_guard_without_hooks_lib_still_explains_its_block(
    rule: str, tmp_path: Path
) -> None:
    hook = "stryker_xunit_shim_guard.py"
    case = next(case for case in REGISTRY[hook] if case.rule == rule)

    result = _run_without_hooks_lib(hook, case, tmp_path)

    _assert_block_channels(hook, case, result)


@pytest.mark.parametrize(
    "hook",
    ["internal_double_gate.py", "pre_commit_knowledge_index.py", "pre_pr_review.py"],
)
def test_a_gate_without_hooks_lib_fails_open_silently(
    hook: str, tmp_path: Path
) -> None:
    result = _run_without_hooks_lib(hook, REGISTRY[hook][0], tmp_path)

    assert result == HookResult(0, "", "")


@pytest.mark.parametrize(
    "variable",
    ["PR_GATE_BYPASS_REASON", "DEV_TEAM_GUARD_OVERRIDE", "GIT_DIR"],
)
def test_sandbox_drops_ambient_variables_that_steer_hooks(
    variable: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(variable, "1")

    assert variable not in Sandbox(tmp_path).env
