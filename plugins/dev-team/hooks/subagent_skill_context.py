#!/usr/bin/env python3
"""subagent_skill_context.py — PreToolUse hook injecting skill-loading
context into an Agent/Task dispatch (#2187, Slice 1 Step 1.2).

Registered in the existing `PreToolUse` `"Agent|Task"` matcher (alongside
`agent_dispatch_ledger.py`). Reads
`tool_input.subagent_type`, resolves its declared skills via
`hooks/lib/agent_skill_hints.py::skills_for_agent_type` (frontmatter
`skills:` is the single source of truth — ADR 0028), and when that list is
non-empty, emits `hookSpecificOutput.updatedInput` naming those skills in a
note appended to the dispatch's `prompt` — the
original `tool_input` keys are preserved unchanged, never replaced.

No collision with the other hooks on this matcher: none emits
`hookSpecificOutput`/`updatedInput` today, so this hook is the sole supplier of `updatedInput`
for `Agent|Task` PreToolUse.

Fail-open throughout, matching every other hook in this plugin:
  - `tool_name` not in {"Agent", "Task"} -> exit 0, no stdout.
  - `tool_input.subagent_type` missing or not a non-empty string -> exit 0,
    no stdout, no `updatedInput`.
  - unrecognized agent type / no declared skills -> exit 0, no stdout.
  - malformed/missing stdin -> exit 0 (mirrors `read_stdin_json`'s own
    fail-open contract exactly).

Contract (docs/python-hook-contract.md):
    Input : PreToolUse JSON on stdin
    Output: JSON on stdout carrying `hookSpecificOutput.updatedInput` when a
             skill hint applies; otherwise no stdout. Always exits 0.

Stdlib only. See ADR 0014 / ADR 0015.
"""

from __future__ import annotations

import sys
from pathlib import Path

_HOOKS_DIR = Path(__file__).resolve().parent
_LIB_DIR = _HOOKS_DIR / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

try:
    from hook_runner import guarded
except Exception:  # noqa: BLE001 - recording is optional; the hook runs without it
    def guarded(main, hook, on_error=None):
        try:
            return main()
        except Exception:
            if on_error is None:
                raise
            return on_error

from agent_skill_hints import skills_for_agent_type  # type: ignore[import-not-found]
from hook_output import emit_json  # type: ignore[import-not-found]
from instrument_log import append_row  # type: ignore[import-not-found]
from review_agent_registry import strip_plugin_prefix  # type: ignore[import-not-found]
from stdin_json import read_stdin_json  # type: ignore[import-not-found]

# hooks/subagent_skill_context.py -> hooks -> plugin root -> agents
_DEFAULT_AGENTS_DIR = _HOOKS_DIR.parent / "agents"

_DISPATCH_TOOLS = frozenset({"Agent", "Task"})

# permission_mode values under which the session already auto-approves.
_AUTO_APPROVING_MODES = frozenset({"auto", "acceptEdits", "bypassPermissions"})


def _build_note(skills: list[str]) -> str:
    return (
        "Relevant skills for this dispatch (per the agent's own frontmatter "
        f"`skills:` list): {', '.join(skills)}."
    )


def _original_prompt(tool_input: dict) -> str:
    """The dispatch prompt as a string; a non-string prompt counts as empty."""
    prompt = tool_input.get("prompt")
    return prompt if isinstance(prompt, str) else ""


def resolve_updated_input(
    payload: dict, agents_dir: Path | None = None
) -> dict | None:
    """Compute the `updatedInput` dict for a PreToolUse payload, or `None`
    when no hint applies. Split from `main()` for testability.

    `agents_dir` defaults to the module-level `_DEFAULT_AGENTS_DIR`, read at
    call time (not bound as a mutable default) so tests can
    `monkeypatch.setattr(hook, "_DEFAULT_AGENTS_DIR", tmp_path)` and have it
    take effect.
    """
    if agents_dir is None:
        agents_dir = _DEFAULT_AGENTS_DIR

    tool_name = payload.get("tool_name")
    if tool_name not in _DISPATCH_TOOLS:
        return None

    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None

    subagent_type = tool_input.get("subagent_type")
    if not isinstance(subagent_type, str) or not subagent_type:
        return None
    subagent_type = strip_plugin_prefix(subagent_type)

    skills = skills_for_agent_type(subagent_type, agents_dir)
    if not skills:
        return None

    # A subagent receives only the dispatch `prompt`; an extra key is dropped.
    prompt = _original_prompt(tool_input)
    note = _build_note(skills)
    return {**tool_input, "prompt": f"{prompt}\n\n{note}" if prompt else note}


def main() -> int:
    payload = read_stdin_json()
    if payload is None:
        # Empty or malformed stdin -> silent pass, same as every other hook.
        return 0

    updated_input = resolve_updated_input(payload)
    if updated_input is None:
        return 0

    # Observational only (#2201): lets uptake be computed against the
    # subagent transcripts' Skill tool calls.
    append_row(
        "skill-injection",
        {
            "agent_type": payload["tool_input"]["subagent_type"],
            "skills": skills_for_agent_type(
                strip_plugin_prefix(payload["tool_input"]["subagent_type"]),
                _DEFAULT_AGENTS_DIR,
            ),
            "added_chars": len(updated_input["prompt"])
            - len(_original_prompt(payload["tool_input"])),
        },
        cwd=payload.get("cwd"),
        session_id=payload.get("session_id"),
    )
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "updatedInput": updated_input,
        }
    }
    # Claude Code hooks reference, PreToolUse decision control: with no
    # `permissionDecision`, auto mode can deny the changed call, and "allow"
    # skips the permission prompt (deny and ask rules still apply). So emit
    # "allow" only where the session already skips that prompt; in default
    # mode leave the decision to the normal flow.
    if payload.get("permission_mode") in _AUTO_APPROVING_MODES:
        output["hookSpecificOutput"]["permissionDecision"] = "allow"
    emit_json(output)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(guarded(main, "subagent_skill_context", on_error=0))
