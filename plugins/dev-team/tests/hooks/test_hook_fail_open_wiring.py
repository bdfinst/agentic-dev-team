"""Every registered hook records a failure that lets its action through.

Each test runs a real hook script as `__main__` in a subprocess. A driver
blocks an import or replaces one standard-library or hook-library function
first, so the hook meets a real failure at a real call site. The same run
with `hook_runner` blocked is the baseline: the hook must produce the same
exit code, stdout, and final stderr line. Each row also pins that output
itself, so a baseline that did not reach the failure cannot pass.

Three tables hold the failure inventory (plan Slice 3):

- `_CRASH_ROWS`: one row per registered hook, forced to crash.
- `_INNER_ROWS`: one row per inner catch that weakens a blocking hook.
- `_DELIBERATE`: allows and blocks that must record nothing.

A registered hook with no crash row fails `test_every_registered_hook_has_a_crash_row`.
A `queue_fail_open` call site with no inner row fails `test_every_queue_site_has_an_inner_row`.

Gherkin scenarios (plan Slice 3), by test:

- "A crash is recorded and unchanged": `test_a_crash_is_recorded_and_the_run_is_unchanged`.
- "A weakened gate is recorded":
  `test_a_weakened_gate_is_recorded_and_the_action_proceeds_as_before`.
- "Deliberate outcomes record nothing": `test_a_deliberate_outcome_records_nothing`.
- "The hook still receives its input": `test_a_healthy_run_is_the_same_with_and_without_the_runner`.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from collections import Counter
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

    def forced(original, exc_name, needle, arg_type, returns, completed):
        def patched(*args, **kwargs):
            if needle is not None and needle not in repr(args):
                return original(*args, **kwargs)
            if arg_type is not None and type(args[0]).__name__ != arg_type:
                return original(*args, **kwargs)
            if completed is not None:
                import subprocess
                return subprocess.CompletedProcess(args[0], completed, "", "")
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
            patch.get("arg_type"), patch.get("returns"), patch.get("completed"),
        ))
    if spec.get("stdin_oserror"):
        class Broken:
            encoding = "utf-8"
            errors = "strict"
            def read(self, *args):
                raise OSError("forced")
        sys.stdin = Broken()
        sys.stdin.buffer = Broken()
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
    stderr: bytes
    events: list[dict]  # the fail-open events
    others: list[tuple[str, str]]  # (decision, matched_rule) of every other event

    @property
    def stderr_last(self) -> bytes:
        return _final_line(self.stderr)


def _anonymize(output: bytes, project: Path) -> bytes:
    """Replace the project path, which differs per run, so two runs compare."""
    for form in {str(project), str(project.resolve())}:
        output = output.replace(form.encode(), b"<project>")
    return output


def _final_line(stderr: bytes) -> bytes:
    return stderr.strip().splitlines()[-1] if stderr.strip() else b""


def _require(tools: tuple[str, ...]) -> None:
    """Skip when a tool is missing locally; fail on CI, where a skip would
    hide a row that never ran."""
    for tool in tools:
        if shutil.which(tool) is None:
            message = f"{tool} is not installed"
            if os.environ.get("CI") == "true":
                pytest.fail(message)
            pytest.skip(message)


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
    stdin_oserror: bool = False,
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
        "stdin_oserror": stdin_oserror,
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
        **{k: v.replace("<home>", str(home)) for k, v in (env or {}).items()},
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
        _anonymize(done.stdout, project),
        _anonymize(done.stderr, project),
        [e for e in events if e.get("decision") == "fail-open"],
        [
            (e["decision"], e["matched_rule"])
            for e in events
            if e.get("decision") != "fail-open"
        ],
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
    return sorted({m for c in commands for m in re.findall(r"hooks/([\w-]+)\.py", c)})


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
    stdout: bytes = b""  # what the hook prints when it swallows the crash
    scope: str = ""  # for a hook that records its own rule: the function that does


_FAILS_OPEN = {"returncode": 0}
# A hook whose own catch swallows the error and records it with this rule.
_CAUGHT = {"rule": "internal-error", "returncode": 0, "scope": "main"}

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
    "feature_record_guard": CrashRow(
        **_CAUGHT,
        stdout=(
            b'{"hookSpecificOutput": {"hookEventName": "PreToolUse", '
            b'"additionalContext": "feature record check skipped: '
            b'ZeroDivisionError: forced"}, "systemMessage": '
            b'"feature record check skipped: ZeroDivisionError: forced"}\n'
        ),
    ),
    "internal_double_gate": CrashRow(**_FAILS_OPEN),
    "js_fp_review": CrashRow(),
    "knowledge_index": CrashRow(**_FAILS_OPEN),
    "mcp_json_repowise_nudge": CrashRow(**_FAILS_OPEN),
    "mutation_gate": CrashRow(patch=_JSON_TEXT_CRASH),
    "mutation_testing_smoke_gate": CrashRow(),
    "pending_review_notify": CrashRow(),
    "phase_marker": CrashRow(patch=_JSON_TEXT_CRASH, consent=True),
    "post_compact_state_reinject": CrashRow(**_FAILS_OPEN),
    "post_format": CrashRow(**_FAILS_OPEN, patch=_JSON_TEXT_CRASH),
    "post_lint": CrashRow(**_CAUGHT, env={"DEVTEAM_POST_LINT": "1"}),
    "pr_gate_write_guard": CrashRow(**_FAILS_OPEN),
    "pre_commit_knowledge_index": CrashRow(**_FAILS_OPEN),
    "pre_pr_review": CrashRow(**_FAILS_OPEN),
    "pre_tool_guard": CrashRow(patch=_JSON_TEXT_CRASH),
    "proto_push_guard": CrashRow(),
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
    "tier_dispatch_recorder": CrashRow(**_FAILS_OPEN, tool="SubagentStop"),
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
    "version_check": CrashRow(env={"DEV_TEAM_VERSION_CHECK_CACHE_DIR": "<home>"}),
}


def test_registration_files_list_the_same_hooks() -> None:
    assert _registered(_REGISTRATION_FILES[0]) == _registered(_REGISTRATION_FILES[1])


@pytest.mark.parametrize("path", _REGISTRATION_FILES, ids=lambda p: p.name)
def test_every_registered_hook_has_a_crash_row(path: Path) -> None:
    registered = set(_registered(path))

    assert registered - set(_CRASH_ROWS) == set()
    assert set(_CRASH_ROWS) - registered == set()


@pytest.mark.parametrize("hook", sorted(_CRASH_ROWS))
def test_a_crash_is_recorded_and_the_run_is_unchanged(
    tmp_path: Path, hook: str
) -> None:
    row = _CRASH_ROWS[hook]
    _require(row.needs)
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

    wrapped = _run_hook(
        hook,
        project,
        stdin,
        recording=True,
        patch=[row.patch],
        env=row.env,
        consent=row.consent,
    )

    # Pinned apart from the baseline: a crash the hook lets escape ends in the
    # forced exception's line; one it swallows leaves no trace on stderr.
    crashed = row.returncode == 1
    expected = (
        row.returncode,
        row.stdout,
        b"ZeroDivisionError: forced" if crashed else b"",
    )
    assert (wrapped.returncode, wrapped.stdout, wrapped.stderr_last) == expected
    assert (bare.returncode, bare.stdout, bare.stderr_last) == expected
    (event,) = wrapped.events
    assert (event["hook"], event["tool"], event["session_id"]) == (
        hook,
        row.tool,
        _SESSION,
    )
    assert event["matched_rule"] == row.rule


# --- a healthy run is the same with and without the runner -------------------------


@pytest.mark.parametrize("hook", sorted(_CRASH_ROWS))
def test_a_healthy_run_is_the_same_with_and_without_the_runner(
    tmp_path: Path, hook: str
) -> None:
    row = _CRASH_ROWS[hook]
    _require(row.needs)
    # Separate projects: a hook that notices once per session must say it twice.
    runs = {}
    for recording in (False, True):
        project = _project(tmp_path / f"recording-{recording}")
        runs[recording] = _run_hook(
            hook,
            project,
            _payload(project, row.tool, **row.payload),
            recording=recording,
            env=row.env,
            consent=row.consent,
        )

    bare, wrapped = runs[False], runs[True]
    assert (wrapped.returncode, wrapped.stdout, wrapped.stderr) == (
        bare.returncode,
        bare.stdout,
        bare.stderr,
    )
    assert wrapped.events == []


# --- inner catches that weaken a blocking hook -----------------------------------

_GH_PR = {"tool_input": {"command": "gh pr create"}}
_DETECTOR_DIR = _PLUGIN / "skills" / "test-design" / "scripts"
_CONTRACT = "plugins/dev-team/knowledge/security-primitives-contract.md"
_SMOKE_REPORT = "StrykerOutput/smoke/reports/mutation-report.json"
_NOT_JSON = b"{not json"
_STDIN_SITE = "lib/stdin_json:read_stdin_json:payload-unreadable"
_STRYKER = {"tool_input": {"command": "dotnet stryker"}}


def _write(project: Path, rel: str, text: str) -> None:
    path = project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _seed(rel: str, text: str) -> Callable[[Path], None]:
    return lambda project: _write(project, rel, text)


def _corrupt(rel: str) -> Callable[[Path], None]:
    return _seed(rel, "{not json")


def _all(*steps: Callable[[Path], None]) -> Callable[[Path], None]:
    def run(project: Path) -> None:
        for step in steps:
            step(project)

    return run


def _commit(project: Path, message: str) -> None:
    _git(
        project,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@e.st",
        "commit",
        "-q",
        "-m",
        message,
    )


def _branch_with_a_diff(project: Path) -> None:
    """A real repository: `main` with one commit, and a branch one commit ahead,
    so the branch diff is real and the base ref resolves."""
    _git(project, "symbolic-ref", "HEAD", "refs/heads/main")
    _write(project, "base.txt", "base\n")
    _git(project, "add", "base.txt")
    _commit(project, "base")
    _git(project, "switch", "-q", "-c", "feature")
    _write(project, "feature.txt", "feature\n")
    _git(project, "add", "feature.txt")
    _commit(project, "feature")


def _monorepo(project: Path) -> None:
    (project / "plugins" / "dev-team").mkdir(parents=True)


def _untracked_dir_in_monorepo(project: Path) -> None:
    """Git reports the whole new directory as one untracked entry."""
    _write(project, "plugins/dev-team/new/a.txt", "a\n")


def _stage_corpus_file(project: Path) -> None:
    _write(project, "plugins/dev-team/knowledge/x.md", "x\n")
    _git(project, "add", "plugins/dev-team/knowledge/x.md")


def _builder(exit_code: int) -> Callable[[Path], None]:
    """A knowledge-index builder that exits `exit_code`, with a corpus file staged."""

    def setup(project: Path) -> None:
        (project.parent / "home" / "builder.py").write_text(
            f"import sys\nsys.exit({exit_code})\n"
        )
        _stage_corpus_file(project)

    return setup


_BUILDER_ENV = {"KNOWLEDGE_INDEX_BUILDER": "<home>/builder.py"}


def _corrupt_verify_state(project: Path) -> None:
    state = project.parent / "tmp" / verify_guard_state._STATE_DIRNAME
    state.mkdir(parents=True)
    (state / f"{_SESSION}.json").write_text("{not json")


def _corrupt_zero_kills(project: Path) -> None:
    gate_dir = project.parent / "tmp" / "mutation-gate"
    gate_dir.mkdir(parents=True)
    (gate_dir / "zero-kills.json").write_text("{not json")


def _corrupt_nudge_careful_state(project: Path) -> None:
    (project / ".codegraph").mkdir()
    _corrupt(".claude/hooks/careful-state.json")(project)


def _xunit_v3_project(project: Path) -> None:
    """A test project the shim guard blocks, with a construct no shim can port."""
    _write(project, "App.Tests.csproj", '<PackageReference Include="xunit.v3" />')
    _write(project, "Tests.cs", "Assert.Multiple(() => { });\n")


def _forced(target: str, raises: str, match: str | None = None) -> dict:
    return {"target": target, "raises": raises, "match": match}


def _fails(target: str, match: str | None = None) -> dict:
    """`target` returns a process that exited 128."""
    return {"target": target, "completed": 128, "match": match}


@dataclass(frozen=True)
class InnerRow:
    """One inventory item: `hook` meets a failure at one of its inner catches
    and lets the action through, recording `rule`.

    `scope` names the function that holds the catch's `queue_fail_open` call;
    with `hook` and `rule` it identifies the call site the row covers.
    """

    hook: str
    rule: str
    scope: str = ""
    site: str = ""  # replaces `hook:scope:rule` for a site in a shared library
    counts: bool = True  # False: a variant of a site another row covers
    tool: str = "Bash"
    payload: dict = field(default_factory=dict)
    stdin: bytes | None = None  # replaces the payload, e.g. unreadable input
    stdin_oserror: bool = False  # reading stdin raises OSError
    setup: Callable[[Path], None] | None = None
    patch: tuple[dict, ...] = ()
    block: tuple[str, ...] = ()
    paths: tuple[str, ...] = ()
    env: dict = field(default_factory=dict)
    needs: tuple[str, ...] = ()  # executables the hook looks for
    says: bytes = b""  # what the hook prints on stdout, when it prints
    stderr_last: bytes = b""

    @property
    def site_id(self) -> str:
        return self.site or f"{self.hook}:{self.scope}:{self.rule}"


_UNREADABLE = {
    "rule": "payload-unreadable",
    "stdin": _NOT_JSON,
    "site": _STDIN_SITE,
}
_OWN_PARSE = {"rule": "payload-unreadable", "stdin": _NOT_JSON, "scope": "main"}
_STATE_READ = {"rule": "gate-state-unreadable"}

# (id, row). The id names the inventory item.
_INNER_ROWS: dict[str, InnerRow] = {
    # import fallbacks that switch the gate off
    "pre_pr_review-import-fallback": InnerRow(
        "pre_pr_review",
        "import-fallback",
        scope="read_stdin_json",
        block=("gh_pr_create_detect",),
        payload=_GH_PR,
    ),
    "internal_double_gate-trigger-detector-import-fallback": InnerRow(
        "internal_double_gate",
        "import-fallback",
        scope="is_gh_pr_create_command",
        block=("gh_pr_create_detect",),
        payload=_GH_PR,
    ),
    "internal_double_gate-detector-import-fallback": InnerRow(
        "internal_double_gate",
        "import-fallback",
        scope="analyze_since",
        block=("internal_double_detector",),
        patch=({"target": "review_gate_hash.default_base_ref", "returns": "HEAD"},),
        payload=_GH_PR,
        says=b"internal_double_detector unavailable",
    ),
    "internal_double_gate-stdin-helper-import-fallback": InnerRow(
        "internal_double_gate",
        "payload-unreadable",
        scope="read_stdin_json",
        block=("stdin_json",),
        stdin=_NOT_JSON,
    ),
    "pre_commit_knowledge_index-import-fallback": InnerRow(
        "pre_commit_knowledge_index",
        "import-fallback",
        scope="read_stdin_json",
        block=("knowledge_index_paths",),
        payload={"tool_input": {"command": "git commit -m x"}},
    ),
    "stryker_xunit_shim_guard-stdin-helper-import-fallback": InnerRow(
        "stryker_xunit_shim_guard",
        "payload-unreadable",
        scope="read_stdin_json",
        block=("stdin_json",),
        stdin=_NOT_JSON,
    ),
    "mutation_testing_smoke_gate-import-fallback": InnerRow(
        "mutation_testing_smoke_gate",
        "import-fallback",
        scope="read_stdin_json",
        block=("stdin_json",),
        payload=_STRYKER,
    ),
    # unreadable gate state
    "pre_tool_guard-freeze-state": InnerRow(
        "pre_tool_guard",
        "gate-state-unreadable",
        scope="_load_freeze",
        tool="Write",
        setup=_corrupt(".claude/hooks/freeze-state.json"),
    ),
    "destructive_guard-careful-state": InnerRow(
        "destructive_guard",
        "gate-state-unreadable",
        scope="_load_json",
        payload={"tool_input": {"command": "rm -rf somedir"}},
        setup=_corrupt(".claude/hooks/careful-state.json"),
        says=b"CAUTION: Destructive command detected",
    ),
    "destructive_guard-escalation-rules": InnerRow(
        "destructive_guard",
        "gate-state-unreadable",
        scope="_load_json",
        payload={"tool_input": {"command": "rm -rf somedir"}},
        patch=(_forced("json.load", "ValueError", "destructive-commands.json"),),
        says=b"CAUTION: Destructive command detected",
    ),
    "refactor_test_freeze_guard-build-phase": InnerRow(
        "refactor_test_freeze_guard",
        "gate-state-unreadable",
        scope="evaluate",
        tool="Write",
        setup=_corrupt(".claude/memory/build-phase.json"),
    ),
    "refactor_test_bash_guard-build-phase": InnerRow(
        "refactor_test_bash_guard",
        "gate-state-unreadable",
        scope="evaluate",
        setup=_corrupt(".claude/memory/build-phase.json"),
        payload={"tool_input": {"command": "sed -i s/a/b/ x.py"}},
    ),
    "contract_version_guard-head-content": InnerRow(
        "contract_version_guard",
        "gate-state-unreadable",
        scope="_head_content",
        tool="Edit",
        payload={
            "tool_input": {"file_path": _CONTRACT, "old_string": "a", "new_string": "b"}
        },
        patch=(_forced("subprocess.run", "OSError", "--git-dir"),),
    ),
    "contract_version_guard-not-a-repository": InnerRow(
        "contract_version_guard",
        "gate-state-unreadable",
        scope="_head_content",
        tool="Edit",
        payload={
            "tool_input": {"file_path": _CONTRACT, "old_string": "a", "new_string": "b"}
        },
        patch=(_fails("subprocess.run", "--git-dir"),),
    ),
    "feature_record_guard-unreadable-target": InnerRow(
        "feature_record_guard",
        "gate-state-unreadable",
        scope="proposed_text",
        tool="Write",
        payload={"tool_input": {"file_path": "plans/x.md", "content": "x"}},
        setup=lambda project: (project / "plans" / "x.md").mkdir(parents=True),
        says=b"",
    ),
    "verify_guard-state-file": InnerRow(
        "verify_guard",
        site="lib/verify_guard_state:read_state:gate-state-unreadable",
        payload={"tool_input": {"command": "pytest"}},
        setup=_corrupt_verify_state,
        **_STATE_READ,
    ),
    "mutation_testing_smoke_gate-malformed-report": InnerRow(
        "mutation_testing_smoke_gate",
        "gate-state-unreadable",
        scope="main",
        payload=_STRYKER,
        setup=_corrupt(_SMOKE_REPORT),
        says=b"is not valid JSON",
    ),
    "mutation_testing_smoke_gate-schema-drift": InnerRow(
        "mutation_testing_smoke_gate",
        "gate-state-unreadable",
        scope="main",
        payload=_STRYKER,
        setup=_seed(_SMOKE_REPORT, '{"files": {}}'),
        says=b"lacks the mutants[] key",
    ),
    "mutation_gate-zero-kills-file": InnerRow(
        "mutation_gate",
        "gate-state-unreadable",
        scope="main",
        payload={"tool_input": {"command": "pytest"}},
        setup=_corrupt_zero_kills,
        patch=(
            {"target": "mutation_adapters.lib.is_red_to_green", "returns": True},
            {"target": "mutation_adapters.lib.detect_adapter", "returns": "mutmut"},
            {"target": "mutation_adapters.mutmut.mutmut_detect", "returns": True},
            {"target": "mutation_adapters.mutmut.mutmut_run", "returns": None},
        ),
        needs=("jq",),
    ),
    "code_intelligence_nudge-careful-state": InnerRow(
        "code_intelligence_nudge",
        "gate-state-unreadable",
        scope="_careful_active",
        tool="Grep",
        payload={"tool_input": {"pattern": "x"}},
        setup=_corrupt_nudge_careful_state,
        says=b"code-intelligence-nudge",
    ),
    # a gate that reads gate state only when it enforces
    "bash_regulator-careful-state-when-enforcing": InnerRow(
        "bash_regulator",
        "gate-state-unreadable",
        site="destructive_guard:_load_json:gate-state-unreadable",
        counts=False,
        payload={"tool_input": {"command": "ls"}},
        setup=_corrupt(".claude/hooks/careful-state.json"),
        env={"DEV_TEAM_REGULATOR": "on", "DEV_TEAM_REGULATOR_MODE": "enforce"},
        says=b'"permissionDecision": "allow"',
    ),
    # failed probes
    "internal_double_gate-base-ref": InnerRow(
        "internal_double_gate",
        "probe-failed",
        scope="_evaluate",
        payload=_GH_PR,
        patch=({"target": "review_gate_hash.default_base_ref", "returns": None},),
        says=b"could not resolve the branch's base ref",
    ),
    "internal_double_gate-base-ref-module-missing": InnerRow(
        "internal_double_gate",
        "probe-failed",
        scope="_evaluate",
        counts=False,
        payload=_GH_PR,
        block=("review_gate_hash",),
        says=b"could not resolve the branch's base ref",
    ),
    "internal_double_gate-base-ref-raises": InnerRow(
        "internal_double_gate",
        "probe-failed",
        scope="_evaluate_branch",
        payload=_GH_PR,
        patch=(_forced("review_gate_hash.default_base_ref", "OSError"),),
        says=b"could not evaluate the diff",
    ),
    "internal_double_gate-detector-raises": InnerRow(
        "internal_double_gate",
        "probe-failed",
        scope="_evaluate",
        payload=_GH_PR,
        patch=(
            {"target": "review_gate_hash.default_base_ref", "returns": "HEAD"},
            _forced("internal_double_detector.analyze_since", "OSError"),
        ),
        paths=(str(_DETECTOR_DIR),),
        says=b"detector raised",
    ),
    "internal_double_gate-detector-gives-a-reason": InnerRow(
        "internal_double_gate",
        "probe-failed",
        scope="_evaluate",
        payload=_GH_PR,
        patch=(
            {"target": "review_gate_hash.default_base_ref", "returns": "no-such-ref"},
        ),
        paths=(str(_DETECTOR_DIR),),
        says=b"gate not enforced this run",
    ),
    "pre_commit_knowledge_index-staged-files": InnerRow(
        "pre_commit_knowledge_index",
        "probe-failed",
        scope="_staged_files",
        payload={"tool_input": {"command": "git commit -m x"}},
        patch=(_forced("subprocess.run", "OSError", "--cached"),),
    ),
    "pre_commit_knowledge_index-staged-files-git-fails": InnerRow(
        "pre_commit_knowledge_index",
        "probe-failed",
        scope="_staged_files",
        payload={"tool_input": {"command": "git commit -m x"}},
        patch=(_fails("subprocess.run", "--cached"),),
    ),
    "pre_commit_knowledge_index-builder": InnerRow(
        "pre_commit_knowledge_index",
        "probe-failed",
        scope="main",
        payload={"tool_input": {"command": "git commit -m x"}},
        setup=_stage_corpus_file,
        patch=(_forced("subprocess.run", "OSError", "--check"),),
    ),
    "scan_worktree_for_banned_scripts-git-status": InnerRow(
        "scan_worktree_for_banned_scripts",
        "probe-failed",
        scope="_porcelain_paths",
        setup=_monorepo,
        patch=(_forced("subprocess.run", "OSError", "status"),),
    ),
    "scan_worktree_for_banned_scripts-git-status-fails": InnerRow(
        "scan_worktree_for_banned_scripts",
        "probe-failed",
        scope="_porcelain_paths",
        setup=_monorepo,
        patch=(_fails("subprocess.run", "status"),),
    ),
    "scan_worktree_for_banned_scripts-untracked-dir-walk": InnerRow(
        "scan_worktree_for_banned_scripts",
        "probe-failed",
        scope="_files_in_untracked_dir",
        setup=_untracked_dir_in_monorepo,
        patch=(_forced("pathlib.Path.rglob", "OSError", "dev-team"),),
    ),
    "scan_bash_command_for_banned_scripts-tokenize": InnerRow(
        "scan_bash_command_for_banned_scripts",
        "probe-failed",
        scope="_copy_move_tee_targets",
        payload={"tool_input": {"command": 'echo "unterminated > tool.sh'}},
        setup=_monorepo,
    ),
    # unreadable payload in a blocking hook
    "stdin-raises-an-os-error": InnerRow(
        "destructive_guard",
        "payload-unreadable",
        site="lib/stdin_json:read_stdin_json:payload-unreadable",
        stdin_oserror=True,
    ),
    "stdin-is-not-an-object": InnerRow(
        "destructive_guard",
        "payload-unreadable",
        site=_STDIN_SITE,
        stdin=b"[1]",
    ),
    "stdin-is-not-utf-8": InnerRow(
        "destructive_guard",
        "payload-unreadable",
        site=_STDIN_SITE,
        counts=False,
        stdin=b"\xff\xfe",
        env={"PYTHONIOENCODING": "utf-8"},
    ),
    "stdin-is-nested-too-deep": InnerRow(
        "destructive_guard",
        "payload-unreadable",
        site=_STDIN_SITE,
        counts=False,
        stdin=b"[" * 200_000,
    ),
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
    "stryker_xunit_shim_guard-payload": InnerRow(
        "stryker_xunit_shim_guard", **_UNREADABLE
    ),
    "bash_regulator-payload-when-enforcing": InnerRow(
        "bash_regulator",
        env={"DEV_TEAM_REGULATOR": "on", "DEV_TEAM_REGULATOR_MODE": "enforce"},
        **_UNREADABLE,
    ),
    "mutation_gate-payload": InnerRow("mutation_gate", needs=("jq",), **_OWN_PARSE),
    "pre_tool_guard-payload": InnerRow("pre_tool_guard", **_OWN_PARSE),
    "verify_guard-payload-not-json": InnerRow(
        "verify_guard",
        "payload-unreadable",
        scope="_read_payload",
        stdin=_NOT_JSON,
    ),
    "verify_guard-payload-not-an-object": InnerRow(
        "verify_guard",
        "payload-unreadable",
        scope="_read_payload",
        stdin=b"[1]",
    ),
    "verify_guard-stdin-raises-an-os-error": InnerRow(
        "verify_guard",
        "payload-unreadable",
        scope="_read_payload",
        stdin_oserror=True,
    ),
}


def _queue_sites() -> Counter[str]:
    """Every `queue_fail_open` call in the hooks and the two libraries that
    queue for them, as `owner:function:rule`, found in the source."""
    helpers = {
        "_queue_payload_unreadable": "payload-unreadable",
        "_queue_state_unreadable": "gate-state-unreadable",
    }
    sites: Counter[str] = Counter()

    def visit(node: ast.AST, scope: str, owner: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = (
                child.name
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                else scope
            )
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Name):
                name = child.func.id
                if name == "queue_fail_open" and scope not in helpers:
                    (arg,) = child.args
                    assert isinstance(arg, ast.Constant), f"{owner}:{scope}"
                    sites[f"{owner}:{scope}:{arg.value}"] += 1
                elif name in helpers and scope not in helpers:
                    sites[f"{owner}:{scope}:{helpers[name]}"] += 1
            visit(child, inner, owner)

    files = [(path, path.stem) for path in sorted(_HOOKS.glob("*.py"))]
    files += [
        (_LIB_DIR / f"{name}.py", f"lib/{name}")
        for name in ("stdin_json", "verify_guard_state")
    ]
    for path, owner in files:
        visit(ast.parse(path.read_text()), "<module>", owner)
    return sites


def test_every_queue_site_has_an_inner_row() -> None:
    """Each `queue_fail_open` call site is covered by a row that names it. A
    catch added later, or a row that names a site that is gone, fails here."""
    expected = _queue_sites()
    covered: Counter[str] = Counter(
        row.site_id for row in _INNER_ROWS.values() if row.counts
    )
    covered.update(
        f"{hook}:{row.scope}:{row.rule}"
        for hook, row in _CRASH_ROWS.items()
        if row.scope
    )

    assert set(covered) - set(expected) == set()
    assert {
        site: n - covered[site] for site, n in expected.items() if covered[site] < n
    } == {}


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
        stdin_oserror=hook_row.stdin_oserror,
    )


@pytest.mark.parametrize("item", sorted(_INNER_ROWS))
def test_a_weakened_gate_is_recorded_and_the_action_proceeds_as_before(
    tmp_path: Path, item: str
) -> None:
    row = _INNER_ROWS[item]
    _require(row.needs)
    bare = _run_inner(row, _project(tmp_path / "bare"), recording=False)
    wrapped = _run_inner(row, _project(tmp_path / "wrapped"), recording=True)

    assert (wrapped.returncode, wrapped.stdout, wrapped.stderr_last) == (
        bare.returncode,
        bare.stdout,
        bare.stderr_last,
    )
    assert wrapped.returncode == 0  # the action was let through
    assert wrapped.stderr_last == row.stderr_last
    if row.says:
        assert row.says in wrapped.stdout
    else:
        assert wrapped.stdout == b""
    (event,) = wrapped.events
    readable = row.stdin is None and not row.stdin_oserror
    assert (event["hook"], event["matched_rule"]) == (row.hook, row.rule)
    assert event["tool"] == (row.tool if readable else "unknown")
    assert event.get("session_id") == (_SESSION if readable else None)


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


def _careful(active: bool) -> Callable[[Path], None]:
    return _seed(".claude/hooks/careful-state.json", json.dumps({"active": active}))


def _freeze(project: Path) -> None:
    _write(
        project,
        ".claude/hooks/freeze-state.json",
        json.dumps({"active": True, "allowed_patterns": ["src/*"]}),
    )


@dataclass(frozen=True)
class Deliberate:
    """A hook that allows or blocks on purpose. It records no fail-open event,
    with or without the runner, and its other events are exactly `events`."""

    hook: str
    returncode: int
    tool: str = "Write"
    payload: dict = field(default_factory=dict)
    stdin: bytes | None = None
    setup: Callable[[Path], None] | None = None
    env: dict = field(default_factory=dict)
    patch: tuple[dict, ...] = ()
    block: tuple[str, ...] = ()
    needs: tuple[str, ...] = ()
    events: tuple[tuple[str, str], ...] = ()  # (decision, matched_rule)


_LS = {"tool_input": {"command": "ls"}}
_RM = {"tool_input": {"command": "rm -rf somedir"}}
_COMMIT = {"tool_input": {"command": "git commit -m x"}}
_REGULATOR_ON = {"DEV_TEAM_REGULATOR": "on"}
_REGULATOR_ENFORCING = {**_REGULATOR_ON, "DEV_TEAM_REGULATOR_MODE": "enforce"}
_STRYKER_ENV = {"DEV_TEAM_STRYKER_NET_VERSION": "4.9.0"}

_DELIBERATE: dict[str, Deliberate] = {
    # pre_tool_guard
    "pre_tool_guard-blocks-a-sensitive-path": Deliberate(
        "pre_tool_guard",
        2,
        payload={"tool_input": {"file_path": ".env"}},
        events=(("block", "sensitive-path"),),
    ),
    "pre_tool_guard-blocks-outside-a-readable-freeze-scope": Deliberate(
        "pre_tool_guard",
        2,
        payload={"tool_input": {"file_path": "docs/a.md"}},
        setup=_freeze,
        events=(("block", "freeze-scope-lock"),),
    ),
    "pre_tool_guard-allows-inside-a-readable-freeze-scope": Deliberate(
        "pre_tool_guard",
        0,
        payload={"tool_input": {"file_path": "src/a.py"}},
        setup=_freeze,
    ),
    "pre_tool_guard-allows-an-ordinary-path": Deliberate("pre_tool_guard", 0),
    # destructive_guard
    "destructive_guard-blocks-in-readable-careful-mode": Deliberate(
        "destructive_guard",
        2,
        tool="Bash",
        payload=_RM,
        setup=_careful(True),
        events=(("block", "File destruction: rm -rf"),),
    ),
    "destructive_guard-warns-with-careful-mode-off": Deliberate(
        "destructive_guard",
        0,
        tool="Bash",
        payload=_RM,
        setup=_careful(False),
        events=(("warn", "File destruction: rm -rf"),),
    ),
    "destructive_guard-allows-a-safe-command": Deliberate(
        "destructive_guard", 0, tool="Bash", payload=_LS
    ),
    "destructive_guard-empty-input-is-not-unreadable": Deliberate(
        "destructive_guard", 0, tool="Bash", stdin=b""
    ),
    # refactor guards
    "refactor_test_freeze_guard-blocks-a-test-edit": Deliberate(
        "refactor_test_freeze_guard",
        2,
        payload={"tool_input": {"file_path": "src/thing.spec.ts"}},
        setup=_build_phase_refactor,
        events=(("block", "refactor-test-freeze"),),
    ),
    "refactor_test_freeze_guard-allows-a-source-edit-in-the-phase": Deliberate(
        "refactor_test_freeze_guard",
        0,
        payload={"tool_input": {"file_path": "src/thing.ts"}},
        setup=_build_phase_refactor,
    ),
    "refactor_test_freeze_guard-allows-with-no-phase": Deliberate(
        "refactor_test_freeze_guard",
        0,
        payload={"tool_input": {"file_path": "src/thing.spec.ts"}},
    ),
    "refactor_test_bash_guard-blocks-a-test-write": Deliberate(
        "refactor_test_bash_guard",
        2,
        tool="Bash",
        payload={"tool_input": {"command": "sed -i 's/x/y/' src/thing.test.js"}},
        setup=_build_phase_refactor,
        events=(("block", "sed-i"),),
    ),
    "refactor_test_bash_guard-allows-a-command-in-the-phase": Deliberate(
        "refactor_test_bash_guard",
        0,
        tool="Bash",
        payload={"tool_input": {"command": "npm test"}},
        setup=_build_phase_refactor,
    ),
    # contract_version_guard
    "contract_version_guard-allows-another-file": Deliberate(
        "contract_version_guard", 0
    ),
    "contract_version_guard-allows-an-edit-that-changes-nothing": Deliberate(
        "contract_version_guard",
        0,
        tool="Edit",
        payload={
            "tool_input": {
                "file_path": _CONTRACT,
                "old_string": "\x00no-such-text",
                "new_string": "b",
            }
        },
    ),
    # feature_record_guard, boundary_events_write_guard, verify_guard
    "feature_record_guard-allows-a-file-it-does-not-watch": Deliberate(
        "feature_record_guard", 0, payload={"tool_input": {"file_path": "notes.txt"}}
    ),
    "feature_record_guard-allows-a-readable-watched-file": Deliberate(
        "feature_record_guard",
        0,
        payload={"tool_input": {"file_path": "plans/x.md", "content": "y"}},
        setup=_seed("plans/x.md", "x"),
    ),
    "boundary_events_write_guard-blocks-a-ledger-write": Deliberate(
        "boundary_events_write_guard",
        2,
        payload={"tool_input": {"file_path": ".claude/metrics/boundary-events.jsonl"}},
        events=(("block", "ledger-write-blocked"),),
    ),
    "boundary_events_write_guard-allows-an-ordinary-write": Deliberate(
        "boundary_events_write_guard", 0
    ),
    "verify_guard-allows-a-first-verify-run": Deliberate(
        "verify_guard", 0, tool="Bash", payload={"tool_input": {"command": "pytest"}}
    ),
    "verify_guard-whitespace-only-input-is-not-unreadable": Deliberate(
        "verify_guard", 0, tool="Bash", stdin=b"  \n"
    ),
    "verify_guard_edit_marker-unreadable-state-is-not-a-gate": Deliberate(
        "verify_guard_edit_marker", 0, setup=_corrupt_verify_state
    ),
    # bash_regulator: it blocks only when enforcing
    "bash_regulator-allows-a-safe-command": Deliberate(
        "bash_regulator", 0, tool="Bash", payload=_LS, env=_REGULATOR_ON
    ),
    "bash_regulator-advisory-mode-ignores-unreadable-input": Deliberate(
        "bash_regulator", 0, stdin=_NOT_JSON, env=_REGULATOR_ON
    ),
    "bash_regulator-advisory-mode-ignores-unreadable-careful-state": Deliberate(
        "bash_regulator",
        0,
        tool="Bash",
        payload=_LS,
        setup=_corrupt(".claude/hooks/careful-state.json"),
        env=_REGULATOR_ON,
    ),
    "bash_regulator-denies-an-unparseable-command-when-enforcing": Deliberate(
        "bash_regulator",
        0,
        tool="Bash",
        payload={"tool_input": {"command": 'echo "unterminated'}},
        env=_REGULATOR_ENFORCING,
    ),
    # pre_commit_knowledge_index
    "pre_commit_knowledge_index-allows-with-no-corpus-file-staged": Deliberate(
        "pre_commit_knowledge_index", 0, tool="Bash", payload=_COMMIT
    ),
    "pre_commit_knowledge_index-allows-when-the-check-passes": Deliberate(
        "pre_commit_knowledge_index",
        0,
        tool="Bash",
        payload=_COMMIT,
        setup=_builder(0),
        env=_BUILDER_ENV,
    ),
    "pre_commit_knowledge_index-blocks-when-the-check-fails": Deliberate(
        "pre_commit_knowledge_index",
        2,
        tool="Bash",
        payload=_COMMIT,
        setup=_builder(1),
        env=_BUILDER_ENV,
    ),
    # stryker_xunit_shim_guard: every stand-in still blocks or still allows
    "stryker_xunit_shim_guard-allows-another-command": Deliberate(
        "stryker_xunit_shim_guard", 0, tool="Bash", payload=_LS
    ),
    "stryker_xunit_shim_guard-allows-another-command-without-hook-output": Deliberate(
        "stryker_xunit_shim_guard",
        0,
        tool="Bash",
        payload=_LS,
        block=("hook_output",),
    ),
    "stryker_xunit_shim_guard-blocks-a-v3-project": Deliberate(
        "stryker_xunit_shim_guard",
        2,
        tool="Bash",
        payload=_STRYKER,
        setup=_xunit_v3_project,
        env=_STRYKER_ENV,
    ),
    "stryker_xunit_shim_guard-allows-a-v3-project-on-a-new-enough-version": Deliberate(
        "stryker_xunit_shim_guard",
        0,
        tool="Bash",
        payload=_STRYKER,
        setup=_xunit_v3_project,
        env={"DEV_TEAM_STRYKER_NET_VERSION": "5.0.0"},
    ),
    "stryker_xunit_shim_guard-blocks-when-the-version-adapter-is-missing": Deliberate(
        "stryker_xunit_shim_guard",
        2,
        tool="Bash",
        payload=_STRYKER,
        setup=_xunit_v3_project,
        block=("mutation_adapters.stryker_net",),
    ),
    "stryker_xunit_shim_guard-blocks-when-hook-output-is-missing": Deliberate(
        "stryker_xunit_shim_guard",
        2,
        tool="Bash",
        payload=_STRYKER,
        setup=_xunit_v3_project,
        env=_STRYKER_ENV,
        block=("hook_output",),
    ),
    "stryker_xunit_shim_guard-blocks-when-the-trigger-module-is-missing": Deliberate(
        "stryker_xunit_shim_guard",
        2,
        tool="Bash",
        payload=_STRYKER,
        setup=_xunit_v3_project,
        env=_STRYKER_ENV,
        block=("stryker_invocation",),
    ),
    "stryker_xunit_shim_guard-blocks-when-the-detector-is-missing": Deliberate(
        "stryker_xunit_shim_guard",
        2,
        tool="Bash",
        payload=_STRYKER,
        setup=_xunit_v3_project,
        env=_STRYKER_ENV,
        block=("xunit_v3_feature_detector",),
    ),
    "stryker_xunit_shim_guard-blocks-when-the-operator-gate-is-missing": Deliberate(
        "stryker_xunit_shim_guard",
        2,
        tool="Bash",
        payload=_STRYKER,
        setup=_xunit_v3_project,
        env=_STRYKER_ENV,
        block=("xunit_v3_operator_gate",),
    ),
    # mutation_testing_smoke_gate
    "mutation_testing_smoke_gate-allows-another-command": Deliberate(
        "mutation_testing_smoke_gate", 0, tool="Bash", payload=_LS
    ),
    "mutation_testing_smoke_gate-allows-another-command-without-the-trigger-module": Deliberate(
        "mutation_testing_smoke_gate",
        0,
        tool="Bash",
        payload=_LS,
        block=("stryker_invocation",),
    ),
    "mutation_testing_smoke_gate-blocks-without-a-report": Deliberate(
        "mutation_testing_smoke_gate",
        2,
        tool="Bash",
        payload=_STRYKER,
        events=(("block", "mutation-smoke-report-missing"),),
    ),
    "mutation_testing_smoke_gate-blocks-without-the-trigger-module": Deliberate(
        "mutation_testing_smoke_gate",
        2,
        tool="Bash",
        payload=_STRYKER,
        block=("stryker_invocation",),
        events=(("block", "mutation-smoke-report-missing"),),
    ),
    "mutation_testing_smoke_gate-allows-a-report-with-a-kill": Deliberate(
        "mutation_testing_smoke_gate",
        0,
        tool="Bash",
        payload=_STRYKER,
        setup=_seed(_SMOKE_REPORT, json.dumps({"mutants": [{"status": "Killed"}]})),
    ),
    "mutation_testing_smoke_gate-blocks-a-report-with-no-kills": Deliberate(
        "mutation_testing_smoke_gate",
        2,
        tool="Bash",
        payload=_STRYKER,
        setup=_seed(_SMOKE_REPORT, json.dumps({"mutants": [{"status": "Survived"}]})),
        events=(("block", "mutation-smoke-switch-not-observed"),),
    ),
    # internal_double_gate
    "internal_double_gate-allows-another-command": Deliberate(
        "internal_double_gate", 0, tool="Bash", payload=_LS
    ),
    "internal_double_gate-allows-another-command-without-the-trigger-detector": Deliberate(
        "internal_double_gate",
        0,
        tool="Bash",
        payload=_LS,
        block=("gh_pr_create_detect",),
    ),
    "internal_double_gate-allows-another-command-without-the-diff-detector": Deliberate(
        "internal_double_gate",
        0,
        tool="Bash",
        payload=_LS,
        block=("internal_double_detector",),
    ),
    "internal_double_gate-allows-a-branch-with-no-findings": Deliberate(
        "internal_double_gate",
        0,
        tool="Bash",
        payload=_GH_PR,
        setup=_branch_with_a_diff,
    ),
    # pre_pr_review
    "pre_pr_review-blocks-a-branch-without-a-review": Deliberate(
        "pre_pr_review",
        2,
        tool="Bash",
        payload=_GH_PR,
        setup=_branch_with_a_diff,
        events=(("block", "pre-pr-review"),),
    ),
    # Excluded: this setup failure fails closed, by design.
    "pre_pr_review-blocks-when-the-gate-cannot-be-set-up": Deliberate(
        "pre_pr_review",
        2,
        tool="Bash",
        payload=_GH_PR,
        events=(("block", "gate-setup-failure-base-ref"),),
    ),
    "pre_pr_review-allows-another-command": Deliberate(
        "pre_pr_review", 0, tool="Bash", payload=_LS
    ),
    # banned-script scans
    "scan_bash_command_for_banned_scripts-allows-a-safe-command": Deliberate(
        "scan_bash_command_for_banned_scripts",
        0,
        tool="Bash",
        payload=_LS,
        setup=_monorepo,
    ),
    "scan_worktree_for_banned_scripts-allows-a-clean-tree": Deliberate(
        "scan_worktree_for_banned_scripts", 0, setup=_monorepo
    ),
    # Recording follows the inventory: a hook that cannot block says nothing
    # about input it cannot read.
    "post_lint-ignores-unreadable-input": Deliberate(
        "post_lint", 0, stdin=_NOT_JSON, env={"DEVTEAM_POST_LINT": "1"}
    ),
    # It runs after the tool call, and without a payload it scans the same tree.
    "scan_worktree_for_banned_scripts-ignores-unreadable-input": Deliberate(
        "scan_worktree_for_banned_scripts", 0, stdin=_NOT_JSON
    ),
    # It blocks only in careful mode, which it finds from the payload.
    "code_intelligence_nudge-ignores-unreadable-input": Deliberate(
        "code_intelligence_nudge", 0, stdin=_NOT_JSON
    ),
    "bash_regulator-advisory-mode-ignores-unreadable-state-on-a-destructive-command": Deliberate(
        "bash_regulator",
        0,
        tool="Bash",
        payload=_RM,
        setup=_corrupt(".claude/hooks/careful-state.json"),
        patch=(_forced("pathlib.Path.open", "OSError", "destructive-commands"),),
        env=_REGULATOR_ON,
    ),
    "repo_review_nudge-ignores-unreadable-input": Deliberate(
        "repo_review_nudge", 0, stdin=_NOT_JSON
    ),
}


def _run_deliberate(row: Deliberate, project: Path, *, recording: bool) -> Run:
    if row.setup is not None:
        row.setup(project)
    stdin = (
        row.stdin
        if row.stdin is not None
        else _payload(project, row.tool, **row.payload)
    )
    return _run_hook(
        row.hook,
        project,
        stdin,
        recording=recording,
        env=row.env,
        patch=list(row.patch),
        block=list(row.block),
    )


@pytest.mark.parametrize("item", sorted(_DELIBERATE))
def test_a_deliberate_outcome_records_nothing(tmp_path: Path, item: str) -> None:
    row = _DELIBERATE[item]
    _require(row.needs)

    run = _run_deliberate(row, _project(tmp_path), recording=True)

    assert run.returncode == row.returncode
    assert run.events == []
    assert tuple(run.others) == row.events


@pytest.mark.parametrize("item", sorted(_DELIBERATE))
def test_a_hook_still_decides_when_the_runner_cannot_be_imported(
    tmp_path: Path, item: str
) -> None:
    row = _DELIBERATE[item]
    _require(row.needs)
    wrapped = _run_deliberate(row, _project(tmp_path / "wrapped"), recording=True)

    bare = _run_deliberate(row, _project(tmp_path / "bare"), recording=False)

    assert (bare.returncode, bare.stdout, bare.stderr_last) == (
        wrapped.returncode,
        wrapped.stdout,
        wrapped.stderr_last,
    )
    assert bare.returncode == row.returncode
    assert tuple(bare.others) == row.events
