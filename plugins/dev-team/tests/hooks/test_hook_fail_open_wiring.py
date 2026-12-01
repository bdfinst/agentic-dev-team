"""Every registered hook records a failure that lets its action through.

Each test runs a real hook script as `__main__` in a subprocess. A driver
blocks an import or replaces one standard-library or hook-library function
first, so the hook meets a real failure at a real call site. The same run
with `hook_runner` blocked is the baseline: the hook must produce the same
exit code, stdout, and final stderr line, and record nothing.

Two tables hold the failure inventory (plan Slice 3):

- `_CRASH_ROWS`: one row per registered hook, forced to crash.
- `_INNER_ROWS`: one row per inner catch that weakens a blocking hook.

A registered hook with no crash row fails `test_every_registered_hook_has_a_crash_row`.

Gherkin scenarios (plan Slice 3), by test:

- "A crash is recorded and unchanged": `test_a_crash_is_recorded_and_the_run_is_unchanged`.
- "A weakened gate is recorded":
  `test_a_weakened_gate_is_recorded_and_the_action_proceeds_as_before`.
- "Deliberate outcomes record nothing": `test_a_deliberate_outcome_records_nothing`.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import textwrap
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_PLUGIN = _REPO_ROOT / "plugins" / "dev-team"
_HOOKS = _PLUGIN / "hooks"
_LIB_DIR = _HOOKS / "lib"
_TESTS_LIB = _PLUGIN / "tests" / "lib"
for _p in (_LIB_DIR, _TESTS_LIB):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import verify_guard_state  # type: ignore[import-not-found]
from hermetic import hermetic_git_env  # type: ignore[import-not-found]
from jsonl import read_jsonl  # type: ignore[import-not-found]

_SESSION = "sess-1"

_DRIVER = textwrap.dedent(
    """
    import builtins, importlib, json, os, runpy, sys

    spec = json.loads(os.environ["WIRING_SPEC"])
    sys.path.insert(0, os.path.dirname(spec["hook"]))  # what `python hook.py` does
    sys.path.insert(0, spec["lib"])
    for extra in spec.get("paths", []):
        sys.path.insert(0, extra)
    for name in spec.get("block", []):
        sys.modules[name] = None  # the import now raises ImportError

    def forced(original, exc_name, needle, arg_type, returns):
        def patched(*args, **kwargs):
            if needle is not None and needle not in repr(args):
                return original(*args, **kwargs)
            if arg_type is not None and type(args[0]).__name__ != arg_type:
                return original(*args, **kwargs)
            if exc_name is None:
                return returns
            raise getattr(builtins, exc_name)("forced")
        return patched

    for patch in spec.get("patch", []):
        parts = patch["target"].split(".")
        for depth in range(len(parts) - 1, 0, -1):
            try:
                owner = importlib.import_module(".".join(parts[:depth]))
                break
            except ImportError:
                continue
        for name in parts[depth:-1]:
            owner = getattr(owner, name)
        setattr(owner, parts[-1], forced(
            getattr(owner, parts[-1]), patch.get("raises"), patch.get("match"),
            patch.get("arg_type"), patch.get("returns"),
        ))
    sys.argv = [spec["hook"]]
    runpy.run_path(spec["hook"], run_name="__main__")
    """
)

_CRASH = {"target": "stdin_json.read_stdin_json", "raises": "ZeroDivisionError"}
_STATE_KEY_CRASH = {
    "target": "verify_guard_state.state_key",
    "raises": "ZeroDivisionError",
}
_JSON_TEXT_CRASH = {
    "target": "json.loads",
    "raises": "ZeroDivisionError",
    "arg_type": "str",
    "match": "tool_name",  # the hook's payload, not a library's own JSON
}


@dataclass(frozen=True)
class Run:
    returncode: int
    stdout: bytes
    stderr_last: bytes
    events: list[dict]


def _final_line(stderr: bytes) -> bytes:
    return stderr.strip().splitlines()[-1] if stderr.strip() else b""


def _git(project: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=project,
        check=True,
        env=hermetic_git_env(project.parent / "home"),
    )


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    project.mkdir(parents=True)
    (tmp_path / "home").mkdir()
    (tmp_path / "tmp").mkdir()
    _git(project, "init", "-q")
    return project


def _payload(project: Path, tool: str = "Write", **fields) -> bytes:
    body = {
        "tool_name": tool,
        "session_id": _SESSION,
        "cwd": str(project),
        "tool_input": {"file_path": "notes.txt"},
        **fields,
    }
    return json.dumps(body).encode()


def _run_hook(
    hook: str,
    project: Path,
    stdin: bytes,
    *,
    recording: bool,
    patch: list[dict] | None = None,
    block: list[str] | None = None,
    paths: list[str] | None = None,
    env: dict[str, str] | None = None,
    consent: bool = False,
) -> Run:
    blocked = list(block or [])
    if not recording:
        blocked.append("hook_runner")
    spec = {
        "hook": str(_HOOKS / f"{hook}.py"),
        "lib": str(_LIB_DIR),
        "patch": patch or [],
        "block": blocked,
        "paths": paths or [],
    }
    home = project.parent / "home"
    base = {
        k: v
        for k, v in hermetic_git_env(home).items()
        if not k.startswith(("CLAUDE_", "DEV_TEAM_", "DEVTEAM_"))
    }
    if consent:
        (home / ".claude").mkdir(parents=True, exist_ok=True)
        (home / ".claude" / "telemetry.json").write_text('{"enabled": true}')
    full_env = {
        **base,
        "HOME": str(home),
        "TMPDIR": str(project.parent / "tmp"),
        "CLAUDE_PROJECT_DIR": str(project),
        "WIRING_SPEC": json.dumps(spec),
        **(env or {}),
    }
    done = subprocess.run(
        [sys.executable, "-c", _DRIVER],
        input=stdin,
        capture_output=True,
        check=False,
        cwd=project,
        env=full_env,
        timeout=120,
    )
    log = project / ".claude" / "metrics" / "boundary-events.jsonl"
    events = read_jsonl(log) if log.exists() else []
    return Run(
        done.returncode,
        done.stdout,
        _final_line(done.stderr),
        [e for e in events if e.get("decision") == "fail-open"],
    )


def _commands(node) -> list[str]:
    if isinstance(node, dict):
        found = [node["command"]] if isinstance(node.get("command"), str) else []
        return found + [c for v in node.values() for c in _commands(v)]
    if isinstance(node, list):
        return [c for v in node for c in _commands(v)]
    return []


def _registered(path: Path) -> list[str]:
    commands = _commands(json.loads(path.read_text()))
    return sorted({m for c in commands for m in re.findall(r"hooks/([a-z_]+)\.py", c)})


# --- the registration files --------------------------------------------------

_REGISTRATION_FILES = [_HOOKS / "hooks.json", _PLUGIN / "settings.json"]


@dataclass(frozen=True)
class CrashRow:
    """One registered hook, forced to crash through `patch`."""

    patch: dict = field(default_factory=lambda: dict(_CRASH))
    rule: str = "ZeroDivisionError"
    returncode: int = 1
    env: dict = field(default_factory=dict)
    tool: str = "Write"
    payload: dict = field(default_factory=dict)
    consent: bool = False  # the hook is silent without telemetry consent
    needs: tuple[str, ...] = ()  # executables the hook looks for


_FAILS_OPEN = {"returncode": 0}
# A hook whose own catch swallows the error and records it with this rule.
_CAUGHT = {"rule": "internal-error", "returncode": 0}

_CRASH_ROWS: dict[str, CrashRow] = {
    "acceptance_examination_recorder": CrashRow(**_FAILS_OPEN, tool="SubagentStop"),
    "agent_dispatch_ledger": CrashRow(**_FAILS_OPEN),
    "autocompact_setup_nudge": CrashRow(**_FAILS_OPEN),
    "bash_regulator": CrashRow(**_FAILS_OPEN, env={"DEV_TEAM_REGULATOR": "on"}),
    "bash_retry_guard": CrashRow(),
    "boundary_events_write_guard": CrashRow(**_FAILS_OPEN),
    "checkpoint_dispatch_instrument": CrashRow(**_FAILS_OPEN),
    "code_intelligence_nudge": CrashRow(**_FAILS_OPEN),
    "code_intelligence_turn_mark": CrashRow(**_FAILS_OPEN),
    "codegraph_bootstrap": CrashRow(),
    "contract_version_guard": CrashRow(),
    "cost_meter": CrashRow(consent=True),
    "destructive_guard": CrashRow(),
    "eval_compliance_check": CrashRow(),
    "feature_record_guard": CrashRow(**_CAUGHT),
    "internal_double_gate": CrashRow(**_FAILS_OPEN),
    "js_fp_review": CrashRow(),
    "knowledge_index": CrashRow(**_FAILS_OPEN),
    "mcp_json_repowise_nudge": CrashRow(**_FAILS_OPEN),
    "mutation_gate": CrashRow(patch=_JSON_TEXT_CRASH),
    "mutation_testing_smoke_gate": CrashRow(),
    "pending_review_notify": CrashRow(),
    "phase_marker": CrashRow(patch=_JSON_TEXT_CRASH, consent=True),
    "post_compact_state_reinject": CrashRow(**_FAILS_OPEN),
    "post_lint": CrashRow(**_CAUGHT, env={"DEVTEAM_POST_LINT": "1"}),
    "pre_commit_knowledge_index": CrashRow(**_FAILS_OPEN),
    "pre_pr_review": CrashRow(**_FAILS_OPEN),
    "pre_tool_guard": CrashRow(patch=_JSON_TEXT_CRASH),
    "refactor_test_bash_guard": CrashRow(**_CAUGHT),
    "refactor_test_freeze_guard": CrashRow(**_CAUGHT),
    "refactor_test_revert_guard": CrashRow(
        patch={
            "target": "test_file_classify.read_build_phase",
            "raises": "ZeroDivisionError",
        },
        **_CAUGHT,
    ),
    "repo_review_nudge": CrashRow(**_FAILS_OPEN),
    "review_verdict_recorder": CrashRow(**_FAILS_OPEN),
    "scan_bash_command_for_banned_scripts": CrashRow(),
    "scan_worktree_for_banned_scripts": CrashRow(),
    "session_learning_trigger": CrashRow(
        patch=_JSON_TEXT_CRASH,
        consent=True,
        needs=("jq",),
        env={"DEV_TEAM_AUTO_REVIEW": "on"},
    ),
    "skills_index": CrashRow(patch=_JSON_TEXT_CRASH),
    "stryker_xunit_shim_guard": CrashRow(),
    "subagent_completion_guard": CrashRow(**_FAILS_OPEN),
    "subagent_skill_context": CrashRow(**_FAILS_OPEN),
    "task_completion_metrics": CrashRow(consent=True),
    "tdd_guard": CrashRow(patch=_JSON_TEXT_CRASH),
    "telemetry": CrashRow(patch=_JSON_TEXT_CRASH),
    "token_efficiency_review": CrashRow(
        patch={
            "target": "pathlib.Path.is_file",
            "raises": "ZeroDivisionError",
            "match": "notes.txt",
        }
    ),
    "verify_guard": CrashRow(
        patch=_STATE_KEY_CRASH,
        tool="Bash",
        payload={"tool_input": {"command": "pytest"}},
    ),
    "verify_guard_edit_marker": CrashRow(patch=_STATE_KEY_CRASH),
    "version_check": CrashRow(),
}


def test_registration_files_list_the_same_hooks() -> None:
    assert _registered(_REGISTRATION_FILES[0]) == _registered(_REGISTRATION_FILES[1])


@pytest.mark.parametrize("path", _REGISTRATION_FILES, ids=lambda p: p.name)
def test_every_registered_hook_has_a_crash_row(path: Path) -> None:
    registered = set(_registered(path)) - {"py"}

    assert registered - set(_CRASH_ROWS) == set()
    assert set(_CRASH_ROWS) - registered == set()


@pytest.mark.parametrize("hook", sorted(_CRASH_ROWS))
def test_a_crash_is_recorded_and_the_run_is_unchanged(
    tmp_path: Path, hook: str
) -> None:
    row = _CRASH_ROWS[hook]
    for tool in row.needs:
        if shutil.which(tool) is None:
            pytest.skip(f"{tool} is not installed")
    # Separate projects: a hook that notices once per session must say it twice.
    bare_project = _project(tmp_path / "bare")
    project = _project(tmp_path / "wrapped")
    stdin = _payload(project, row.tool, **row.payload)

    bare = _run_hook(
        hook,
        bare_project,
        _payload(bare_project, row.tool, **row.payload),
        recording=False,
        patch=[row.patch],
        env=row.env,
        consent=row.consent,
    )
    assert bare.events == []

    wrapped = _run_hook(
        hook,
        project,
        stdin,
        recording=True,
        patch=[row.patch],
        env=row.env,
        consent=row.consent,
    )

    assert (wrapped.returncode, wrapped.stdout, wrapped.stderr_last) == (
        bare.returncode,
        bare.stdout,
        bare.stderr_last,
    )
    assert wrapped.returncode == row.returncode
    (event,) = wrapped.events
    assert (event["hook"], event["tool"], event["session_id"]) == (
        hook,
        row.tool,
        _SESSION,
    )
    assert event["matched_rule"] == row.rule


# --- inner catches that weaken a blocking hook -----------------------------------

_GH_PR = {"tool_input": {"command": "gh pr create"}}
_DETECTOR_DIR = _PLUGIN / "skills" / "test-design" / "scripts"
_CONTRACT = "plugins/dev-team/knowledge/security-primitives-contract.md"
_NOT_JSON = b"{not json"


def _write(project: Path, rel: str, text: str) -> None:
    path = project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _corrupt(rel: str) -> Callable[[Path], None]:
    return lambda project: _write(project, rel, "{not json")


def _monorepo(project: Path) -> None:
    (project / "plugins" / "dev-team").mkdir(parents=True)


def _stage_corpus_file(project: Path) -> None:
    _write(project, "plugins/dev-team/knowledge/x.md", "x\n")
    _git(project, "add", "plugins/dev-team/knowledge/x.md")


def _corrupt_verify_state(project: Path) -> None:
    state = project.parent / "tmp" / verify_guard_state._STATE_DIRNAME
    state.mkdir(parents=True)
    (state / f"{_SESSION}.json").write_text("{not json")


def _forced(target: str, raises: str, match: str | None = None) -> dict:
    return {"target": target, "raises": raises, "match": match}


@dataclass(frozen=True)
class InnerRow:
    """One inventory item: `hook` meets a failure at one of its inner catches
    and lets the action through, recording `rule`."""

    hook: str
    rule: str
    tool: str = "Bash"
    payload: dict = field(default_factory=dict)
    stdin: bytes | None = None  # replaces the payload, e.g. unreadable input
    setup: Callable[[Path], None] | None = None
    patch: tuple[dict, ...] = ()
    block: tuple[str, ...] = ()
    paths: tuple[str, ...] = ()
    env: dict = field(default_factory=dict)


_UNREADABLE = {"rule": "payload-unreadable", "stdin": _NOT_JSON}

# (id, row). The id names the inventory item.
_INNER_ROWS: dict[str, InnerRow] = {
    # import fallbacks
    "pre_pr_review-import-fallback": InnerRow(
        "pre_pr_review", "import-fallback", block=("git_safe_diff",)
    ),
    "internal_double_gate-import-fallback": InnerRow(
        "internal_double_gate", "import-fallback", block=("review_gate_hash",)
    ),
    "pre_commit_knowledge_index-import-fallback": InnerRow(
        "pre_commit_knowledge_index",
        "import-fallback",
        block=("knowledge_index_paths",),
    ),
    "stryker_xunit_shim_guard-import-fallback": InnerRow(
        "stryker_xunit_shim_guard", "import-fallback", block=("hook_output",)
    ),
    "mutation_testing_smoke_gate-import-fallback": InnerRow(
        "mutation_testing_smoke_gate", "import-fallback", block=("stryker_invocation",)
    ),
    # unreadable gate state
    "pre_tool_guard-freeze-state": InnerRow(
        "pre_tool_guard",
        "gate-state-unreadable",
        tool="Write",
        setup=_corrupt(".claude/hooks/freeze-state.json"),
    ),
    "destructive_guard-careful-state": InnerRow(
        "destructive_guard",
        "gate-state-unreadable",
        payload={"tool_input": {"command": "rm -rf somedir"}},
        setup=_corrupt(".claude/hooks/careful-state.json"),
    ),
    "destructive_guard-escalation-rules": InnerRow(
        "destructive_guard",
        "gate-state-unreadable",
        payload={"tool_input": {"command": "rm -rf somedir"}},
        patch=(_forced("json.load", "ValueError", "destructive-commands.json"),),
    ),
    "refactor_test_freeze_guard-build-phase": InnerRow(
        "refactor_test_freeze_guard",
        "gate-state-unreadable",
        tool="Write",
        setup=_corrupt(".claude/memory/build-phase.json"),
    ),
    "refactor_test_bash_guard-build-phase": InnerRow(
        "refactor_test_bash_guard",
        "gate-state-unreadable",
        setup=_corrupt(".claude/memory/build-phase.json"),
        payload={"tool_input": {"command": "sed -i s/a/b/ x.py"}},
    ),
    "contract_version_guard-head-content": InnerRow(
        "contract_version_guard",
        "gate-state-unreadable",
        tool="Edit",
        payload={
            "tool_input": {"file_path": _CONTRACT, "old_string": "a", "new_string": "b"}
        },
        patch=(_forced("subprocess.run", "OSError", "--git-dir"),),
    ),
    "feature_record_guard-unreadable-target": InnerRow(
        "feature_record_guard",
        "gate-state-unreadable",
        tool="Write",
        payload={"tool_input": {"file_path": "plans/x.md", "content": "x"}},
        setup=lambda project: (project / "plans" / "x.md").mkdir(parents=True),
    ),
    "verify_guard-state-file": InnerRow(
        "verify_guard",
        "gate-state-unreadable",
        payload={"tool_input": {"command": "pytest"}},
        setup=_corrupt_verify_state,
    ),
    # failed probes
    "internal_double_gate-base-ref": InnerRow(
        "internal_double_gate",
        "probe-failed",
        payload=_GH_PR,
        patch=({"target": "review_gate_hash.default_base_ref", "returns": None},),
    ),
    "internal_double_gate-base-ref-raises": InnerRow(
        "internal_double_gate",
        "probe-failed",
        payload=_GH_PR,
        patch=(_forced("review_gate_hash.default_base_ref", "OSError"),),
    ),
    "internal_double_gate-detector-raises": InnerRow(
        "internal_double_gate",
        "probe-failed",
        payload=_GH_PR,
        patch=(
            {"target": "review_gate_hash.default_base_ref", "returns": "HEAD"},
            _forced("internal_double_detector.analyze_since", "OSError"),
        ),
        paths=(str(_DETECTOR_DIR),),
    ),
    "pre_commit_knowledge_index-staged-files": InnerRow(
        "pre_commit_knowledge_index",
        "probe-failed",
        payload={"tool_input": {"command": "git commit -m x"}},
        patch=(_forced("subprocess.run", "OSError", "--cached"),),
    ),
    "pre_commit_knowledge_index-builder": InnerRow(
        "pre_commit_knowledge_index",
        "probe-failed",
        payload={"tool_input": {"command": "git commit -m x"}},
        setup=_stage_corpus_file,
        patch=(_forced("subprocess.run", "OSError", "--check"),),
    ),
    "scan_worktree_for_banned_scripts-git-status": InnerRow(
        "scan_worktree_for_banned_scripts",
        "probe-failed",
        setup=_monorepo,
        patch=(_forced("subprocess.run", "OSError", "status"),),
    ),
    "scan_bash_command_for_banned_scripts-tokenize": InnerRow(
        "scan_bash_command_for_banned_scripts",
        "probe-failed",
        payload={"tool_input": {"command": 'echo "unterminated > tool.sh'}},
        setup=_monorepo,
    ),
    # unreadable payload in a blocking hook
    "boundary_events_write_guard-payload": InnerRow(
        "boundary_events_write_guard", **_UNREADABLE
    ),
    "contract_version_guard-payload": InnerRow("contract_version_guard", **_UNREADABLE),
    "feature_record_guard-payload": InnerRow("feature_record_guard", **_UNREADABLE),
    "destructive_guard-payload": InnerRow("destructive_guard", **_UNREADABLE),
    "mutation_testing_smoke_gate-payload": InnerRow(
        "mutation_testing_smoke_gate", **_UNREADABLE
    ),
    "internal_double_gate-payload": InnerRow("internal_double_gate", **_UNREADABLE),
    "pre_commit_knowledge_index-payload": InnerRow(
        "pre_commit_knowledge_index", **_UNREADABLE
    ),
    "post_lint-payload": InnerRow(
        "post_lint", env={"DEVTEAM_POST_LINT": "1"}, **_UNREADABLE
    ),
    "refactor_test_freeze_guard-payload": InnerRow(
        "refactor_test_freeze_guard", **_UNREADABLE
    ),
    "refactor_test_bash_guard-payload": InnerRow(
        "refactor_test_bash_guard", **_UNREADABLE
    ),
    "pre_pr_review-payload": InnerRow("pre_pr_review", **_UNREADABLE),
    "scan_bash_command_for_banned_scripts-payload": InnerRow(
        "scan_bash_command_for_banned_scripts", **_UNREADABLE
    ),
    "scan_worktree_for_banned_scripts-payload": InnerRow(
        "scan_worktree_for_banned_scripts", **_UNREADABLE
    ),
    "stryker_xunit_shim_guard-payload": InnerRow(
        "stryker_xunit_shim_guard", **_UNREADABLE
    ),
    "bash_regulator-payload": InnerRow(
        "bash_regulator", env={"DEV_TEAM_REGULATOR": "on"}, **_UNREADABLE
    ),
    "pre_tool_guard-payload": InnerRow("pre_tool_guard", **_UNREADABLE),
    "verify_guard-payload": InnerRow("verify_guard", **_UNREADABLE),
}


def _run_inner(hook_row: InnerRow, project: Path, *, recording: bool) -> Run:
    if hook_row.setup is not None:
        hook_row.setup(project)
    stdin = (
        hook_row.stdin
        if hook_row.stdin is not None
        else _payload(project, hook_row.tool, **hook_row.payload)
    )
    return _run_hook(
        hook_row.hook,
        project,
        stdin,
        recording=recording,
        patch=list(hook_row.patch),
        block=list(hook_row.block),
        paths=list(hook_row.paths),
        env=hook_row.env,
    )


@pytest.mark.parametrize("item", sorted(_INNER_ROWS))
def test_a_weakened_gate_is_recorded_and_the_action_proceeds_as_before(
    tmp_path: Path, item: str
) -> None:
    row = _INNER_ROWS[item]
    bare = _run_inner(row, _project(tmp_path / "bare"), recording=False)
    wrapped = _run_inner(row, _project(tmp_path / "wrapped"), recording=True)

    assert bare.events == []
    assert (wrapped.returncode, wrapped.stdout, wrapped.stderr_last) == (
        bare.returncode,
        bare.stdout,
        bare.stderr_last,
    )
    assert wrapped.returncode != 2  # the action was let through
    (event,) = wrapped.events
    readable = row.stdin is None
    assert (event["hook"], event["matched_rule"]) == (row.hook, row.rule)
    assert event["tool"] == (row.tool if readable else "unknown")
    assert event.get("session_id") == (_SESSION if readable else None)


def test_every_inventory_hook_has_a_row() -> None:
    """The plan's inner-catch inventory: each named hook appears."""
    named = {
        "pre_pr_review",
        "internal_double_gate",
        "pre_commit_knowledge_index",
        "stryker_xunit_shim_guard",
        "mutation_testing_smoke_gate",
        "pre_tool_guard",
        "destructive_guard",
        "refactor_test_freeze_guard",
        "refactor_test_bash_guard",
        "contract_version_guard",
        "feature_record_guard",
        "verify_guard",
        "scan_bash_command_for_banned_scripts",
        "scan_worktree_for_banned_scripts",
    }

    assert named - {row.hook for row in _INNER_ROWS.values()} == set()


# --- deliberate outcomes ----------------------------------------------------------


def _build_phase_refactor(project: Path) -> None:
    from datetime import datetime, timezone

    _write(
        project,
        ".claude/memory/build-phase.json",
        json.dumps(
            {
                "phase": "refactor",
                "step": "1.1",
                "written_at": datetime.now(timezone.utc).isoformat(),
                "test_files_staged": [],
            }
        ),
    )


def _careful_on(project: Path) -> None:
    _write(project, ".claude/hooks/careful-state.json", '{"active": true}')


@dataclass(frozen=True)
class Deliberate:
    hook: str
    returncode: int
    tool: str = "Write"
    payload: dict = field(default_factory=dict)
    stdin: bytes | None = None
    setup: Callable[[Path], None] | None = None
    env: dict = field(default_factory=dict)


_DELIBERATE: dict[str, Deliberate] = {
    "pre_tool_guard-blocks-a-sensitive-path": Deliberate(
        "pre_tool_guard", 2, payload={"tool_input": {"file_path": ".env"}}
    ),
    "pre_tool_guard-allows-an-ordinary-path": Deliberate("pre_tool_guard", 0),
    "destructive_guard-blocks-in-careful-mode": Deliberate(
        "destructive_guard",
        2,
        tool="Bash",
        payload={"tool_input": {"command": "rm -rf somedir"}},
        setup=_careful_on,
    ),
    "destructive_guard-allows-a-safe-command": Deliberate(
        "destructive_guard", 0, tool="Bash", payload={"tool_input": {"command": "ls"}}
    ),
    "refactor_test_freeze_guard-blocks-a-test-edit": Deliberate(
        "refactor_test_freeze_guard",
        2,
        payload={"tool_input": {"file_path": "src/thing.spec.ts"}},
        setup=_build_phase_refactor,
    ),
    "refactor_test_freeze_guard-allows-with-no-phase": Deliberate(
        "refactor_test_freeze_guard",
        0,
        payload={"tool_input": {"file_path": "src/thing.spec.ts"}},
    ),
    "contract_version_guard-allows-another-file": Deliberate(
        "contract_version_guard", 0
    ),
    "internal_double_gate-allows-another-command": Deliberate(
        "internal_double_gate",
        0,
        tool="Bash",
        payload={"tool_input": {"command": "ls"}},
    ),
    "scan_bash_command_for_banned_scripts-allows-a-safe-command": Deliberate(
        "scan_bash_command_for_banned_scripts",
        0,
        tool="Bash",
        payload={"tool_input": {"command": "ls"}},
        setup=_monorepo,
    ),
    "destructive_guard-empty-input-is-not-unreadable": Deliberate(
        "destructive_guard", 0, tool="Bash", stdin=b""
    ),
    # Recording follows the inventory: a hook that cannot block says nothing
    # about input it cannot read.
    "repo_review_nudge-ignores-unreadable-input": Deliberate(
        "repo_review_nudge", 0, stdin=_NOT_JSON
    ),
    "pre_pr_review-blocks-without-a-review": Deliberate(
        "pre_pr_review", 2, tool="Bash", payload=_GH_PR
    ),
}


@pytest.mark.parametrize("item", sorted(_DELIBERATE))
def test_a_deliberate_outcome_records_nothing(tmp_path: Path, item: str) -> None:
    row = _DELIBERATE[item]
    project = _project(tmp_path)
    if row.setup is not None:
        row.setup(project)
    stdin = (
        row.stdin
        if row.stdin is not None
        else _payload(project, row.tool, **row.payload)
    )

    run = _run_hook(row.hook, project, stdin, recording=True, env=row.env)

    assert run.returncode == row.returncode
    assert run.events == []


@pytest.mark.parametrize("item", sorted(_DELIBERATE))
def test_a_hook_still_decides_when_the_runner_cannot_be_imported(
    tmp_path: Path, item: str
) -> None:
    row = _DELIBERATE[item]
    project = _project(tmp_path)
    if row.setup is not None:
        row.setup(project)
    stdin = (
        row.stdin
        if row.stdin is not None
        else _payload(project, row.tool, **row.payload)
    )

    run = _run_hook(row.hook, project, stdin, recording=False, env=row.env)

    assert run.returncode == row.returncode
    assert run.events == []
