"""Block-case registry: what every registered hook does when it exits 2.

`REGISTRY` declares each hook of both registration files as `NEVER_BLOCKS`, or
lists one `BlockCase` per block rule and per distinct message under that rule.
A case arranges state in a `Sandbox` and holds the message the hook prints.
`ALLOW_STATES` arranges one allowed call for each hook that can block.
`<PROJECT>` and `<PLUGIN>` in a message stand for the sandbox project and the
plugin directory.
`NON_BLOCK_CASES` declares, for each `PreToolUse` and each `PostToolUse` hook,
runs that do not block: a silent one, or one that warns with the text the model
and developer receive.

`NEVER_BLOCKS` is about exit 2 only. `bash_regulator`, `mutation_gate` and
`post_lint` can still refuse through protocol JSON on exit 0.

Block paths with no case, because a subprocess run cannot reach them
deterministically:

- `pre_pr_review`: `gate-setup-failure-empty-digest` is unreachable from
  `main()`.
- `mutation_testing_smoke_gate`: an existing but unreadable report prints the
  report-missing message; forcing it needs file modes that root ignores.
- `scan_worktree_for_banned_scripts`: the note appended to a block after a
  truncated scan has no block case. The warning case `scan-truncated` reaches
  the truncation with 5001 untracked files, so the path is reachable.

Three `stryker_xunit_shim_guard` messages also have no case here, and
`test_stryker_xunit_shim_guard.py` covers them: the two shim-generator failures
embed the generator's own error output, and the "can't be auto-built" fallback
runs from a hooks copy without `lib/`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
HOOKS_DIR = PLUGIN_ROOT / "hooks"
_TIMEOUT_SECONDS = 60
_SESSION_ID = "block-case-session"


@dataclass(frozen=True)
class Invocation:
    """One hook run: the stdin payload, extra environment, and the hooks
    directory to run from (a sandbox copy for hooks that resolve state
    relative to their own location)."""

    payload: Mapping[str, object]
    env: Mapping[str, str] = field(default_factory=dict)
    hooks_dir: Path = HOOKS_DIR


@dataclass(frozen=True)
class HookResult:
    returncode: int
    stdout: str
    stderr: str


class Sandbox:
    """An isolated project, HOME and TMPDIR for one hook run. The inherited
    environment is dropped except `PATH`, so no ambient bypass variable,
    git redirect or user config reaches a hook."""

    def __init__(self, base: Path) -> None:
        root = base.resolve()
        self.project = root / "project"
        home, tmp = root / "home", root / "tmp"
        for directory in (self.project, home, tmp):
            directory.mkdir(parents=True)
        self.env = {
            "PATH": os.environ.get("PATH", os.defpath),
            "HOME": str(home),
            "TMPDIR": str(tmp),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
            "GIT_CEILING_DIRECTORIES": str(root),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
        }

    def write(self, relpath: str, text: str) -> Path:
        path = self.project / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def write_json(self, relpath: str, data: object) -> Path:
        return self.write(relpath, json.dumps(data))

    def _check_output(self, argv: list[str]) -> str:
        return subprocess.run(
            argv,
            cwd=self.project,
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
            timeout=_TIMEOUT_SECONDS,
        ).stdout

    def git(self, *args: str) -> None:
        identity = ["-c", "user.name=t", "-c", "user.email=t@t"]
        self._check_output(["git", *identity, *args])

    def commit_all(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def init_repo(self) -> None:
        self.git("init", "-q", "-b", "main")
        self.commit_all("initial")

    def blocked_rules(self) -> list[str]:
        """`matched_rule` of each block row in the project's boundary-event
        ledger."""
        ledger = self.project / _LEDGER
        if not ledger.is_file():
            return []
        rows = map(json.loads, ledger.read_text(encoding="utf-8").splitlines())
        return [row["matched_rule"] for row in rows if row["decision"] == "block"]

    def run_script(self, script: Path, *args: str) -> str:
        return self._check_output([sys.executable, str(script), *args])

    def copy_hooks(self, plugin_dir: Path) -> Path:
        """Copy the shipped hooks under `plugin_dir` and return the copy."""
        target = plugin_dir / "hooks"
        shutil.copytree(HOOKS_DIR, target, ignore=shutil.ignore_patterns("__pycache__"))
        return target

    def run(self, hook: str, invocation: Invocation) -> HookResult:
        payload = {
            "cwd": str(self.project),
            "session_id": _SESSION_ID,
            **invocation.payload,
        }
        completed = subprocess.run(
            [sys.executable, str(invocation.hooks_dir / hook)],
            input=json.dumps(payload).encode("utf-8"),
            cwd=self.project,
            env={**self.env, **invocation.env},
            capture_output=True,
            check=False,
            timeout=_TIMEOUT_SECONDS,
        )
        return HookResult(
            completed.returncode,
            self._portable(completed.stdout),
            self._portable(completed.stderr),
        )

    def _portable(self, output: bytes) -> str:
        """Decode output and replace machine-specific directories."""
        text = output.decode("utf-8")
        return text.replace(str(self.project), "<PROJECT>").replace(
            str(PLUGIN_ROOT), "<PLUGIN>"
        )


@dataclass(frozen=True, kw_only=True)
class BlockCase:
    """One way a hook blocks. `message` is the baseline block message: stderr
    is exactly that message, and stdout equals it when `on_stdout` (otherwise
    stdout is empty). `user_remedy` marks a message that names a way to lift
    the guard, so stderr then ends by telling the model to ask the user.
    `matched_rule` is the rule ID of the block row the hook records in the
    boundary-event ledger; None means it records no block row."""

    rule: str
    arrange: Callable[[Sandbox], Invocation]
    message: str
    variant: str = ""
    on_stdout: bool = True
    user_remedy: bool = False
    matched_rule: str | None = None

    @property
    def name(self) -> str:
        return f"{self.rule}[{self.variant}]" if self.variant else self.rule


@dataclass(frozen=True, kw_only=True)
class NonBlockCase:
    """One run that does not block. `warning` is the exact `additionalContext`
    the hook delivers (None: the hook writes nothing). `user` marks a warning
    that is also shown to the developer as `systemMessage`; `event` is the hook
    event the output must name. `repeats` is how many times the same call runs
    in one session; every run must write the same output, so a warning that
    must arrive every time declares 2."""

    rule: str
    arrange: Callable[[Sandbox], Invocation]
    warning: str | None = None
    user: bool = False
    event: str = "PreToolUse"
    repeats: int = 1


# ---------------------------------------------------------------------------
# Shared payloads and state
# ---------------------------------------------------------------------------


def _bash_call(command: str, **invocation: object) -> Invocation:
    payload = {"tool_name": "Bash", "tool_input": {"command": command}}
    return Invocation(payload, **invocation)


def _write_call(
    file_path: str, content: str = "x\n", **invocation: object
) -> Invocation:
    tool_input = {"file_path": file_path, "content": content}
    return Invocation({"tool_name": "Write", "tool_input": tool_input}, **invocation)


def _timestamp(age: timedelta = timedelta()) -> str:
    return (datetime.now(timezone.utc) - age).strftime("%Y-%m-%dT%H:%M:%SZ")


def _enable_careful_mode(sandbox: Sandbox) -> None:
    sandbox.write_json(".claude/hooks/careful-state.json", {"active": True})


def _enter_refactor_phase(sandbox: Sandbox) -> None:
    sandbox.write_json(
        ".claude/memory/build-phase.json",
        {"phase": "refactor", "step": "2.1", "written_at": _timestamp()},
    )


# ---------------------------------------------------------------------------
# pre_tool_guard, destructive_guard
# ---------------------------------------------------------------------------


def _frozen_scope(sandbox: Sandbox) -> Invocation:
    sandbox.write_json(
        ".claude/hooks/freeze-state.json",
        {"active": True, "allowed_patterns": ["src/*", "docs/*"]},
    )
    return _write_call("README.md")


def _sensitive_path(_sandbox: Sandbox) -> Invocation:
    return _write_call(".env")


def _destructive_in_careful_mode(sandbox: Sandbox) -> Invocation:
    _enable_careful_mode(sandbox)
    return _bash_call("rm -rf ./data")


def _force_push_to_default_branch(sandbox: Sandbox) -> Invocation:
    sandbox.init_repo()
    return _bash_call("git push --force origin main")


# ---------------------------------------------------------------------------
# refactor guards, verify_guard
# ---------------------------------------------------------------------------


def _test_write_during_refactor(sandbox: Sandbox) -> Invocation:
    _enter_refactor_phase(sandbox)
    return _write_call("tests/test_widget.py")


def _test_redirect_during_refactor(sandbox: Sandbox) -> Invocation:
    _enter_refactor_phase(sandbox)
    return _bash_call("echo x > tests/test_widget.py")


def _verify_command_at_threshold(_sandbox: Sandbox) -> Invocation:
    return _bash_call("pytest -q", env={"DEV_TEAM_VERIFY_THRESHOLD": "1"})


# ---------------------------------------------------------------------------
# stryker_xunit_shim_guard
# ---------------------------------------------------------------------------

_V3_NAME = "Acme.Widgets.Tests"
_V3_DIR = f"tests/{_V3_NAME}"
_SHIM_CSPROJ = f"tests/{_V3_NAME}.Mutation/{_V3_NAME}.Mutation.csproj"
_BLOCKER_FINGERPRINT = "1d1cfeb15c800116"
_V3_CSPROJ = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
  </PropertyGroup>
  <ItemGroup>
    <PackageReference Include="xunit.v3" Version="1.0.0" />
    <ProjectReference Include="../../src/Acme.Widgets/Acme.Widgets.csproj" />
  </ItemGroup>
</Project>
"""
_V3_ONLY_SOURCE = """public class WidgetTests
{
    [Fact]
    public void Skips() { Assert.Skip("not here"); }
}
"""


def _stryker(
    sandbox: Sandbox, run_dir: str = _V3_DIR, version: str = "4.16.0"
) -> Invocation:
    payload = {
        "cwd": str(sandbox.project / run_dir),
        "tool_name": "Bash",
        "tool_input": {"command": "dotnet stryker"},
    }
    return Invocation(payload, env={"DEV_TEAM_STRYKER_NET_VERSION": version})


def _write_v3_project(sandbox: Sandbox) -> None:
    sandbox.write(f"{_V3_DIR}/{_V3_NAME}.csproj", _V3_CSPROJ)


def _shim_exists(sandbox: Sandbox) -> Invocation:
    _write_v3_project(sandbox)
    sandbox.write(_SHIM_CSPROJ, "<Project />\n")
    return _stryker(sandbox)


def _shim_missing(sandbox: Sandbox) -> Invocation:
    _write_v3_project(sandbox)
    return _stryker(sandbox)


def _solution_root(sandbox: Sandbox) -> Invocation:
    _write_v3_project(sandbox)
    sandbox.write("Acme.sln", "\n")
    return _stryker(sandbox, run_dir=".")


def _unknown_version(sandbox: Sandbox) -> Invocation:
    _write_v3_project(sandbox)
    sandbox.write(_SHIM_CSPROJ, "<Project />\n")
    return _stryker(sandbox, version="unknown")


def _v3_only_sources(sandbox: Sandbox) -> Invocation:
    _write_v3_project(sandbox)
    sandbox.write(f"{_V3_DIR}/WidgetTests.cs", _V3_ONLY_SOURCE)
    return _stryker(sandbox)


def _recorded_choice(choice: str) -> Callable[[Sandbox], Invocation]:
    def arrange(sandbox: Sandbox) -> Invocation:
        # The record CLI and the guard agree on the store only inside a repo.
        sandbox.init_repo()
        invocation = _v3_only_sources(sandbox)
        sandbox.run_script(
            HOOKS_DIR / "lib" / "xunit_v3_operator_gate.py",
            "record",
            "--project",
            _V3_NAME,
            "--choice",
            choice,
            "--fingerprint",
            _BLOCKER_FINGERPRINT,
        )
        return invocation

    return arrange


# ---------------------------------------------------------------------------
# mutation_testing_smoke_gate
# ---------------------------------------------------------------------------


def _whole_scope_stryker(_sandbox: Sandbox) -> Invocation:
    return _bash_call("dotnet stryker")


def _smoke_report(*statuses: str) -> Callable[[Sandbox], Invocation]:
    def arrange(sandbox: Sandbox) -> Invocation:
        sandbox.write_json(
            "StrykerOutput/smoke/reports/mutation-report.json",
            {"mutants": [{"status": status} for status in statuses]},
        )
        return _whole_scope_stryker(sandbox)

    return arrange


# ---------------------------------------------------------------------------
# boundary_events_write_guard
# ---------------------------------------------------------------------------

_LEDGER = ".claude/metrics/boundary-events.jsonl"


def _ledger_write(_sandbox: Sandbox) -> Invocation:
    return _write_call(_LEDGER)


# ---------------------------------------------------------------------------
# pr_gate_write_guard
# ---------------------------------------------------------------------------

_GATE_FILE = ".claude/memory/.pr-review-passed"
_ROUND_LEDGER = ".claude/memory/review-round-state.json"


def _gate_file_write(_sandbox: Sandbox) -> Invocation:
    return _write_call(_GATE_FILE)


def _gate_file_redirect(_sandbox: Sandbox) -> Invocation:
    return _bash_call(f"echo abc > {_GATE_FILE}")


def _round_ledger_write(_sandbox: Sandbox) -> Invocation:
    return _write_call(_ROUND_LEDGER)


def _gate_file_removal(_sandbox: Sandbox) -> Invocation:
    return _bash_call(f"rm -f {_GATE_FILE}")


# Literal on purpose: the hook's own constant is not the oracle.
_GATE_BLOCK_MESSAGE = (
    "BLOCKED: .pr-review-passed is written only by the gate writer. Run: "
    'python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/'
    'write_pr_review_gate.py" --overall <pass|warn|fail>. '
    "To clear a stale gate, rm the file.\n"
)
_ROUND_LEDGER_BLOCK_MESSAGE = (
    "BLOCKED: review-round-state.json is written only by finding_signature.py "
    "(/dev-team:code-review step 6a). To reset the round ledger, rerun "
    "/dev-team:code-review.\n"
)


def _ledger_redirect(_sandbox: Sandbox) -> Invocation:
    return _bash_call(f"echo x >> {_LEDGER}")


# ---------------------------------------------------------------------------
# pre_pr_review
# ---------------------------------------------------------------------------

_PR_CREATE = "gh pr create --title x --body y"


def _create_feature_branch(sandbox: Sandbox) -> str:
    """A feature branch one commit ahead of `main`; returns its diff hash."""
    sandbox.init_repo()
    sandbox.git("checkout", "-q", "-b", "feature")
    sandbox.write("a.ts", "v1\n")
    sandbox.commit_all("feature work")
    hash_cli = HOOKS_DIR / "lib" / "review_gate_hash.py"
    return sandbox.run_script(hash_cli, "--branch-diff").strip()


def _create_reviewed_branch(sandbox: Sandbox) -> str:
    """A feature branch whose gate file matches its current diff."""
    diff_hash = _create_feature_branch(sandbox)
    sandbox.write(".claude/memory/.pr-review-passed", diff_hash)
    return diff_hash


# (hook, tool) of the shipped writer of each ledger decision; the gate counts a
# dispatch failure only from `code-review`.
_LEDGER_WRITERS = {
    "record": ("agent_dispatch_ledger", "Agent"),
    "dispatch-failure": ("code-review", "Skill"),
    "warn": ("destructive_guard", "Bash"),
}


def _write_ledger_row(
    sandbox: Sandbox,
    decision: str,
    subject_hash: str,
    age: timedelta = timedelta(),
    agents: tuple[str, ...] = ("security-review",),
) -> None:
    """Write the ledger: one `decision` row per agent (replaces the file)."""
    hook, tool = _LEDGER_WRITERS[decision]
    rows = [
        {
            "ts": _timestamp(age),
            "hook": hook,
            "tool": tool,
            "decision": decision,
            "matched_rule": agent,
            "plugin_version": "0.0.0",
            "subject_hash": subject_hash,
        }
        for agent in agents
    ]
    sandbox.write(_LEDGER, "".join(json.dumps(row) + "\n" for row in rows))


def _pr_without_gate_file(sandbox: Sandbox) -> Invocation:
    _create_feature_branch(sandbox)
    return _bash_call(_PR_CREATE)


def _pr_outside_a_repo(_sandbox: Sandbox) -> Invocation:
    return _bash_call(_PR_CREATE)


def _pr_without_ledger(sandbox: Sandbox) -> Invocation:
    _create_reviewed_branch(sandbox)
    return _bash_call(_PR_CREATE)


def _pr_without_agent_registry(sandbox: Sandbox) -> Invocation:
    diff_hash = _create_reviewed_branch(sandbox)
    _write_ledger_row(sandbox, "record", diff_hash)
    # A plugin copy that holds hooks but no `agents/` directory.
    hooks_dir = sandbox.copy_hooks(sandbox.project.parent / "plugin-copy")
    return _bash_call(_PR_CREATE, hooks_dir=hooks_dir)


def _pr_with_ledger(
    decision: str, *, subject_hash: str | None = None, age: timedelta = timedelta()
) -> Callable[[Sandbox], Invocation]:
    """A reviewed branch whose ledger holds one row for `security-review`,
    bound to the branch's own diff unless `subject_hash` says otherwise."""

    def arrange(sandbox: Sandbox) -> Invocation:
        diff_hash = _create_reviewed_branch(sandbox)
        _write_ledger_row(sandbox, decision, subject_hash or diff_hash, age)
        return _bash_call(_PR_CREATE)

    return arrange


def _pr_with_full_panel(sandbox: Sandbox) -> Invocation:
    """A reviewed branch whose ledger records every review lens."""
    # Imported here, not at module load: scaffold tests copy this module
    # into a tree without the plugin's tests/lib.
    if str(PLUGIN_ROOT / "tests" / "lib") not in sys.path:
        sys.path.insert(0, str(PLUGIN_ROOT / "tests" / "lib"))
    from review_panel import full_review_panel  # type: ignore[import-not-found]

    diff_hash = _create_reviewed_branch(sandbox)
    _write_ledger_row(sandbox, "record", diff_hash, agents=full_review_panel())
    return _bash_call(_PR_CREATE)


# ---------------------------------------------------------------------------
# internal_double_gate, feature_record_guard, contract_version_guard
# ---------------------------------------------------------------------------


def _unwaived_double_in_diff(sandbox: Sandbox) -> Invocation:
    sandbox.write("src/gateway.py", "class SmtpGateway:\n    pass\n")
    sandbox.init_repo()
    sandbox.git("checkout", "-q", "-b", "feature")
    sandbox.write("tests/test_new.py", "m = MagicMock(spec=SmtpGateway)\n")
    sandbox.commit_all("add an unwaived double")
    return _bash_call(_PR_CREATE)


def _spec_without_sections(_sandbox: Sandbox) -> Invocation:
    return _write_call("docs/specs/widget.md", "# Widget\n")


_CONTRACT = "plugins/dev-team/knowledge/security-primitives-contract.md"
_CONTRACT_V1 = "---\nversion: 1.0.0\n---\n\nOriginal body.\n"


def _contract_write(
    content: str, *, head: str | None
) -> Callable[[Sandbox], Invocation]:
    """A write to the contract in a sandbox checkout whose HEAD holds `head`
    (`None`: not committed yet). The guard reads the checkout it runs from."""

    def arrange(sandbox: Sandbox) -> Invocation:
        hooks_dir = sandbox.copy_hooks(sandbox.project / "plugins" / "dev-team")
        if head is not None:
            sandbox.write(_CONTRACT, head)
        sandbox.init_repo()
        return _write_call(_CONTRACT, content, hooks_dir=hooks_dir)

    return arrange


# ---------------------------------------------------------------------------
# pre_commit_knowledge_index, code_intelligence_nudge, banned-script scans
# ---------------------------------------------------------------------------


def _commit_with_staged_corpus(sandbox: Sandbox, builder_source: str) -> Invocation:
    sandbox.init_repo()
    sandbox.write("plugins/dev-team/knowledge/sample.md", "# Sample\n")
    sandbox.git("add", "-A")
    # The hook's documented test seam: the real builder checks the real index.
    builder = sandbox.write("fake_builder.py", builder_source)
    return _bash_call("git commit -m x", env={"KNOWLEDGE_INDEX_BUILDER": str(builder)})


def _stale_knowledge_index(sandbox: Sandbox) -> Invocation:
    return _commit_with_staged_corpus(
        sandbox,
        "import sys\nsys.stderr.write('index differs\\n')\nsys.exit(1)\n",
    )


def _multi_file_grep_in_careful_mode(sandbox: Sandbox) -> Invocation:
    _enable_careful_mode(sandbox)
    sandbox.write("graphify-out/graph.json", "{}\n")
    (sandbox.project / ".codegraph").mkdir()
    (sandbox.project / ".repowise").mkdir()
    return Invocation({"tool_name": "Grep", "tool_input": {"pattern": "widget"}})


def _redirect_to_shell_script(sandbox: Sandbox) -> Invocation:
    sandbox.write("plugins/dev-team/hooks/keep.py", "")
    sandbox.init_repo()
    return _bash_call("echo hi > plugins/dev-team/hooks/new.sh")


def _shell_script_in_worktree(sandbox: Sandbox) -> Invocation:
    # A tracked sibling keeps git from collapsing the new file into its parent.
    sandbox.write("plugins/dev-team/hooks/keep.py", "")
    sandbox.init_repo()
    sandbox.write("plugins/dev-team/hooks/new.sh", "echo hi\n")
    return _bash_call("true")


# ---------------------------------------------------------------------------
# Allow states: for each hook that can block, a call it lets through. Each stays
# clear of the paths that write a notice on stderr while allowing the call
# (a code-intelligence nudge, a truncated worktree scan, a skipped feature
# record check).
# ---------------------------------------------------------------------------


def _source_write(_sandbox: Sandbox) -> Invocation:
    return _write_call("src/widget.py")


def _destructive_outside_careful_mode(_sandbox: Sandbox) -> Invocation:
    return _bash_call("rm -rf ./data")


def _source_write_during_refactor(sandbox: Sandbox) -> Invocation:
    _enter_refactor_phase(sandbox)
    return _source_write(sandbox)


def _source_redirect_during_refactor(sandbox: Sandbox) -> Invocation:
    _enter_refactor_phase(sandbox)
    return _bash_call("echo x > src/widget.py")


def _first_verify_run(_sandbox: Sandbox) -> Invocation:
    return _bash_call("pytest -q")


def _stryker_with_mtp_coverage(sandbox: Sandbox) -> Invocation:
    _write_v3_project(sandbox)
    return _stryker(sandbox, version="5.0.0")


def _ledger_read(_sandbox: Sandbox) -> Invocation:
    return _bash_call(f"cat {_LEDGER}")


def _pr_without_a_double(sandbox: Sandbox) -> Invocation:
    _create_feature_branch(sandbox)
    return _bash_call(_PR_CREATE)


_COMPLETE_SPEC = "".join(
    f"## {section}\n\nText.\n\n"
    for section in (
        "Intent Description",
        "Architecture Specification",
        "Acceptance Criteria",
    )
)


def _complete_spec(_sandbox: Sandbox) -> Invocation:
    return _write_call("docs/specs/widget.md", _COMPLETE_SPEC)


def _fresh_knowledge_index(sandbox: Sandbox) -> Invocation:
    return _commit_with_staged_corpus(sandbox, "")


def _grep_without_an_index(sandbox: Sandbox) -> Invocation:
    _enable_careful_mode(sandbox)
    return Invocation({"tool_name": "Grep", "tool_input": {"pattern": "widget"}})


def _redirect_to_python_module(sandbox: Sandbox) -> Invocation:
    sandbox.write("plugins/dev-team/hooks/keep.py", "")
    sandbox.init_repo()
    return _bash_call("echo hi > plugins/dev-team/hooks/new.py")


def _python_module_in_worktree(sandbox: Sandbox) -> Invocation:
    sandbox.write("plugins/dev-team/hooks/keep.py", "")
    sandbox.init_repo()
    sandbox.write("plugins/dev-team/hooks/new.py", "")
    return _bash_call("true")


# ---------------------------------------------------------------------------
# Non-block runs of PreToolUse hooks
# ---------------------------------------------------------------------------


def _protected_config_write(_sandbox: Sandbox) -> Invocation:
    return _write_call(".claude/settings.json")


def _repeated_command(_sandbox: Sandbox) -> Invocation:
    return _bash_call("npm install", env={"DEV_TEAM_BASH_RETRY_THRESHOLD": "1"})


def _verify_command_with_threshold_zero(_sandbox: Sandbox) -> Invocation:
    return _bash_call("pytest -q", env={"DEV_TEAM_VERIFY_THRESHOLD": "0"})


_PROTO_PUSH_BLOCK = (
    "[BLOCK] proto_push_guard: proto/login is a local-only prototype branch and "
    "must not be pushed. Run /web-prototype graduate to publish a handoff branch "
    "for review instead.\n"
)


def _push_naming_a_prototype_branch(sandbox: Sandbox) -> Invocation:
    sandbox.init_repo()
    sandbox.git("branch", "proto/login")
    return _bash_call("git push fork proto/login")


def _bare_push_from_a_prototype_branch(sandbox: Sandbox) -> Invocation:
    sandbox.init_repo()
    sandbox.git("checkout", "-q", "-b", "proto/login")
    return _bash_call("git push")


def _bare_push_outside_a_repository(_sandbox: Sandbox) -> Invocation:
    return _bash_call("git push")


def _plain_command(_sandbox: Sandbox) -> Invocation:
    return _bash_call("ls")


def _path_with_a_jq_stub(sandbox: Sandbox) -> str:
    """A `PATH` with a `jq` on it, so a run does not depend on whether the
    machine has one."""
    stub = sandbox.write("stub-bin/jq", "#!/bin/sh\n")
    stub.chmod(0o755)
    return f"{stub.parent}{os.pathsep}{sandbox.env['PATH']}"


def _plain_command_with_jq_installed(sandbox: Sandbox) -> Invocation:
    """A command that is not a test run, with a `jq` on `PATH`."""
    return _bash_call("ls", env={"PATH": _path_with_a_jq_stub(sandbox)})


def _test_run_without_jq_on_path(sandbox: Sandbox) -> Invocation:
    no_tools = sandbox.project.parent / "empty-bin"
    no_tools.mkdir()
    return _bash_call("npm test", env={"PATH": str(no_tools)})


def _test_run(command: str, exit_code: int, env: Mapping[str, str]) -> Invocation:
    payload = {
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "tool_response": {"exit_code": exit_code, "output": ""},
    }
    return Invocation(payload, env=env)


def _red_to_green_in_a_language_without_an_adapter(sandbox: Sandbox) -> Invocation:
    """A failing then a passing `go test` run: the second is a RED-to-GREEN
    transition for which the gate has no mutation adapter."""
    env = {"PATH": _path_with_a_jq_stub(sandbox)}
    red = sandbox.run("mutation_gate.py", _test_run("go test ./...", 1, env))
    assert red == HookResult(0, "", "")
    return _test_run("go test ./...", 0, env)


def _malformed_smoke_report(sandbox: Sandbox) -> Invocation:
    sandbox.write("StrykerOutput/smoke/reports/mutation-report.json", "{not json")
    return _whole_scope_stryker(sandbox)


def _smoke_report_of(content: object) -> Callable[[Sandbox], Invocation]:
    """A smoke report that is valid JSON of any shape."""

    def arrange(sandbox: Sandbox) -> Invocation:
        sandbox.write_json("StrykerOutput/smoke/reports/mutation-report.json", content)
        return _whole_scope_stryker(sandbox)

    return arrange


def _pr_on_a_branch_unrelated_to_main(sandbox: Sandbox) -> Invocation:
    """`main` resolves as the base ref, but `feature` shares no history with it,
    so the diff against it cannot be computed."""
    sandbox.write("base.txt", "base\n")
    sandbox.init_repo()
    sandbox.git("checkout", "-q", "--orphan", "feature")
    sandbox.write("a.ts", "v1\n")
    sandbox.commit_all("unrelated root")
    return _bash_call(_PR_CREATE)


_DETECTOR_THAT_RAISES = (
    "_RECALL_BOUNDS_STATEMENT = ''\n"
    "\n"
    "\n"
    "def analyze_since(_root, _ref):\n"
    "    raise RuntimeError('detector failed')\n"
)


def _pr_with_a_failing_detector(sandbox: Sandbox) -> Invocation:
    """A plugin copy whose double detector raises, run against a real branch."""
    _create_feature_branch(sandbox)
    plugin_copy = sandbox.project.parent / "plugin-copy"
    hooks_dir = sandbox.copy_hooks(plugin_copy)
    detector = plugin_copy / "skills" / "test-design" / "scripts"
    detector.mkdir(parents=True)
    (detector / "internal_double_detector.py").write_text(
        _DETECTOR_THAT_RAISES, encoding="utf-8"
    )
    return _bash_call(_PR_CREATE, hooks_dir=hooks_dir)


def _grep_in_a_codegraph_project(sandbox: Sandbox) -> Invocation:
    (sandbox.project / ".codegraph").mkdir()
    return Invocation({"tool_name": "Grep", "tool_input": {"pattern": "widget"}})


def _plan_write_with_check_off(_sandbox: Sandbox) -> Invocation:
    return _write_call("plans/p.md", env={"DEV_TEAM_FEATURE_RECORD_GUARD": "off"})


# ---------------------------------------------------------------------------
# Non-block runs of PostToolUse hooks
# ---------------------------------------------------------------------------


def _edited_file(path: Path, tool: str = "Write") -> Invocation:
    return Invocation({"tool_name": tool, "tool_input": {"file_path": str(path)}})


def _implementation_edit_without_a_test(sandbox: Sandbox) -> Invocation:
    path = sandbox.write("src/calc.ts", "export const add = (a, b) => a + b;\n")
    return _edited_file(path)


_ARRAY_MUTATION = "function addItem(list, item) {\n  list.push(item);\n}\n"


def _js_file_with_an_array_mutation(sandbox: Sandbox) -> Invocation:
    return _edited_file(sandbox.write("src/widget.js", _ARRAY_MUTATION))


def _claude_md_over_the_limit(sandbox: Sandbox) -> Invocation:
    return _edited_file(sandbox.write("CLAUDE.md", "x" * 6000))


def _long_source_file(sandbox: Sandbox) -> Invocation:
    lines = "\n".join(f"// line {i}" for i in range(600))
    return _edited_file(sandbox.write("src/long.js", lines))


_COMPLIANT_AGENT = """---
name: widget-review
role: worker
context needs: diff-only
---

# Widget Review

## Detect
Checks widgets.

## Ignore
Handled by other agents.

## Skip
Skip generated files.

Output JSON with status/issues/summary.
Severity: error, warning, suggestion.
"""
# The same agent with no scope boundaries section: exactly one WARN.
_AGENT_WITHOUT_SCOPE = _COMPLIANT_AGENT.replace(
    "## Ignore\nHandled by other agents.\n\n", ""
)


def _agent_file(sandbox: Sandbox, content: str) -> Invocation:
    return _edited_file(sandbox.write("agents/widget-review.md", content), "Edit")


def _compliant_agent(sandbox: Sandbox) -> Invocation:
    return _agent_file(sandbox, _COMPLIANT_AGENT)


def agent_without_scope_boundaries(sandbox: Sandbox) -> Invocation:
    return _agent_file(sandbox, _AGENT_WITHOUT_SCOPE)


def _compliant_agent_with_eval_fixtures(sandbox: Sandbox) -> Invocation:
    sandbox.write_json("evals/expected/w.json", {"applicableAgents": ["widget-review"]})
    return _compliant_agent(sandbox)


def _skill_without_numbered_steps(sandbox: Sandbox) -> Invocation:
    content = (
        "---\nname: widget\nrole: worker\n---\n\n# Widget\n\n"
        "## Constraints\n\nBe concise. Parse the arguments.\n"
    )
    return _edited_file(sandbox.write("skills/widget/SKILL.md", content), "Edit")


def _config_file_edit(sandbox: Sandbox) -> Invocation:
    return _edited_file(sandbox.write("CLAUDE.md", "# Project\n"), "Edit")


def _other_file_edit(sandbox: Sandbox) -> Invocation:
    return _edited_file(sandbox.write("src/widget.py", "x = 1\n"), "Edit")


def _plugin_install_behind_upstream(sandbox: Sandbox) -> Invocation:
    """A git install of the plugin that is one commit behind its `origin`. The
    cache lives in the sandbox, not in the shared `/tmp`."""
    install = sandbox.project.parent / "plugin-install"
    hooks_dir = sandbox.copy_hooks(install)
    sandbox.git("-C", str(install), "init", "-q", "-b", "main")
    sandbox.git("-C", str(install), "add", "-A")
    sandbox.git("-C", str(install), "commit", "-q", "-m", "release")
    upstream = sandbox.project.parent / "plugin-upstream"
    sandbox.git("clone", "-q", str(install), str(upstream))
    sandbox.git("-C", str(upstream), "commit", "-q", "--allow-empty", "-m", "next")
    sandbox.git("-C", str(install), "remote", "add", "origin", str(upstream))
    return Invocation(
        {"tool_name": "Read", "tool_input": {"file_path": "README.md"}},
        env={"DEV_TEAM_VERSION_CHECK_CACHE_DIR": str(sandbox.project.parent / "tmp")},
        hooks_dir=hooks_dir,
    )


def _untracked_directory_over_the_scan_cap(sandbox: Sandbox) -> Invocation:
    """5001 untracked files in one new directory: one more than the scan walks."""
    sandbox.write("plugins/dev-team/hooks/keep.py", "")
    sandbox.init_repo()
    crowded = sandbox.project / "plugins" / "dev-team" / "hooks" / "crowded"
    crowded.mkdir()
    for number in range(5001):
        (crowded / f"f{number}.txt").touch()
    return _bash_call("true")


def _index_rebuild(
    builder_variable: str, edited: str, builder_script: str
) -> Callable[[Sandbox], Invocation]:
    """An edit that triggers an index rebuild with a stand-in builder script."""

    def arrange(sandbox: Sandbox) -> Invocation:
        builder = sandbox.write("builder.sh", f"#!/usr/bin/env bash\n{builder_script}")
        return Invocation(
            {"tool_name": "Edit", "tool_input": {"file_path": edited}},
            env={builder_variable: str(builder)},
        )

    return arrange


_CORPUS_FILE = "plugins/dev-team/knowledge/owasp-detection.md"
_SKILL_FILE = "plugins/dev-team/skills/foo/SKILL.md"
_KNOWLEDGE_BUILDER = "KNOWLEDGE_INDEX_BUILDER"
_SKILLS_BUILDER = "SKILLS_INDEX_BUILDER"
_BUILDER_WARNING = "echo 'warning: refusing include target foo \u2014 symlink' >&2\n"


_BASELINE_TEST = "test('carried over from TEST phase', () => {});\n"


def weaken_the_baseline_test(sandbox: Sandbox) -> None:
    """Edit the staged baseline test file during a REFACTOR phase."""
    sandbox.write("src/thing.test.js", "test('weakened', () => {});\n")


def _test_file_edited_during_refactor(sandbox: Sandbox) -> Invocation:
    sandbox.write("src/thing.js", "export const x = 1;\n")
    sandbox.init_repo()
    sandbox.write("src/thing.test.js", _BASELINE_TEST)
    sandbox.git("add", "src/thing.test.js")
    sandbox.write_json(
        ".claude/memory/build-phase.json",
        {
            "phase": "refactor",
            "step": "1.2",
            "written_at": _timestamp(),
            "test_files_staged": ["src/thing.test.js"],
        },
    )
    weaken_the_baseline_test(sandbox)
    return _bash_call("sed -i.bak s/weakened/x/ src/thing.test.js")


def _agent_dispatch(_sandbox: Sandbox) -> Invocation:
    # An unknown agent type: `subagent_skill_context` has no skills to add.
    tool_input = {"subagent_type": "unknown-agent", "prompt": "Build it."}
    return Invocation({"tool_name": "Agent", "tool_input": tool_input})


# ---------------------------------------------------------------------------
# Message fragments shared between cases. Literal on purpose: a baseline never
# imports its text from the hook it pins.
# ---------------------------------------------------------------------------

_PR_BYPASS_HINT = "To bypass: set PR_GATE_BYPASS_REASON as a real, inherited environment variable before this command runs (e.g. `export PR_GATE_BYPASS_REASON=<reason>`) — NOT as an inline `PR_GATE_BYPASS_REASON=<reason> gh pr create ...` prefix on the same line, which this hook cannot see and will not honor.\n"
_V3_BLOCK = "[BLOCK] Stryker on the xunit.v3 project 'Acme.Widgets.Tests' reports a FALSE ~0% score"
_FLOOR_COMMAND = (
    '  # set "coverage-analysis": "off" in stryker-config.json (config-file-only — there is no CLI flag)\n'
    "  dotnet-stryker -t mtp\n"
)


def _pr_block(reason: str) -> str:
    return f"{reason}\n\n{_PR_BYPASS_HINT}"


def _smoke_block(diagnostic: str) -> str:
    return (
        "[BLOCK] mutation-testing-smoke-gate: whole-scope Stryker.NET run detected\n"
        "\n"
        f"{diagnostic}\n"
        "\n"
        "The Step 1c smoke gate (see SKILL.md § Step 1c) requires a single-file\n"
        "mutation probe with Killed > 0 before authorizing a full run. This\n"
        "prevents the silent 0.00 % failure mode (see #554, #557).\n"
        "\n"
        "To run the smoke probe:\n"
        "\n"
        "  dotnet stryker --config-file stryker-config.json \\\n"
        "    --mutate 'path/to/one/covered/file.cs' \\\n"
        "    -O StrykerOutput/smoke\n"
        "\n"
        "Then re-run this command. To bypass this gate for a legitimate exception,\n"
        "set MUTATION_SMOKE_GATE_SKIP=1 in the environment (audit-logged).\n"
    )


def _shim_report(shim_dir: str) -> str:
    """The shim generator's output, as the guard indents it."""
    return (
        f"  Wrote {shim_dir}/Acme.Widgets.Tests.Mutation.csproj\n"
        f"  Wrote {shim_dir}/stryker-config.json\n"
        "  \n"
        "  Next (see SKILL.md / references/shim-howto.md):\n"
        '    1. If the product uses InternalsVisibleTo, add [assembly: InternalsVisibleTo("Acme.Widgets.Tests.Mutation")].\n'
        f"    2. Green baseline:  dotnet build {shim_dir} -c Release  &&  dotnet test {shim_dir} -c Release --no-build\n"
        "       (expect the SAME test count as Acme.Widgets.Tests, 0 failed)\n"
        f"    3. Kills-register gate: scope mutate to one small covered file, then  cd {shim_dir} && dotnet-stryker\n"
        f"    4. Widen mutate, then run the full mutation FROM the shim dir:  cd {shim_dir} && dotnet-stryker\n"
    )


def _scaffolded(shim_dir: str, floor_cd: str = "") -> str:
    """The message for a shim the guard has just scaffolded."""
    return (
        f"{_V3_BLOCK} — auto-scaffolded a xunit.v2 shim (perTest, 30s timeout):\n"
        f"{_shim_report(shim_dir)}"
        "Review the generated shim, then run mutation FROM it:\n"
        f"  cd {shim_dir} && dotnet-stryker\n"
        'If the product uses InternalsVisibleTo, add [assembly: InternalsVisibleTo("Acme.Widgets.Tests.Mutation")].\n'
        "Nothing in these sources blocked the shim, so no operator decision was needed. If you would rather not shim at all, the no-shim floor is:\n"
        f"{floor_cd}{_FLOOR_COMMAND}"
    )


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

NEVER_BLOCKS: tuple[BlockCase, ...] = ()

REGISTRY: dict[str, tuple[BlockCase, ...]] = {
    "acceptance_examination_recorder.py": NEVER_BLOCKS,
    "agent_dispatch_ledger.py": NEVER_BLOCKS,
    "autocompact_setup_nudge.py": NEVER_BLOCKS,
    "bash_regulator.py": NEVER_BLOCKS,
    "bash_retry_guard.py": NEVER_BLOCKS,
    "boundary_events_write_guard.py": (
        BlockCase(
            rule="ledger-write-blocked",
            matched_rule="ledger-write-blocked",
            variant="write",
            arrange=_ledger_write,
            message=(
                "BLOCKED: Direct write to '.claude/metrics/boundary-events.jsonl' is not allowed.\n"
                "This file is the boundary-events accountability ledger (#859) — it is append-only from the session's perspective.\n"
                "Use emit_boundary_event() in plugins/dev-team/hooks/lib/boundary_events.py instead of writing to it directly.\n"
            ),
        ),
        BlockCase(
            rule="ledger-write-blocked",
            matched_rule="ledger-write-blocked",
            variant="bash",
            arrange=_ledger_redirect,
            message=(
                "BLOCKED: This Bash command writes to '.claude/metrics/boundary-events.jsonl', which is not allowed.\n"
                "This file is the boundary-events accountability ledger (#859) — it is append-only from the session's perspective.\n"
                "Use 'python3 plugins/dev-team/hooks/lib/boundary_events.py --event <dispatch-failure|doc-only|gate-ran|single-agent> --subject-hash <hash> ...' instead of writing to it from Bash — an arbitrary row isn't CLI-constructible by design (that CLI only accepts a closed --event vocabulary); this exact row needs a Python-side hook change instead.\n"
            ),
        ),
    ),
    "checkpoint_dispatch_instrument.py": NEVER_BLOCKS,
    "code_intelligence_nudge.py": (
        BlockCase(
            rule="careful-mode-exploration",
            user_remedy=True,
            arrange=_multi_file_grep_in_careful_mode,
            on_stdout=False,
            message=(
                "[code-intelligence-nudge] Multiple code-intelligence indexes found. Pick whichever matches your question:\n"
                '- graphify query "<question>" — cross-artifact: code + docs + schemas + infra (non-code content; not a faster CodeGraph/Repowise)\n'
                "- repowise get_context / get_risk / get_why — risk, rationale, code health, dead code (not raw call-graph structure)\n"
                "- codegraph_explore — structure, call graph, blast radius (not risk, rationale, or non-code content)\n"
                "Grep/Glob/Read for confirming a specific detail. [blocked by /careful]\n"
            ),
        ),
    ),
    "code_intelligence_turn_mark.py": NEVER_BLOCKS,
    "codegraph_bootstrap.py": NEVER_BLOCKS,
    "contract_version_guard.py": (
        BlockCase(
            rule="contract-version-missing",
            matched_rule="contract-version-missing",
            arrange=_contract_write("No frontmatter.\n", head=None),
            on_stdout=False,
            message="contract-version-guard: initial add of plugins/dev-team/knowledge/security-primitives-contract.md must include a 'version:' field in frontmatter.\n",
        ),
        BlockCase(
            rule="contract-version-removed",
            matched_rule="contract-version-removed",
            arrange=_contract_write("No frontmatter.\n", head=_CONTRACT_V1),
            on_stdout=False,
            message="contract-version-guard: proposed edit removes or blanks the 'version:' field. The contract MUST carry a semver version string.\n",
        ),
        BlockCase(
            rule="contract-version-missing-bump",
            matched_rule="contract-version-missing-bump",
            arrange=_contract_write(
                _CONTRACT_V1.replace("Original", "Changed"), head=_CONTRACT_V1
            ),
            on_stdout=False,
            message=(
                "contract-version-guard: edit to plugins/dev-team/knowledge/security-primitives-contract.md changes the body without bumping 'version:'.\n"
                "\n"
                "  current HEAD version: 1.0.0\n"
                "  proposed version:     1.0.0\n"
                "\n"
                "Per the contract's semver policy:\n"
                "  - PATCH (1.0.0 → next) for typos / clarifications / doc polish\n"
                "  - MINOR (e.g. 1.x → 1.(x+1)) for additive changes (new optional fields, new enum values, new agent/skill IDs)\n"
                "  - MAJOR (e.g. 1.y → 2.0.0) for breaking changes (renamed/removed fields, new required fields)\n"
                "\n"
                "Bump the version to match your change, then retry the edit.\n"
            ),
        ),
    ),
    "cost_meter.py": NEVER_BLOCKS,
    "destructive_guard.py": (
        BlockCase(
            rule="careful-mode",
            matched_rule="File destruction: rm -rf",
            user_remedy=True,
            arrange=_destructive_in_careful_mode,
            message=(
                "BLOCKED: Destructive command detected (File destruction: rm -rf).\n"
                "Command: rm -rf ./data\n"
                "Careful mode is active. This command has been blocked.\n"
                "Use /careful off to disable careful mode, or confirm with the user.\n"
            ),
        ),
        BlockCase(
            rule="default-branch-escalation",
            matched_rule="git push --force",
            user_remedy=True,
            arrange=_force_push_to_default_branch,
            message=(
                "BLOCKED: Destructive command detected (Git destruction: git push --force).\n"
                "Command: git push --force origin main\n"
                "This command targets the default branch (main); force-push, reset, and branch-delete are hard-blocked on the default branch regardless of careful mode.\n"
                "Set DEV_TEAM_GUARD_OVERRIDE=1 for this single command to override, or confirm with the user.\n"
            ),
        ),
    ),
    "eval_compliance_check.py": NEVER_BLOCKS,
    "feature_record_guard.py": (
        BlockCase(
            rule="feature-record-violation",
            matched_rule="feature-record-violation",
            arrange=_spec_without_sections,
            message=(
                "[BLOCK] feature record: docs/specs/widget.md - 3 violation(s) introduced\n"
                "\n"
                'WHAT: The spec has no "## Intent Description" section, or it is empty. [spec-missing-section]\n'
                "WHY: A plan built on an incomplete spec has no intent or criteria to check against.\n"
                'HOW: Add "## Intent Description" with at least one line of text.\n'
                "\n"
                'WHAT: The spec has no "## Architecture Specification" section, or it is empty. [spec-missing-section]\n'
                "WHY: A plan built on an incomplete spec has no intent or criteria to check against.\n"
                'HOW: Add "## Architecture Specification" with at least one line of text.\n'
                "\n"
                'WHAT: The spec has no "## Acceptance Criteria" section, or it is empty. [spec-missing-section]\n'
                "WHY: A plan built on an incomplete spec has no intent or criteria to check against.\n"
                'HOW: Add "## Acceptance Criteria" with at least one line of text.\n'
            ),
        ),
    ),
    "internal_double_gate.py": (
        BlockCase(
            rule="unwaived-high-finding",
            matched_rule="unwaived-high-finding",
            user_remedy=True,
            arrange=_unwaived_double_in_diff,
            message=(
                "[BLOCK] internal-double-gate: unwaived internal-collaborator double(s) in this diff\n"
                "\n"
                "<PROJECT>/tests/test_new.py:1: high — mock_construct of 'SmtpGateway'. add a `double-waiver: B<n> — <reason>` comment at the double site naming why SmtpGateway can't stay real, or use the real collaborator. See knowledge/internal-collaborator-doubling.md.\n"
                "\n"
                "Recall bounds: type resolution is name-based, not fully-qualified — a same-named third-party type can false-positive, and a re-exported/aliased first-party type can be missed. Waiver checks verify syntax for B1/B3 (undecidable per the epic) and one mechanical ambient-API evidence check for B2 only — never full waiver truth. test-smell-review owns the final judgment call in every case.\n"
                "\n"
                'This hook only flags findings among files changed in this diff; the required "Plugin content & hooks" CI check re-scans the whole repo unfiltered on every PR and is the actual completeness guarantee, not this hook. Fix the double, or add an inline `double-waiver: B<n> — <reason>` comment naming one of the three blockers — see knowledge/internal-collaborator-doubling.md.\n'
                "\n"
                "To bypass this gate for a legitimate exception, set INTERNAL_DOUBLE_GATE_BYPASS_REASON in the environment (audit-logged)."
            ),
        ),
    ),
    "js_fp_review.py": NEVER_BLOCKS,
    "knowledge_index.py": NEVER_BLOCKS,
    "mcp_json_repowise_nudge.py": NEVER_BLOCKS,
    "mutation_gate.py": NEVER_BLOCKS,
    "mutation_testing_smoke_gate.py": (
        BlockCase(
            rule="mutation-smoke-report-missing",
            matched_rule="mutation-smoke-report-missing",
            user_remedy=True,
            arrange=_whole_scope_stryker,
            message=_smoke_block(
                "no smoke report at <PROJECT>/StrykerOutput/smoke/reports/mutation-report.json"
            ),
        ),
        BlockCase(
            rule="mutation-smoke-switch-not-observed",
            matched_rule="mutation-smoke-switch-not-observed",
            user_remedy=True,
            arrange=_smoke_report("Survived"),
            message=_smoke_block(
                "killed=0 survived=1 — mutation-switch not observing mutations at runtime (see #554, #557 and SKILL.md Step 1c diagnostic checklist)"
            ),
        ),
        BlockCase(
            rule="mutation-smoke-no-scored-mutants",
            matched_rule="mutation-smoke-no-scored-mutants",
            user_remedy=True,
            arrange=_smoke_report("NoCoverage"),
            message=_smoke_block(
                "no scored mutants in smoke report — pick a different probe file with real test coverage"
            ),
        ),
    ),
    "pending_review_notify.py": NEVER_BLOCKS,
    "phase_marker.py": NEVER_BLOCKS,
    "post_compact_state_reinject.py": NEVER_BLOCKS,
    "post_format.py": NEVER_BLOCKS,
    "post_lint.py": NEVER_BLOCKS,
    "pr_gate_write_guard.py": (
        BlockCase(
            rule="gate-file-write-blocked",
            matched_rule="gate-file-write-blocked",
            variant="write",
            arrange=_gate_file_write,
            on_stdout=False,
            message=_GATE_BLOCK_MESSAGE,
        ),
        BlockCase(
            rule="gate-file-write-blocked",
            matched_rule="gate-file-write-blocked",
            variant="bash",
            arrange=_gate_file_redirect,
            on_stdout=False,
            message=_GATE_BLOCK_MESSAGE,
        ),
        BlockCase(
            rule="round-ledger-write-blocked",
            matched_rule="round-ledger-write-blocked",
            variant="write",
            arrange=_round_ledger_write,
            on_stdout=False,
            message=_ROUND_LEDGER_BLOCK_MESSAGE,
        ),
    ),
    "pre_commit_knowledge_index.py": (
        BlockCase(
            rule="stale-knowledge-index",
            arrange=_stale_knowledge_index,
            on_stdout=False,
            message=(
                "knowledge/index.json is stale; the auto-rebuild ran but you must stage the result.\n"
                "\n"
                "  1. python3 plugins/dev-team/hooks/lib/build_knowledge_index.py\n"
                "  2. git add plugins/dev-team/knowledge/index.json\n"
                "\n"
                "Diff (expected vs working tree):\n"
                "index differs\n"
            ),
        ),
    ),
    "pre_pr_review.py": (
        BlockCase(
            rule="pre-pr-review",
            matched_rule="pre-pr-review",
            user_remedy=True,
            arrange=_pr_without_gate_file,
            message=_pr_block(
                "BLOCKED: Code review required before opening a PR.\n"
                "\n"
                "Run /dev-team:code-review scoped to this branch's diff vs. its base, then\n"
                "retry `gh pr create` — the PR will be allowed once review passes."
            ),
        ),
        BlockCase(
            rule="gate-setup-failure-base-ref",
            matched_rule="gate-setup-failure-base-ref",
            user_remedy=True,
            arrange=_pr_outside_a_repo,
            message=_pr_block(
                "BLOCKED: Could not determine the review-gate's own state (the branch diff or the .claude/memory/.pr-review-passed path) — check that .claude/memory is a writable directory and the git repository is healthy; this is an infra problem, not evidence that no review happened.\n"
                "Failed check (base-ref): the branch's base ref could not be resolved."
            ),
        ),
        BlockCase(
            rule="dispatch-ledger-read-failure",
            matched_rule="dispatch-ledger-read-failure",
            user_remedy=True,
            arrange=_pr_without_ledger,
            message=_pr_block(
                "BLOCKED: Could not read the dispatch ledger (.claude/metrics/boundary-events.jsonl) — check hook registration; this is an infra problem, not evidence that no review happened."
            ),
        ),
        BlockCase(
            rule="registry-read-failure",
            matched_rule="registry-read-failure",
            user_remedy=True,
            arrange=_pr_without_agent_registry,
            message=_pr_block(
                "BLOCKED: Could not read the registered review-agent set — cannot prove no dispatch failure exists for this content; this is an infra problem, not evidence that no review happened."
            ),
        ),
        BlockCase(
            rule="dispatch-failure-veto",
            matched_rule="dispatch-failure-veto",
            user_remedy=True,
            arrange=_pr_with_ledger("dispatch-failure"),
            message=_pr_block(
                "BLOCKED: Dispatch failure recorded for security-review — this is a dispatch/infra failure, not a code-review finding.\n"
                "\n"
                "Run /dev-team:code-review again against this same, unchanged branch diff — a clean rerun clears this block."
            ),
        ),
        BlockCase(
            rule="dispatch-evidence-stale",
            matched_rule="dispatch-evidence-stale",
            user_remedy=True,
            arrange=_pr_with_ledger("record", age=timedelta(hours=2)),
            message=_pr_block(
                "BLOCKED: Review-agent dispatch evidence found but outside the 1800s window — run /dev-team:code-review again before opening a PR."
            ),
        ),
        BlockCase(
            rule="dispatch-evidence-different-content",
            matched_rule="dispatch-evidence-different-content",
            user_remedy=True,
            arrange=_pr_with_ledger("record", subject_hash="other-content"),
            message=_pr_block(
                "BLOCKED: Review-agent dispatch evidence found, but for different branch-diff content (the branch changed since that review) — run /dev-team:code-review again before opening a PR."
            ),
        ),
        BlockCase(
            rule="dispatch-evidence-missing",
            matched_rule="dispatch-evidence-missing",
            user_remedy=True,
            arrange=_pr_with_ledger("warn"),
            message=_pr_block(
                "BLOCKED: No genuine review-agent dispatch found in the last 1800s — run /dev-team:code-review (scoped to this branch's diff vs. its base) before opening a PR."
            ),
        ),
    ),
    "pre_tool_guard.py": (
        BlockCase(
            rule="freeze-scope-lock",
            matched_rule="freeze-scope-lock",
            user_remedy=True,
            arrange=_frozen_scope,
            message=(
                "BLOCKED: Freeze mode is active. Only files matching the allowed patterns can be edited.\n"
                "File: README.md\n"
                "Allowed: src/*\n"
                "docs/*\n"
                "Use /unfreeze to lift the scope lock.\n"
            ),
        ),
        BlockCase(
            rule="sensitive-path",
            matched_rule="sensitive-path",
            user_remedy=True,
            arrange=_sensitive_path,
            message=(
                "BLOCKED: Write to '.env' is not allowed.\n"
                "This path matches a sensitive-file pattern in .claude/hooks/guards.json.\n"
                "If this write is intentional, confirm with the user before proceeding.\n"
            ),
        ),
    ),
    "proto_push_guard.py": (
        BlockCase(
            rule="named-ref",
            arrange=_push_naming_a_prototype_branch,
            on_stdout=False,
            message=_PROTO_PUSH_BLOCK,
        ),
        BlockCase(
            rule="bare-push",
            arrange=_bare_push_from_a_prototype_branch,
            on_stdout=False,
            message=_PROTO_PUSH_BLOCK,
        ),
        BlockCase(
            rule="unreadable-branch",
            arrange=_bare_push_outside_a_repository,
            on_stdout=False,
            message=(
                "[BLOCK] proto_push_guard: the branch could not be checked (the "
                "current branch could not be read), so this push is blocked in "
                "case it sends a local-only prototype branch. Name the branch to "
                "push, or run it where the current branch can be read.\n"
            ),
        ),
    ),
    "refactor_test_bash_guard.py": (
        BlockCase(
            rule="redirect",
            matched_rule="redirect",
            arrange=_test_redirect_during_refactor,
            message=(
                "[BLOCK] Tests are frozen during REFACTOR (step 2.1).\n"
                "A refactor step must never change a test — refactoring is\n"
                "behavior-preserving by definition (tests-frozen invariant, Rec 4,\n"
                "docs/experiments/RECOMMENDATIONS.md).\n"
                "File: tests/test_widget.py\n"
                "Recovery: leave REFACTOR and return to the TEST phase, make the\n"
                "test change there, re-verify the full suite green (pasted\n"
                "evidence), then re-enter REFACTOR.\n"
            ),
        ),
    ),
    "refactor_test_freeze_guard.py": (
        BlockCase(
            rule="refactor-test-freeze",
            matched_rule="refactor-test-freeze",
            arrange=_test_write_during_refactor,
            message=(
                "[BLOCK] Tests are frozen during REFACTOR (step 2.1).\n"
                "A refactor step must never change a test — refactoring is\n"
                "behavior-preserving by definition (tests-frozen invariant, Rec 4,\n"
                "docs/experiments/RECOMMENDATIONS.md).\n"
                "File: tests/test_widget.py\n"
                "Recovery: leave REFACTOR and return to the TEST phase, make the test\n"
                "change there, re-verify the full suite green (pasted evidence), then\n"
                "re-enter REFACTOR.\n"
            ),
        ),
    ),
    "refactor_test_revert_guard.py": NEVER_BLOCKS,
    "repo_review_nudge.py": NEVER_BLOCKS,
    "review_verdict_recorder.py": NEVER_BLOCKS,
    "scan_bash_command_for_banned_scripts.py": (
        BlockCase(
            rule="banned-script-write",
            user_remedy=True,
            arrange=_redirect_to_shell_script,
            message="[BLOCK] plugins/dev-team/hooks/new.sh is a shell-script write under plugins/dev-team/. Every shipped script there must be Python 3.10+ stdlib-only (ADR 0014/0015; repo CLAUDE.md § Script authoring). Write a .py module instead, or confirm this is genuinely one of the two documented bootstrap-shim exceptions (plugins/dev-team/install.sh, plugins/dev-team/hooks/py.sh).\n",
        ),
    ),
    "scan_worktree_for_banned_scripts.py": (
        BlockCase(
            rule="banned-script-present",
            user_remedy=True,
            arrange=_shell_script_in_worktree,
            message="[BLOCK] Shell script(s) present under plugins/dev-team/ — every shipped script there must be Python 3.10+ stdlib-only (ADR 0014/0015; repo CLAUDE.md § Script authoring): plugins/dev-team/hooks/new.sh. Remove or convert to .py, or confirm this is genuinely one of the two documented bootstrap-shim exceptions (plugins/dev-team/install.sh, plugins/dev-team/hooks/py.sh).\n",
        ),
    ),
    "session_learning_trigger.py": NEVER_BLOCKS,
    "skills_index.py": NEVER_BLOCKS,
    "stryker_xunit_shim_guard.py": (
        BlockCase(
            rule="shim-exists",
            arrange=_shim_exists,
            message=f"{_V3_BLOCK} — a v2 shim already exists.\nRun mutation FROM the shim dir: cd ../Acme.Widgets.Tests.Mutation && dotnet-stryker\n",
        ),
        BlockCase(
            rule="shim-scaffolded",
            arrange=_shim_missing,
            message=_scaffolded("../Acme.Widgets.Tests.Mutation"),
        ),
        BlockCase(
            rule="solution-mode",
            arrange=_solution_root,
            message=(
                "[BLOCK] `dotnet stryker` at this solution root enters solution mode and binds to\n"
                "xunit.v3 test project(s), reporting a FALSE ~0% score (Stryker.NET can't observe\n"
                "kills through xunit.v3 — MTP; stryker-net #3237/#3629/#3094). Handling each:\n"
                "\n"
                + _scaffolded(
                    "tests/Acme.Widgets.Tests.Mutation",
                    floor_cd="  cd tests/Acme.Widgets.Tests\n",
                )
                + "\n"
                "Run each shim from its own directory (no .sln in scope forces project mode).\n"
            ),
        ),
        BlockCase(
            rule="version-unknown",
            user_remedy=True,
            arrange=_unknown_version,
            message=(
                "Note: Stryker.NET's version could not be determined (`dotnet`/`dotnet stryker --version` unavailable or unparseable) — failing closed to the pre-5.0.0, shim-required assumption below. Set DEV_TEAM_STRYKER_NET_VERSION=<X.Y.Z> to override if the installed version is actually >= 5.0.0 (#2184).\n"
                "\n"
                f"{_V3_BLOCK} — a v2 shim already exists.\n"
                "Run mutation FROM the shim dir: cd ../Acme.Widgets.Tests.Mutation && dotnet-stryker\n"
            ),
        ),
        BlockCase(
            rule="operator-decision-required",
            user_remedy=True,
            arrange=_v3_only_sources,
            message=(
                f"{_V3_BLOCK}, and the operator has to choose how to handle it:\n"
                "\n"
                "1 test file in 'Acme.Widgets.Tests' use assert-skip, which the xunit.v2 shim can't compile.\n"
                "\n"
                "What's blocking:\n"
                "  - assert-skip (no-v2-equivalent, coverage-bearing) — 1 hit(s) in 1 file(s)\n"
                '      WidgetTests.cs:4  public void Skips() { Assert.Skip("not here"); }\n'
                "\n"
                "1 of these hit(s) are coverage-BEARING: excluding them leaves their lines unmeasured, so mutants there will report as survivors.\n"
                "\n"
                "Your options (pick one — this is the operator's call):\n"
                "  port: Port the flagged files to v2-compatible syntax\n"
                "      Tradeoff: Cheapest when only a couple of files/constructs are flagged, and the only option that leaves mutation coverage complete. Costs test edits in the real project (the shim links the same sources, so one edit serves both) and each replacement must still compile under v3.\n"
                "  exclude: Exclude the flagged files from the shim's compile set\n"
                "      Tradeoff: No test edits — generate_shim.py --compile-exclude drops them and the shim measures the rest. The excluded files stay UNMEASURED by mutation, so every mutant they alone would have killed shows up as a survivor. Safe for coverage-neutral hits, blinding for coverage-bearing ones.\n"
                "  skip: Temporarily deactivate/skip just the offending tests\n"
                '      Tradeoff: Deactivate the tests instead of rewriting what they assert — a smaller edit than a full port. It clears the gate ONLY where the deactivation itself removes the offending construct, e.g. [Fact(Explicit = true)] becoming [Fact(Skip = "...")]. A construct in the test BODY (Assert.Skip, TestContext) or on a data attribute ([AutoData], TheoryDataRow) stays in the source the shim links, so deactivating alone will not make it compile — those need port or exclude. The deactivated tests stop protecting their code meanwhile: scaffolding to undo at teardown, not a permanent change.\n'
                "  degrade: Degrade to the no-shim floor (single slow advisory pass)\n"
                "      Tradeoff: Drives the REAL v3 suite (dotnet-stryker -t mtp with coverage-analysis off), so nothing is excluded and nothing is edited — but it is whole-suite-per-mutant, so expect a single, much slower advisory pass and no mutant-kill loop.\n"
                "\n"
                "Present these four options to the operator (AskUserQuestion) and let them pick. Do NOT choose on their behalf, and do not silently take the degrade path — that is the failure this gate exists to prevent.\n"
                "Then record their choice so this gate can let the run through:\n"
                '  sh "<PLUGIN>/hooks/py.sh" "<PLUGIN>/hooks/lib/xunit_v3_operator_gate.py" record --project Acme.Widgets.Tests --choice <port|exclude|skip|degrade> --fingerprint 1d1cfeb15c800116\n'
            ),
        ),
        BlockCase(
            rule="operator-chose-exclude",
            arrange=_recorded_choice("exclude"),
            message=(
                f"{_V3_BLOCK} — scaffolded a xunit.v2 shim with the operator's exclusions\n"
                "(1 file(s) dropped from the shim's compile set, so they stay UNMEASURED by mutation):\n"
                f"{_shim_report('../Acme.Widgets.Tests.Mutation')}"
                "Run mutation FROM the shim dir:\n"
                "  cd ../Acme.Widgets.Tests.Mutation && dotnet-stryker\n"
            ),
        ),
        BlockCase(
            rule="operator-chose-degrade",
            arrange=_recorded_choice("degrade"),
            message=(
                f"{_V3_BLOCK} — the operator chose 'degrade': skip the shim and run the no-shim floor instead.\n"
                "It drives the real xunit.v3 suite, so the score is real but whole-suite-per-mutant (slow, single advisory pass, no kill loop):\n"
                f"{_FLOOR_COMMAND}"
            ),
        ),
        BlockCase(
            rule="operator-chose-port",
            arrange=_recorded_choice("port"),
            message=(
                f"{_V3_BLOCK} — the operator chose 'port', which is not done yet.\n"
                "Port these to v2-compatible forms in the REAL test project (the shim links the same sources, so one edit serves both), then re-run — the guard scaffolds automatically once the sources are clean:\n"
                '  - WidgetTests.cs:4  assert-skip  public void Skips() { Assert.Skip("not here"); }\n'
                "See the stryker-xunit-v2-shim skill, Step 3 for the v3->v2 replacements.\n"
            ),
        ),
        BlockCase(
            rule="operator-chose-skip",
            user_remedy=True,
            arrange=_recorded_choice("skip"),
            message=(
                f"{_V3_BLOCK} — the operator chose 'skip', which is not done yet.\n"
                "Deactivate/skip these tests for the duration of the measurement in the REAL test project (the shim links the same sources, so one edit serves both), then re-run — the guard scaffolds automatically once the sources are clean:\n"
                '  - WidgetTests.cs:4  assert-skip  public void Skips() { Assert.Skip("not here"); }\n'
                "See the stryker-xunit-v2-shim skill, Step 3 for the v3->v2 replacements.\n"
                "NOTE: deactivating a test removes it from the RUN, not from the SOURCE the shim compiles. It clears this gate only where the deactivation removes the construct itself (e.g. [Fact(Explicit = true)] -> [Fact(Skip = \"...\")]). For a construct in the test body or on a data attribute, re-record as 'port' or 'exclude'.\n"
            ),
        ),
    ),
    "subagent_completion_guard.py": NEVER_BLOCKS,
    "subagent_skill_context.py": NEVER_BLOCKS,
    "task_completion_metrics.py": NEVER_BLOCKS,
    "tdd_guard.py": NEVER_BLOCKS,
    "telemetry.py": NEVER_BLOCKS,
    "tier_dispatch_recorder.py": NEVER_BLOCKS,
    "token_efficiency_review.py": NEVER_BLOCKS,
    "verify_guard.py": (
        BlockCase(
            rule="verify-repeat-threshold",
            matched_rule="verify-repeat-threshold",
            user_remedy=True,
            arrange=_verify_command_at_threshold,
            message=(
                "[BLOCK] verify-guard: This verify command has run 1 consecutive times without a code change.\n"
                "\n"
                "  No Edit/Write/NotebookEdit happened between these runs — that's a stuck loop, not TDD's RED/GREEN/REFACTOR pattern (which always has a real edit between repeats of the same command).\n"
                "  Run a systematic-debugging pass (see the systematic-debugging skill) to find the root cause, then make the code change the tests are waiting for before re-running this command.\n"
                "  If the root cause is understood but unresolvable in scope, stop and escalate per /build's Escalation step instead of retrying again.\n"
                "  To suppress this block, set DEV_TEAM_VERIFY_THRESHOLD=0.\n"
            ),
        ),
    ),
    "verify_guard_edit_marker.py": NEVER_BLOCKS,
    "version_check.py": NEVER_BLOCKS,
}

ALLOW_STATES: dict[str, Callable[[Sandbox], Invocation]] = {
    "boundary_events_write_guard.py": _ledger_read,
    "code_intelligence_nudge.py": _grep_without_an_index,
    "contract_version_guard.py": _contract_write(
        _CONTRACT_V1.replace("1.0.0", "1.0.1").replace("Original", "Changed"),
        head=_CONTRACT_V1,
    ),
    "destructive_guard.py": _destructive_outside_careful_mode,
    "feature_record_guard.py": _complete_spec,
    "internal_double_gate.py": _pr_without_a_double,
    "mutation_testing_smoke_gate.py": _smoke_report("Killed"),
    "pr_gate_write_guard.py": _gate_file_removal,
    "pre_commit_knowledge_index.py": _fresh_knowledge_index,
    "pre_pr_review.py": _pr_with_full_panel,
    "pre_tool_guard.py": _source_write,
    "proto_push_guard.py": _plain_command,
    "refactor_test_bash_guard.py": _source_redirect_during_refactor,
    "refactor_test_freeze_guard.py": _source_write_during_refactor,
    "scan_bash_command_for_banned_scripts.py": _redirect_to_python_module,
    "scan_worktree_for_banned_scripts.py": _python_module_in_worktree,
    "stryker_xunit_shim_guard.py": _stryker_with_mtp_coverage,
    "verify_guard.py": _first_verify_run,
}


_SMOKE_SCHEMA_DRIFT = (
    "ADVISORY: mutation-testing-smoke-gate: report at "
    "<PROJECT>/StrykerOutput/smoke/reports/mutation-report.json lacks the "
    "mutants[] key \u2014 not the mutation-testing-elements shape; cannot "
    "enforce gate"
)

_NOT_HELD = "This command was not held. The action is hard to reverse. Tell the user what changed."

# Hooks that warn: the exact text each delivers. Literal on purpose, like the
# block baselines.
_WARNING_CASES: dict[str, tuple[NonBlockCase, ...]] = {
    "pre_tool_guard.py": (
        NonBlockCase(
            rule="protected-config",
            arrange=_protected_config_write,
            user=True,
            repeats=2,
            warning=(
                "WARNING: '.claude/settings.json' is a protected configuration file.\n"
                "This write was not held. Tell the user what changed in it."
            ),
        ),
    ),
    "destructive_guard.py": (
        NonBlockCase(
            rule="caution",
            arrange=_destructive_outside_careful_mode,
            user=True,
            repeats=2,
            warning=(
                "CAUTION: Destructive command detected (File destruction: rm -rf).\n"
                "Command: rm -rf ./data\n"
                f"{_NOT_HELD}"
            ),
        ),
        NonBlockCase(rule="ordinary-command", arrange=_plain_command),
    ),
    "bash_retry_guard.py": (
        NonBlockCase(
            rule="repeated-command",
            arrange=_repeated_command,
            warning=(
                "bash-retry-guard: This command has run 1 consecutive times.\n"
                "  If it keeps failing, investigate the root cause rather than retrying.\n"
                "  Set DEV_TEAM_BASH_RETRY_THRESHOLD=0 to disable this warning."
            ),
        ),
    ),
    "verify_guard.py": (
        NonBlockCase(
            rule="threshold-zero", arrange=_verify_command_with_threshold_zero
        ),
    ),
    "internal_double_gate.py": (
        NonBlockCase(
            rule="gate-not-enforced",
            arrange=_pr_outside_a_repo,
            user=True,
            repeats=2,
            warning=(
                "ADVISORY: internal-double-gate: could not resolve the branch's base "
                "ref \u2014 gate not enforced this run"
            ),
        ),
        NonBlockCase(
            rule="changed-files-unresolved",
            arrange=_pr_on_a_branch_unrelated_to_main,
            user=True,
            repeats=2,
            warning=(
                "ADVISORY: internal-double-gate: could not resolve changed files "
                "since 'main' \u2014 gate not enforced this run (never falls back to "
                "blocking on the unscoped/unfiltered result)"
            ),
        ),
        NonBlockCase(
            rule="detector-raised",
            arrange=_pr_with_a_failing_detector,
            user=True,
            repeats=2,
            warning=(
                "ADVISORY: internal-double-gate: detector raised "
                "RuntimeError('detector failed') \u2014 gate not enforced this run"
            ),
        ),
    ),
    "mutation_testing_smoke_gate.py": (
        NonBlockCase(
            rule="malformed-report",
            arrange=_malformed_smoke_report,
            user=True,
            repeats=2,
            warning=(
                "ADVISORY: mutation-testing-smoke-gate: report at "
                "<PROJECT>/StrykerOutput/smoke/reports/mutation-report.json is not "
                "valid JSON \u2014 cannot enforce gate; command not blocked"
            ),
        ),
        NonBlockCase(
            rule="report-without-mutants",
            arrange=_smoke_report_of({}),
            user=True,
            repeats=2,
            warning=_SMOKE_SCHEMA_DRIFT,
        ),
        NonBlockCase(
            rule="report-is-a-list",
            arrange=_smoke_report_of([]),
            user=True,
            repeats=2,
            warning=_SMOKE_SCHEMA_DRIFT,
        ),
    ),
    "code_intelligence_nudge.py": (
        NonBlockCase(
            rule="exploration-nudge",
            arrange=_grep_in_a_codegraph_project,
            warning=(
                "[code-intelligence-nudge] CodeGraph is initialized in this project. "
                "Prefer codegraph_explore \u2014 structure, call graph, blast radius "
                "(not risk, rationale, or non-code content) for multi-file "
                "exploration; Grep/Glob/Read for confirming a specific detail."
            ),
        ),
    ),
    "feature_record_guard.py": (
        NonBlockCase(
            rule="check-skipped",
            arrange=_plan_write_with_check_off,
            user=True,
            warning="feature record check skipped: DEV_TEAM_FEATURE_RECORD_GUARD=off",
        ),
    ),
}

_POST_TOOL_USE_WARNING_CASES: dict[str, tuple[NonBlockCase, ...]] = {
    "knowledge_index.py": (
        NonBlockCase(
            rule="builder-warning",
            arrange=_index_rebuild(_KNOWLEDGE_BUILDER, _CORPUS_FILE, _BUILDER_WARNING),
            event="PostToolUse",
            repeats=2,
            warning=(
                "[knowledge-index] warning: refusing include target foo \u2014 symlink"
            ),
        ),
        NonBlockCase(
            rule="rebuild-failed",
            arrange=_index_rebuild(
                _KNOWLEDGE_BUILDER, _CORPUS_FILE, "echo boom >&2\nexit 1\n"
            ),
            event="PostToolUse",
            repeats=2,
            warning="[knowledge-index] rebuild failed: boom",
        ),
        NonBlockCase(
            rule="clean-rebuild",
            arrange=_index_rebuild(_KNOWLEDGE_BUILDER, _CORPUS_FILE, "exit 0\n"),
            event="PostToolUse",
            repeats=2,
        ),
    ),
    "skills_index.py": (
        NonBlockCase(
            rule="rebuild-failed",
            arrange=_index_rebuild(
                _SKILLS_BUILDER, _SKILL_FILE, "echo boom >&2\nexit 1\n"
            ),
            event="PostToolUse",
            repeats=2,
            warning="[skills-index] rebuild failed: boom",
        ),
        NonBlockCase(
            rule="clean-rebuild",
            arrange=_index_rebuild(_SKILLS_BUILDER, _SKILL_FILE, "exit 0\n"),
            event="PostToolUse",
            repeats=2,
        ),
    ),
    "scan_worktree_for_banned_scripts.py": (
        NonBlockCase(
            rule="scan-truncated",
            arrange=_untracked_directory_over_the_scan_cap,
            event="PostToolUse",
            warning=(
                "[NOTE] scan of plugins/dev-team/hooks/crowded/ stopped after 5000 "
                "entries; result may be incomplete."
            ),
        ),
    ),
    "version_check.py": (
        # One run: the day's cache then skips the check. The test clears that
        # cache to prove a second session on the same day is not told again.
        NonBlockCase(
            rule="update-available",
            arrange=_plugin_install_behind_upstream,
            user=True,
            event="PostToolUse",
            warning=(
                "\U0001f4e6 dev-team@bfinster: 1 update(s) available. "
                "Run /upgrade to update."
            ),
        ),
    ),
    "eval_compliance_check.py": (
        NonBlockCase(
            rule="agent-without-scope-boundaries",
            arrange=agent_without_scope_boundaries,
            event="PostToolUse",
            warning=(
                "WARN: widget-review: Missing scope boundaries (what does this "
                "agent NOT check?)."
            ),
        ),
        NonBlockCase(
            rule="eval-required",
            arrange=_compliant_agent_with_eval_fixtures,
            event="PostToolUse",
            warning=(
                "EVAL REQUIRED: this agent has eval fixtures \u2014 run /agent-eval "
                "--agent widget-review and record the result before adopting this "
                "change."
            ),
        ),
        NonBlockCase(
            rule="skill-without-numbered-steps",
            arrange=_skill_without_numbered_steps,
            event="PostToolUse",
            warning="FAIL: SKILL: Missing numbered steps.",
        ),
        NonBlockCase(
            rule="compliant-agent", arrange=_compliant_agent, event="PostToolUse"
        ),
        NonBlockCase(
            rule="config-file", arrange=_config_file_edit, event="PostToolUse"
        ),
        NonBlockCase(rule="other-file", arrange=_other_file_edit, event="PostToolUse"),
    ),
    "js_fp_review.py": (
        NonBlockCase(
            rule="array-mutation",
            arrange=_js_file_with_an_array_mutation,
            event="PostToolUse",
            warning=(
                "FP: Array mutation detected \u2014 consider immutable alternatives "
                "(spread, slice, toSorted, toReversed):\n"
                "2:  list.push(item);"
            ),
        ),
    ),
    "token_efficiency_review.py": (
        NonBlockCase(
            rule="claude-md-size",
            arrange=_claude_md_over_the_limit,
            event="PostToolUse",
            warning=(
                "Token: CLAUDE.md is 6000 chars (limit: 5000). Move detailed "
                "examples to docs/ or skills."
            ),
        ),
        NonBlockCase(
            rule="file-length",
            arrange=_long_source_file,
            event="PostToolUse",
            warning=(
                "Token: File is 600 lines (limit: 500). Large files require more "
                "context tokens \u2014 consider splitting."
            ),
        ),
    ),
    "refactor_test_revert_guard.py": (
        # One run: the revert consumes the drift, so a second identical call has
        # nothing to restore. The test file re-edits between runs to prove
        # repeats.
        NonBlockCase(
            rule="baseline-test-edited",
            arrange=_test_file_edited_during_refactor,
            user=True,
            event="PostToolUse",
            warning=(
                "ADVISORY: restored test file 'src/thing.test.js' to its TEST-phase "
                "baseline (tests are frozen during REFACTOR; return to the TEST "
                "phase, make the change there, re-verify green, then re-enter "
                "REFACTOR)."
            ),
        ),
    ),
    "tdd_guard.py": (
        NonBlockCase(
            rule="implementation-without-test",
            arrange=_implementation_edit_without_a_test,
            event="PostToolUse",
        ),
    ),
    # Protocol JSON through `emit_json`, not `advise`.
    "mutation_gate.py": (
        NonBlockCase(
            rule="jq-missing",
            arrange=_test_run_without_jq_on_path,
            event="PostToolUse",
            warning=(
                "MUTATION GATE ADVISORY: jq is required but not installed. Run "
                "/setup to install it, or: brew install jq (macOS) / apt install "
                "jq (Linux) / winget install jqlang.jq (Windows)."
            ),
        ),
        NonBlockCase(
            rule="no-adapter",
            arrange=_red_to_green_in_a_language_without_an_adapter,
            event="PostToolUse",
            warning=(
                "MUTATION GATE ADVISORY: no mutation testing adapter for this "
                "language. Run /setup to install one (supports JS/TS via "
                "Stryker, Java via pitest, C# via Stryker.NET)."
            ),
        ),
    ),
}

# Hooks that never write on a run that does not block.
_SILENT_HOOKS = {
    "agent_dispatch_ledger.py": _agent_dispatch,
    "bash_regulator.py": _plain_command,
    "bash_retry_guard.py": _plain_command,
    "checkpoint_dispatch_instrument.py": _agent_dispatch,
    "code_intelligence_turn_mark.py": _plain_command,
    "mutation_gate.py": _plain_command_with_jq_installed,
    "phase_marker.py": _plain_command,
    "post_format.py": _source_write,
    "post_lint.py": _source_write,
    "subagent_skill_context.py": _agent_dispatch,
    "telemetry.py": _plain_command,
    "verify_guard_edit_marker.py": _source_write,
}

# One run per hook that writes nothing. `destructive_guard`'s allowed state is
# the CAUTION case above, so it has no entry here.
_QUIET_RUNS = {
    **{
        hook: arrange
        for hook, arrange in ALLOW_STATES.items()
        if hook != "destructive_guard.py"
    },
    **_SILENT_HOOKS,
}

# Every registered `PreToolUse` and `PostToolUse` hook has at least one case.
NON_BLOCK_CASES: dict[str, tuple[NonBlockCase, ...]] = {
    hook: (
        *_WARNING_CASES.get(hook, ()),
        *_POST_TOOL_USE_WARNING_CASES.get(hook, ()),
        *(
            (NonBlockCase(rule="quiet", arrange=_QUIET_RUNS[hook]),)
            if hook in _QUIET_RUNS
            else ()
        ),
    )
    for hook in sorted(
        _WARNING_CASES.keys() | _POST_TOOL_USE_WARNING_CASES.keys() | _QUIET_RUNS.keys()
    )
}
