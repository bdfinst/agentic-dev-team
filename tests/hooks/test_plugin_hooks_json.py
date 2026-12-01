"""Structural guards for plugins/dev-team/hooks/hooks.json (#1178).

Current Claude Code loads plugin hooks from `hooks/hooks.json` (the
documented plugin-hooks mechanism), NOT from a plugin-root `settings.json`
— so a registration that exists only in settings.json is silently dead.
These tests pin five things:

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
     docs/spikes/hook-if-filter.json for the current command corpus, and
     every probed hook either carries its pattern or has a recorded reason.
  5. That evidence still agrees with the probe's own code: its candidates are
     the probe's, its rows are the corpus, today's detectors act on the same
     commands, and each stored verdict, older-release status, and plain `ls`
     result follows from what was recorded.

ADR 0026 retired `hooks/agent_model_resolve.py` (agents now declare
`model:`/`effort:` directly in frontmatter, resolved natively by the
harness before dispatch — no plugin-side PreToolUse hook in that path
anymore). `agent_dispatch_ledger.py` is the hook that remains registered
on the subagent-dispatch matcher, recording every Agent/Task dispatch.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts"))

import probe_hook_if as probe

from tests.hooks import command_corpus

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


def _candidate_evidence(candidate: probe.Candidate) -> dict:
    return _load_evidence()["candidates"][candidate.name]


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


def test_filter_evidence_matches_the_current_corpus() -> None:
    assert _load_evidence()["corpus_hash"] == command_corpus.corpus_hash(), (
        "tests/hooks/command_corpus.py changed after the filter evidence was "
        "recorded; re-run `python3 scripts/probe_hook_if.py --live` and apply "
        "its verdicts"
    )


def test_evidence_candidates_are_the_probes_candidates() -> None:
    recorded = {
        name: (candidate["pattern"], tuple(candidate["hooks"]))
        for name, candidate in _load_evidence()["candidates"].items()
    }
    assert recorded == {c.name: (c.pattern, c.hooks) for c in probe.CANDIDATES}


@pytest.mark.parametrize("candidate", probe.CANDIDATES, ids=lambda c: c.name)
def test_evidence_rows_are_the_current_corpus_commands(candidate) -> None:
    recorded = [row["command"] for row in _candidate_evidence(candidate)["cases"]]
    assert sorted(recorded) == sorted(command_corpus.corpus()[candidate.name]), (
        f"{candidate.name}: evidence rows differ from the corpus; re-probe"
    )


@pytest.mark.parametrize("candidate", probe.CANDIDATES, ids=lambda c: c.name)
def test_recorded_acts_on_matches_the_current_detector(candidate) -> None:
    drifted = [
        row["command"]
        for row in _candidate_evidence(candidate)["cases"]
        if row["acts_on"] != bool(candidate.acts_on(row["command"]))
    ]
    assert not drifted, (
        f"{candidate.name}: the detector changed its answer since the probe ran; "
        f"re-probe: {drifted}"
    )


@pytest.mark.parametrize("candidate", probe.CANDIDATES, ids=lambda c: c.name)
def test_stored_verdict_follows_from_the_recorded_rows(candidate) -> None:
    evidence = _candidate_evidence(candidate)
    stored = {"filter": evidence["filter"], "reasons": evidence["reasons"]}
    assert stored == probe.verdict(evidence["cases"], evidence["older_release_status"])


def _status_on_older_release(candidate: probe.Candidate) -> str:
    """The candidate's status as the recorded older-release run implies it."""
    older = _load_evidence()["older_release"]
    if "unverified" in older:
        return probe.UNVERIFIED
    graded = {
        case["command"]: probe.Graded(
            case["exercised"], frozenset(case["markers_started"])
        )
        for case in older["cases"]
    }
    return probe.older_status(candidate, graded)


@pytest.mark.parametrize("candidate", probe.CANDIDATES, ids=lambda c: c.name)
def test_stored_older_release_status_follows_from_its_run(candidate) -> None:
    stored = _candidate_evidence(candidate)["older_release_status"]
    assert stored == _status_on_older_release(candidate)


def test_stored_ls_result_follows_from_the_recorded_markers() -> None:
    markers = _load_evidence()["ls"]["markers"]
    observations = [
        probe.Observation(str(index), probe.LS, frozenset(started))
        for index, started in enumerate(markers["markers_per_observation"])
    ]
    assert markers["passed"] == probe.quiet_check(observations)["passed"]


@pytest.mark.parametrize("path", REGISTRATION_FILES, ids=lambda p: p.name)
def test_a_registered_filter_requires_quiet_ls_markers(path: Path) -> None:
    passed = _load_evidence()["ls"]["markers"]["passed"]
    assert passed or not _filtered_handlers(path), (
        f"{path.name}: filters registered although the plain `ls` check failed"
    )


@pytest.mark.parametrize("path", REGISTRATION_FILES, ids=lambda p: p.name)
def test_every_filter_has_passing_evidence(path: Path) -> None:
    proven = {
        (PROBED_EVENT, PROBED_MATCHER, hook, candidate["pattern"])
        for candidate in _load_evidence()["candidates"].values()
        if candidate["filter"]
        for hook in candidate["hooks"]
    }
    unproven = [row for row in _filtered_handlers(path) if row not in proven]
    assert not unproven, f"{path.name}: filters without passing evidence: {unproven}"


@pytest.mark.parametrize("path", REGISTRATION_FILES, ids=lambda p: p.name)
def test_every_probed_hook_is_filtered_or_has_a_recorded_reason(path: Path) -> None:
    applied = {
        (script, condition) for *_, script, condition in _filtered_handlers(path)
    }
    unexplained = [
        (hook, candidate["pattern"])
        for candidate in _load_evidence()["candidates"].values()
        if not candidate["reasons"]
        for hook in candidate["hooks"]
        if (hook, candidate["pattern"]) not in applied
    ]
    assert not unexplained, (
        f"{path.name}: passing filters neither applied nor given a reason: "
        f"{unexplained}"
    )


@pytest.mark.parametrize("path", REGISTRATION_FILES, ids=lambda p: p.name)
def test_each_filtered_hook_is_registered_once(path: Path) -> None:
    """A second registration would run the hook's side effects twice."""
    registrations = Counter(script for _, _, _, script, _ in _shape(_load_hooks(path)))
    repeated = {
        script: registrations[script]
        for _, _, script, _ in _filtered_handlers(path)
        if registrations[script] > 1
    }
    assert not repeated, f"{path.name}: filtered hooks registered twice: {repeated}"
