"""Structural guards for plugins/dev-team/hooks/hooks.json (#1178).

Current Claude Code loads plugin hooks from `hooks/hooks.json` (the
documented plugin-hooks mechanism), NOT from a plugin-root `settings.json`
— so a registration that exists only in settings.json is silently dead.
These tests pin four things:

  1. hooks.json exists, is valid, and every command routes through
     ${CLAUDE_PLUGIN_ROOT} (plugin hooks run with the project dir as CWD,
     so CWD-relative script paths would break).
  2. hooks.json and settings.json register the same scripts at the same
     lifecycle points with the same `if` filters (settings.json is kept as
     an older-CLI mirror; the two must never drift).
  3. The subagent-dispatch matcher covers BOTH dispatch tool names —
     "Task" (pre-2.1.63) and "Agent" (post-rename) — so a harness rename
     can't silently kill the dispatch-time hooks again.
  4. Every `if` filter is backed by the probe evidence in
     docs/spikes/hook-if-filter.json, every probed hook either carries its
     pattern or has a recorded reason, no filtered hook is registered twice,
     and no filter is registered while the plain `ls` check failed. Each of
     those rules is a pure function with a negative test on synthetic data, so
     it fails when it should even while no filter is registered.

Whether the evidence itself still matches the code is checked in
`test_hook_if_evidence.py`.

ADR 0026 retired `hooks/agent_model_resolve.py` (agents now declare
`model:`/`effort:` directly in frontmatter, resolved natively by the
harness before dispatch — no plugin-side PreToolUse hook in that path
anymore). `agent_dispatch_ledger.py` is the hook that remains registered
on the subagent-dispatch matcher, recording every Agent/Task dispatch.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

PLUGIN = REPO_ROOT / "plugins" / "dev-team"
HOOKS_JSON = PLUGIN / "hooks" / "hooks.json"
SETTINGS_JSON = PLUGIN / "settings.json"
REGISTRATION_FILES = (HOOKS_JSON, SETTINGS_JSON)
FILTER_EVIDENCE_JSON = REPO_ROOT / "docs" / "spikes" / "hook-if-filter.json"
#: The only event and matcher under which the filter probe observes hooks.
PROBED_EVENT = "PreToolUse"
PROBED_MATCHER = "Bash"

DISPATCH_TOOL_NAMES = ("Agent", "Task")
DISPATCH_HOOK_SCRIPTS = ("agent_dispatch_ledger.py", "subagent_skill_context.py")


def _load_hooks(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))["hooks"]


def _script_name(hook: dict) -> str:
    """Basename of the .py script a handler's command invokes."""
    found = re.findall(r"([A-Za-z0-9_]+\.py)", hook.get("command", ""))
    assert found, f"no .py script in command: {hook.get('command')!r}"
    return found[-1]


def _script_names(entry: dict) -> list[str]:
    """Basenames of the .py scripts an entry's commands invoke."""
    return [_script_name(hook) for hook in entry.get("hooks", [])]


def _shape(hooks: dict) -> list[tuple]:
    """One row per handler, in registration order within each event:
    (event, group position, matcher, script, `if`)."""
    return [
        (event, position, entry.get("matcher"), _script_name(hook), hook.get("if"))
        for event in sorted(hooks)
        for position, entry in enumerate(hooks[event])
        for hook in entry.get("hooks", [])
    ]


def _filtered_handlers(path: Path) -> list[tuple]:
    """(event, matcher, script, `if`) for each handler that carries a filter."""
    return [
        (event, matcher, script, condition)
        for event, _, matcher, script, condition in _shape(_load_hooks(path))
        if condition is not None
    ]


def _load_evidence() -> dict:
    return json.loads(FILTER_EVIDENCE_JSON.read_text(encoding="utf-8"))


def test_hooks_json_exists_and_has_hooks_key() -> None:
    assert HOOKS_JSON.is_file(), (
        "plugins/dev-team/hooks/hooks.json is missing — plugin hooks are "
        "only loaded from this file on current Claude Code (#1178); a "
        "settings.json-only registration ships a dead hook layer."
    )
    assert isinstance(_load_hooks(HOOKS_JSON), dict)


def test_every_hooks_json_command_routes_through_plugin_root() -> None:
    for event, entries in _load_hooks(HOOKS_JSON).items():
        for entry in entries:
            for hook in entry.get("hooks", []):
                cmd = hook["command"]
                assert "${CLAUDE_PLUGIN_ROOT}" in cmd, (
                    f"{event}: command must be anchored to "
                    f"${{CLAUDE_PLUGIN_ROOT}} (plugin hooks run from the "
                    f"project dir, not the plugin root): {cmd!r}"
                )
                assert "py.sh" in cmd, (
                    f"{event}: command must route through the py.sh "
                    f"interpreter shim (#1078): {cmd!r}"
                )


def test_hooks_json_mirrors_settings_json_registrations() -> None:
    """settings.json stays as the older-CLI mirror — same events, same
    matchers, same scripts in the same order, same `if` filters. Only the
    path anchoring differs."""
    assert _shape(_load_hooks(HOOKS_JSON)) == _shape(_load_hooks(SETTINGS_JSON))


def _dispatch_entries(hooks: dict) -> list[dict]:
    """PreToolUse entries whose matcher covers subagent dispatch (Agent/Task).

    Matched by matcher, not by script name, so a script registered under
    several matchers never pulls an unrelated entry in.
    """
    return [
        entry
        for entry in hooks.get("PreToolUse", [])
        if any(
            re.fullmatch(entry.get("matcher", ""), tool_name)
            for tool_name in DISPATCH_TOOL_NAMES
        )
    ]


def test_dispatch_matcher_covers_both_dispatch_tool_names() -> None:
    """The regression guard #1178 asked for: whichever name the harness
    uses for subagent dispatch ("Task" pre-2.1.63, "Agent" after), the
    dispatch-time hooks must fire."""
    for path in (HOOKS_JSON, SETTINGS_JSON):
        entries = _dispatch_entries(_load_hooks(path))
        assert entries, f"{path.name}: no dispatch-time hook registered"
        for entry in entries:
            matcher = entry["matcher"]
            for tool_name in DISPATCH_TOOL_NAMES:
                assert re.fullmatch(matcher, tool_name), (
                    f"{path.name}: PreToolUse matcher {matcher!r} does not "
                    f"match dispatch tool name {tool_name!r} — dispatch-time "
                    f"hooks would silently never fire (#1178)"
                )


def test_dispatch_entry_registers_the_dispatch_hooks() -> None:
    for path in (HOOKS_JSON, SETTINGS_JSON):
        entries = _dispatch_entries(_load_hooks(path))
        scripts = [s for entry in entries for s in _script_names(entry)]
        for script in DISPATCH_HOOK_SCRIPTS:
            assert script in scripts, (
                f"{path.name}: {script} missing from the subagent-dispatch "
                f"PreToolUse entry"
            )


def plain_ls_problems(filtered: Sequence[tuple], evidence: Mapping) -> list[str]:
    """Filters registered although the plain `ls` marker check did not pass."""
    if evidence["ls"]["markers"]["passed"] or not filtered:
        return []
    return [f"filters registered although the plain `ls` check failed: {filtered}"]


def unproven_filters(filtered: Sequence[tuple], evidence: Mapping) -> list[tuple]:
    """Registered filters no passing candidate in `evidence` backs."""
    proven = {
        (PROBED_EVENT, PROBED_MATCHER, hook, candidate["pattern"])
        for candidate in evidence["candidates"].values()
        if candidate["filter"]
        for hook in candidate["hooks"]
    }
    return [row for row in filtered if row not in proven]


def unexplained_hooks(filtered: Sequence[tuple], evidence: Mapping) -> list[tuple]:
    """Passing candidates whose hook carries neither its pattern nor a reason."""
    applied = {(script, condition) for *_, script, condition in filtered}
    return [
        (hook, candidate["pattern"])
        for candidate in evidence["candidates"].values()
        if not candidate["reasons"]
        for hook in candidate["hooks"]
        if (hook, candidate["pattern"]) not in applied
    ]


def repeated_filtered_hooks(shape: Sequence[tuple], filtered: Sequence[tuple]) -> dict:
    """Filtered scripts registered more than once; a second registration would
    run the hook's side effects twice."""
    registrations = Counter(script for _, _, _, script, _ in shape)
    return {
        script: registrations[script]
        for _, _, script, _ in filtered
        if registrations[script] > 1
    }


@pytest.mark.parametrize("path", REGISTRATION_FILES, ids=lambda p: p.name)
def test_a_registered_filter_requires_quiet_ls_markers(path: Path) -> None:
    problems = plain_ls_problems(_filtered_handlers(path), _load_evidence())
    assert not problems, f"{path.name}: {problems}"


@pytest.mark.parametrize("path", REGISTRATION_FILES, ids=lambda p: p.name)
def test_every_filter_has_passing_evidence(path: Path) -> None:
    unproven = unproven_filters(_filtered_handlers(path), _load_evidence())
    assert not unproven, f"{path.name}: filters without passing evidence: {unproven}"


@pytest.mark.parametrize("path", REGISTRATION_FILES, ids=lambda p: p.name)
def test_every_probed_hook_is_filtered_or_has_a_recorded_reason(path: Path) -> None:
    unexplained = unexplained_hooks(_filtered_handlers(path), _load_evidence())
    assert not unexplained, (
        f"{path.name}: passing filters neither applied nor given a reason: "
        f"{unexplained}"
    )


@pytest.mark.parametrize("path", REGISTRATION_FILES, ids=lambda p: p.name)
def test_each_filtered_hook_is_registered_once(path: Path) -> None:
    repeated = repeated_filtered_hooks(
        _shape(_load_hooks(path)), _filtered_handlers(path)
    )
    assert not repeated, f"{path.name}: filtered hooks registered twice: {repeated}"


# --- The rules reject bad data -----------------------------------------------

_GATE = (PROBED_EVENT, PROBED_MATCHER, "gate.py", "Bash(*gh*)")


def _evidence_for(*, passed: bool = True, reasons: Sequence[str] = ()) -> dict:
    return {
        "ls": {"markers": {"passed": passed}},
        "candidates": {
            "gate": {
                "pattern": "Bash(*gh*)",
                "hooks": ["gate.py"],
                "filter": not reasons,
                "reasons": list(reasons),
            }
        },
    }


def test_a_filter_without_passing_evidence_is_reported() -> None:
    assert unproven_filters([_GATE], _evidence_for(reasons=["missed a form"])) == [
        _GATE
    ]
    assert unproven_filters([_GATE], _evidence_for()) == []


def test_a_filter_with_a_different_pattern_than_the_evidence_is_reported() -> None:
    other = (PROBED_EVENT, PROBED_MATCHER, "gate.py", "Bash(*git*)")
    assert unproven_filters([other], _evidence_for()) == [other]


def test_a_passing_candidate_neither_filtered_nor_explained_is_reported() -> None:
    assert unexplained_hooks([], _evidence_for()) == [("gate.py", "Bash(*gh*)")]
    assert unexplained_hooks([_GATE], _evidence_for()) == []
    assert unexplained_hooks([], _evidence_for(reasons=["missed a form"])) == []


def test_a_filtered_script_registered_twice_is_reported() -> None:
    shape = [
        (PROBED_EVENT, 0, PROBED_MATCHER, "gate.py", "Bash(*gh*)"),
        (PROBED_EVENT, 1, PROBED_MATCHER, "gate.py", None),
        (PROBED_EVENT, 1, PROBED_MATCHER, "other.py", None),
    ]
    assert repeated_filtered_hooks(shape, [_GATE]) == {"gate.py": 2}
    assert repeated_filtered_hooks(shape[:1] + shape[2:], [_GATE]) == {}


def test_a_filter_while_the_plain_ls_check_failed_is_reported() -> None:
    assert plain_ls_problems([_GATE], _evidence_for(passed=False))
    assert not plain_ls_problems([_GATE], _evidence_for(passed=True))
    assert not plain_ls_problems([], _evidence_for(passed=False))
