"""Unit tests for hooks/subagent_skill_context.py (#2187, Slice 1 Step 1.2).

Mixes in-process calls (for the fixture-agents-dir / stdout-shape assertions,
where a production `agents/` dir can't be injected via subprocess) with
subprocess invocation of the real script (for the fail-open/no-op contract,
where the real `agents/` dir is irrelevant to the outcome) — matching this
repo's existing hook-test convention of importing the
hook module directly for logic-level assertions and only shelling out for the
full stdin/stdout/exit-code contract.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_HOOKS_DIR = _REPO_ROOT / "plugins" / "dev-team" / "hooks"
_HOOK_PY = _HOOKS_DIR / "subagent_skill_context.py"

if str(_HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_DIR))

import subagent_skill_context as hook  # type: ignore[import-not-found]


def _write_agent(agents_dir: Path, name: str, body: str) -> None:
    agents_dir.mkdir(parents=True, exist_ok=True)
    (agents_dir / f"{name}.md").write_text(body, encoding="utf-8")


def _run_hook(raw_stdin: bytes) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(_HOOK_PY)],
        input=raw_stdin,
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        capture_output=True,
        timeout=10,
        check=False,
    )


def _run_hook_main_inprocess(monkeypatch, payload: dict) -> str:
    """Invoke `hook.main()` in-process, capturing whatever it prints to
    stdout. Used only where a fixture `agents_dir` must be injected — the
    subprocess path has no way to override the hook's own resolved
    `agents/` directory."""
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    captured = io.StringIO()
    monkeypatch.setattr(sys, "stdout", captured)
    exit_code = hook.main()
    assert exit_code == 0
    return captured.getvalue()


def test_known_agent_type_with_skills_emits_additional_context(
    monkeypatch, tmp_path: Path
) -> None:
    _write_agent(
        tmp_path,
        "fixture-agent",
        "---\n"
        "name: fixture-agent\n"
        "description: test fixture\n"
        "skills:\n"
        "  - test-driven-development\n"
        "  - systematic-debugging\n"
        "---\n\n# Fixture Agent\n",
    )
    monkeypatch.setattr(hook, "_DEFAULT_AGENTS_DIR", tmp_path)

    payload = {
        "cwd": str(tmp_path),
        "tool_name": "Agent",
        "tool_input": {
            "subagent_type": "fixture-agent",
            "description": "do the thing",
            "prompt": "original dispatch prompt",
        },
    }
    stdout = _run_hook_main_inprocess(monkeypatch, payload)

    assert stdout.strip()
    emitted = json.loads(stdout)
    updated_input = emitted["hookSpecificOutput"]["updatedInput"]
    assert emitted["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
    # The note rides in `prompt` (the only key a subagent receives), and the
    # decision is explicit so auto mode cannot deny the rewrite.
    assert "test-driven-development" in updated_input["prompt"]
    assert "systematic-debugging" in updated_input["prompt"]
    assert updated_input["prompt"].startswith("original dispatch prompt")
    assert "additionalContext" not in updated_input
    # Default mode keeps its prompt: no decision is emitted.
    assert "permissionDecision" not in emitted["hookSpecificOutput"]
    assert updated_input["subagent_type"] == "fixture-agent"
    assert updated_input["description"] == "do the thing"


def test_plugin_qualified_dispatch_form_resolves_same_as_bare_name(
    monkeypatch, tmp_path: Path
) -> None:
    """A real installed dispatch arrives as `dev-team:<agent>`, not the bare
    name — `agent_dispatch_ledger.py`'s own PreToolUse hook on this same
    matcher normalizes it the same way (`strip_plugin_prefix`). Without that
    normalization this hook would silently no-op on every real dispatch."""
    _write_agent(
        tmp_path,
        "fixture-agent",
        "---\n"
        "name: fixture-agent\n"
        "description: test fixture\n"
        "skills:\n"
        "  - test-driven-development\n"
        "---\n\n# Fixture Agent\n",
    )
    monkeypatch.setattr(hook, "_DEFAULT_AGENTS_DIR", tmp_path)

    payload = {
        "cwd": str(tmp_path),
        "tool_name": "Agent",
        "tool_input": {
            "subagent_type": "dev-team:fixture-agent",
            "prompt": "original dispatch prompt",
        },
    }
    stdout = _run_hook_main_inprocess(monkeypatch, payload)

    assert stdout.strip()
    emitted = json.loads(stdout)
    updated_input = emitted["hookSpecificOutput"]["updatedInput"]
    assert "test-driven-development" in updated_input["prompt"]
    # Original tool_input key preserved unchanged, including the
    # plugin-qualified subagent_type itself.
    assert updated_input["subagent_type"] == "dev-team:fixture-agent"


def test_resolve_updated_input_returns_none_for_unrecognized_type(
    tmp_path: Path,
) -> None:
    payload = {
        "tool_name": "Agent",
        "tool_input": {"subagent_type": "not-a-real-agent"},
    }
    assert hook.resolve_updated_input(payload, agents_dir=tmp_path) is None


def test_unrecognized_agent_type_is_silent_pass_via_subprocess() -> None:
    result = _run_hook(
        json.dumps(
            {
                "tool_name": "Agent",
                "tool_input": {"subagent_type": "not-a-real-agent-xyz"},
            }
        ).encode()
    )
    assert result.returncode == 0
    assert result.stdout == b""


def test_missing_subagent_type_key_is_silent_pass() -> None:
    for tool_name in ("Agent", "Task"):
        result = _run_hook(
            json.dumps({"tool_name": tool_name, "tool_input": {}}).encode()
        )
        assert result.returncode == 0
        assert result.stdout == b""


def test_malformed_stdin_is_silent_pass_no_traceback() -> None:
    result = _run_hook(b"not json")
    assert result.returncode == 0
    assert result.stdout == b""
    assert result.stderr == b""


def test_bash_tool_name_is_clean_no_op() -> None:
    result = _run_hook(
        json.dumps({"tool_name": "Bash", "tool_input": {"command": "echo hi"}}).encode()
    )
    assert result.returncode == 0
    assert result.stdout == b""


def test_hook_is_idempotent_across_repeated_invocations() -> None:
    """Same input, invoked twice, produces the same result both times — a
    stdin-in/stdout-out script with no on-disk state has nothing to leak
    between runs, but this pins that property rather than assuming it."""
    payload_bytes = json.dumps(
        {
            "tool_name": "Agent",
            "tool_input": {"subagent_type": "not-a-real-agent-xyz"},
        }
    ).encode()

    first = _run_hook(payload_bytes)
    second = _run_hook(payload_bytes)

    assert first.returncode == second.returncode == 0
    assert first.stdout == second.stdout == b""


def _dispatch_payload(tmp_path: Path, mode: str | None) -> dict:
    payload = {
        "cwd": str(tmp_path),
        "tool_name": "Agent",
        "tool_input": {"subagent_type": "fixture-agent", "prompt": "do it"},
    }
    if mode is not None:
        payload["permission_mode"] = mode
    return payload


@pytest.mark.parametrize(
    ("mode", "decision"),
    [
        (None, None),
        ("default", None),
        ("plan", None),
        ("dontAsk", None),
        ("auto", "allow"),
        ("acceptEdits", "allow"),
        ("bypassPermissions", "allow"),
    ],
)
def test_permission_decision_only_when_the_session_already_auto_approves(
    monkeypatch, tmp_path: Path, mode, decision
) -> None:
    """Hooks reference, PreToolUse decision control: with no
    `permissionDecision`, auto mode can deny a changed call; "allow" skips
    the prompt. So allow only where the session already skips it."""
    _write_agent(
        tmp_path,
        "fixture-agent",
        "---\nname: fixture-agent\ndescription: t\nskills:\n  - test-driven-development\n---\n",
    )
    monkeypatch.setattr(hook, "_DEFAULT_AGENTS_DIR", tmp_path)

    emitted = json.loads(
        _run_hook_main_inprocess(monkeypatch, _dispatch_payload(tmp_path, mode))
    )

    assert emitted["hookSpecificOutput"].get("permissionDecision") == decision


@pytest.mark.parametrize("bad_prompt", [123, ["a", "b"], {"k": "v"}])
def test_a_non_string_prompt_does_not_crash_the_hook(
    monkeypatch, tmp_path: Path, bad_prompt
) -> None:
    _write_agent(
        tmp_path,
        "fixture-agent",
        "---\nname: fixture-agent\ndescription: t\nskills:\n  - test-driven-development\n---\n",
    )
    monkeypatch.setattr(hook, "_DEFAULT_AGENTS_DIR", tmp_path)
    payload = {
        "cwd": str(tmp_path),
        "tool_name": "Agent",
        "tool_input": {"subagent_type": "fixture-agent", "prompt": bad_prompt},
    }

    emitted = json.loads(_run_hook_main_inprocess(monkeypatch, payload))

    prompt = emitted["hookSpecificOutput"]["updatedInput"]["prompt"]
    assert isinstance(prompt, str) and "test-driven-development" in prompt
