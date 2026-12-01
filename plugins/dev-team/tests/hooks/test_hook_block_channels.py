"""Block-channel gate for the registered hooks.

Every hook in either registration file must be declared in
`hook_cases.REGISTRY`, and every declared block case must exit 2 with the
block message it records.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from hook_cases import (  # type: ignore[import-not-found]
    PLUGIN_ROOT,
    REGISTRY,
    BlockCase,
    Sandbox,
)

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
def test_block_case_exits_2_with_its_baseline_message(
    hook: str, case: BlockCase, tmp_path: Path
) -> None:
    sandbox = Sandbox(tmp_path)

    result = sandbox.run(hook, case.arrange(sandbox))

    assert result.returncode == 2, result.stderr
    assert (result.stdout if case.on_stdout else result.stderr) == case.message
    assert case.on_stdout or result.stdout == ""


@pytest.mark.parametrize(
    "variable",
    ["PR_GATE_BYPASS_REASON", "DEV_TEAM_GUARD_OVERRIDE", "GIT_DIR"],
)
def test_sandbox_drops_ambient_variables_that_steer_hooks(
    variable: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(variable, "1")

    assert variable not in Sandbox(tmp_path).env
