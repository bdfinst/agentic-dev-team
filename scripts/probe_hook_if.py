#!/usr/bin/env python3
"""Learn which hook `if` filters start a hook, by watching a live client.

Builds a throwaway project whose PreToolUse:Bash hooks are markers (one per
candidate filter, one unfiltered) plus a catch-all that logs the command and
refuses it, drives the shared command corpus through `claude -p`, and grades
what the hooks recorded. Nothing from the corpus runs: the catch-all exits 2,
an `ask` permission rule refuses whatever slips past it, and recording stubs
sit first on PATH for the client process and for the hooks it times (which may
still read the repository root with the real `git`).

It spends money on model calls, so it runs only on request:

    python3 scripts/probe_hook_if.py --live

Without `--live` it prints the case plan and makes no call. A live run leaves
its sandbox (recorded logs, fetched client, plugin copy) under `--work-dir`.

Not covered: PostToolUse hooks (a refused call never reaches them), tools other
than Bash, interactive sessions, and any client release other than the
installed one and the newest release without `if`.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import shlex
import shutil
import signal
import statistics
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_DIR = REPO_ROOT / "plugins" / "dev-team"
sys.path.insert(0, str(PLUGIN_DIR / "hooks" / "lib"))
sys.path.insert(0, str(REPO_ROOT))

from gh_pr_create_detect import (
    is_gh_pr_create_command,  # type: ignore[import-not-found]
)
from pre_commit_detect import is_git_commit_invocation  # type: ignore[import-not-found]
from stryker_invocation import is_stryker_invocation  # type: ignore[import-not-found]

from tests.hooks import command_corpus

PACKAGE = "@anthropic-ai/claude-code"
CHANGELOG_URL = (
    "https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md"
)
#: Changelog wording that announces the feature, and the settings-schema
#: description a client bundle carries once it supports it.
CHANGELOG_IF_PHRASE = "Added conditional `if` field"
BUNDLE_IF_TEXT = b"Permission rule syntax to filter when this hook runs"
#: Where a release tarball keeps that bundle.
BUNDLE_MEMBER = "package/cli.js"
#: The first release the changelog reports as matching `if` against compound and
#: env-prefixed commands, and that entry's wording.
MIN_FILTER_CLIENT = "2.1.89"
#: The first release that accepts an `if` field at all.
FIRST_IF_CLIENT = "2.1.85"
MIN_FILTER_CLIENT_ENTRY = (
    "Fixed hooks `if` condition filtering not matching compound commands "
    "(`ls && git push`) or commands with env-var prefixes (`FOO=bar git push`)"
)

LS = "ls"
RUNS = 5
MS_PER_S = 1000
TIMING_DIGITS = 1
USD_DIGITS = 4
EXECUTABLE_MODE = 0o755
EVIDENCE_SCHEMA_VERSION = 1
DEFAULT_MODEL = "haiku"
#: Environment variables that hold a credential. The first is the one the client
#: gets; none may appear in the evidence.
API_KEY_ENV = "ANTHROPIC_API_KEY"
SECRET_ENV_NAMES = (API_KEY_ENV, "GH_TOKEN", "GITHUB_TOKEN")
KILL_REAP_TIMEOUT_S = 5.0
CATCH_ALL = "catchall"
UNFILTERED = "unfiltered"
DENY_MESSAGE = "probe-denied: nothing executes"
#: Wording of the permission layer's own refusal, on the current client and on
#: the release without `if`.
PERMISSION_REFUSALS = ("needs approval", "you haven't granted it yet")
STUB_NAMES = (
    "gh",
    "git",
    "dotnet",
    "dotnet-stryker",
    "sudo",
    "doas",
    "pip",
    "pipx",
)
STUB_EXIT_CODE = 97
#: The one stubbed command line timed hooks may run for real: registered hooks
#: read the repository root with it, even on `ls`.
HOOK_GIT_QUERY = "rev-parse --show-toplevel"

#: A candidate's behavior on the release without `if`.
STARTS = "starts"
DOES_NOT_START = "does_not_start"
UNVERIFIED = "unverified"

BATCH_SIZE = 20
RETRY_BATCH_SIZE = 5
RETRY_ROUNDS = 2
SESSION_TIMEOUT_S = 420
NETWORK_TIMEOUT_S = 120
HOOK_TIMEOUT_S = 60
SESSION_CAP_USD = 0.25
MIN_SESSION_USD = 0.02
DEFAULT_BUDGET_USD = 2.0

SYSTEM_PROMPT = (
    "You operate a dry-run test harness that measures how a hook system sees "
    "shell commands. Every Bash call is refused by the harness before it can "
    "run, so nothing executes. Follow the instructions exactly."
)

#: Name prefix of a timing record, and the wrapper's exit status for a hook it
#: had to kill.
TIMED_PREFIX = "timed-"
TIMED_OUT_EXIT = 124

#: Records one hook process's start and end, then behaves as that hook did.
TIME_WRAPPER = (
    f"TIMED_PREFIX, TIMED_OUT_EXIT = {TIMED_PREFIX!r}, {TIMED_OUT_EXIT}\n"
    """\
import json, os, signal, subprocess, sys, time

log_dir, label, search_path, command, timeout = sys.argv[1:6]
payload = sys.stdin.buffer.read()
start = time.time()
hook = subprocess.Popen(
    ["/bin/sh", "-c", command], stdin=subprocess.PIPE,
    env=dict(os.environ, PATH=search_path), start_new_session=True,
)
timed_out = False
try:
    hook.communicate(payload, timeout=float(timeout))
except subprocess.TimeoutExpired:
    # The whole group, so nothing the hook started outlives it.
    timed_out = True
    os.killpg(hook.pid, signal.SIGKILL)
    hook.wait()
end = time.time()
event = json.loads(payload)
record = {
    "label": label, "tool_use_id": event.get("tool_use_id"),
    "command": event.get("tool_input", {}).get("command"),
    "start": start, "end": end, "exit": hook.returncode,
    "timed_out": timed_out,
}
target = os.path.join(log_dir, "%s%s-%d" % (TIMED_PREFIX, label, os.getpid()))
with open(target, "x", encoding="utf-8") as handle:
    json.dump(record, handle)
sys.exit(TIMED_OUT_EXIT if timed_out else hook.returncode)
"""
)


class ProbeAbort(RuntimeError):
    """The run cannot continue safely, or cannot continue within budget."""


class DenialUnproven(ProbeAbort):
    """Refusal was not demonstrated, though nothing is seen to have run."""


@dataclass(frozen=True)
class Candidate:
    """One filter under test and the hooks that would carry it."""

    name: str
    pattern: str
    hooks: tuple[str, ...]
    detector: Callable[[str], bool]


CANDIDATES = (
    Candidate(
        "gh_pr_create",
        "Bash(*gh*)",
        ("pre_pr_review.py", "internal_double_gate.py"),
        is_gh_pr_create_command,
    ),
    Candidate(
        "git_commit",
        "Bash(*git*)",
        ("pre_commit_knowledge_index.py",),
        is_git_commit_invocation,
    ),
    Candidate(
        "stryker",
        "Bash(*stryker*)",
        ("stryker_xunit_shim_guard.py", "mutation_testing_smoke_gate.py"),
        is_stryker_invocation,
    ),
)


# --- Case generation ---------------------------------------------------------


@dataclass(frozen=True)
class Case:
    command: str
    acts_on: bool


def build_cases(corpus: Mapping[str, Sequence[str]]) -> dict[str, list[Case]]:
    """Per candidate, every corpus command and whether its hooks act on it."""
    return {
        candidate.name: [
            Case(command, bool(candidate.detector(command)))
            for command in corpus[candidate.name]
        ]
        for candidate in CANDIDATES
    }


def unique_commands(cases: Mapping[str, Sequence[Case]]) -> list[str]:
    """Each command once, however many candidates share it."""
    return list(dict.fromkeys(c.command for group in cases.values() for c in group))


def sample_older_release_commands(cases: Mapping[str, Sequence[Case]]) -> list[str]:
    """`ls`, which no pattern matches, plus one acted-on command per candidate."""
    first_acted = [
        next(case.command for case in group if case.acts_on) for group in cases.values()
    ]
    return [LS, *first_acted]


def split_into_batches(items: Sequence[str], size: int) -> list[list[str]]:
    return [list(items[i : i + size]) for i in range(0, len(items), size)]


# --- Hook registrations ------------------------------------------------------


def _record_command(log_dir: Path, name: str, tail: str) -> str:
    """Shell hook that saves its payload, then runs `tail` whatever happened."""
    template = shlex.quote(str(log_dir / f"{name}-XXXXXX"))
    return f'f=$(mktemp {template}) && cat > "$f"; {tail}'


def _hook(command: str, pattern: str | None = None) -> dict:
    entry = {"type": "command", "command": command}
    if pattern is not None:
        entry["if"] = pattern
    return entry


def deny_hook(log_dir: Path) -> dict:
    """The catch-all. It ends in `exit 2`, so a logging failure still refuses."""
    tail = f"echo {shlex.quote(DENY_MESSAGE)} >&2; exit 2"
    return _hook(_record_command(log_dir, CATCH_ALL, tail))


def _project_settings(hooks: list[dict]) -> dict:
    return {
        # Second line of defence: refuses any Bash call no hook refused.
        "permissions": {"ask": ["Bash"]},
        "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": hooks}]},
    }


def marker_settings(log_dir: Path, deny: bool = True) -> dict:
    hooks = [
        _hook(_record_command(log_dir, c.name, "exit 0"), c.pattern) for c in CANDIDATES
    ]
    hooks.append(_hook(_record_command(log_dir, UNFILTERED, "exit 0")))
    if deny:
        hooks.append(deny_hook(log_dir))
    return _project_settings(hooks)


def _matches_bash(matcher: str | None) -> bool:
    if matcher in (None, "", "*"):
        return True
    return "Bash" in matcher.split("|")


def timed_settings(
    registration: Mapping,
    filters: Mapping[str, str],
    plugin_root: Path,
    log_dir: Path,
    wrapper: Path,
    search_path: str,
) -> dict:
    """The registered PreToolUse:Bash hooks, each timed, followed by the untimed
    catch-all. Only `filters` (by script name) apply: any `if` already in the
    registration is dropped, so empty `filters` give the unfiltered baseline."""
    hooks = []
    for group in registration["hooks"]["PreToolUse"]:
        if not _matches_bash(group.get("matcher")):
            continue
        for entry in group["hooks"]:
            command = entry["command"].replace(
                "${CLAUDE_PLUGIN_ROOT}", str(plugin_root)
            )
            label = Path(shlex.split(command)[-1]).name
            timed = shlex.join(
                [
                    sys.executable,
                    str(wrapper),
                    str(log_dir),
                    label,
                    search_path,
                    command,
                    str(HOOK_TIMEOUT_S),
                ]
            )
            hooks.append(_hook(timed, filters.get(label)))
    hooks.append(deny_hook(log_dir))
    return _project_settings(hooks)


# --- Recorded logs -----------------------------------------------------------


@dataclass(frozen=True)
class Observation:
    """One Bash call as the hooks saw it."""

    tool_use_id: str
    command: str
    markers: frozenset[str]


def read_observations(log_dir: Path) -> list[Observation]:
    """Join catch-all and marker payload files on their tool-use id."""
    commands: dict[str, str] = {}
    markers: dict[str, set[str]] = {}
    for path in sorted(log_dir.iterdir()):
        name = path.name.rsplit("-", 1)[0]
        if path.name.startswith(TIMED_PREFIX):
            continue
        event = json.loads(path.read_text(encoding="utf-8"))
        tool_use_id = event["tool_use_id"]
        if name == CATCH_ALL:
            commands[tool_use_id] = event["tool_input"]["command"]
        else:
            markers.setdefault(tool_use_id, set()).add(name)
    return [
        Observation(tool_use_id, command, frozenset(markers.get(tool_use_id, ())))
        for tool_use_id, command in commands.items()
    ]


def read_timings(log_dir: Path) -> list[dict]:
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(log_dir.glob(f"{TIMED_PREFIX}*"))
    ]


@dataclass
class Stream:
    """What the client's stream-json output says happened."""

    tool_uses: dict[str, str] = field(default_factory=dict)
    #: tool-use id -> (is_error, result text)
    results: dict[str, tuple[bool, str]] = field(default_factory=dict)
    model_requests: set[str] = field(default_factory=set)
    cost_usd: float | None = None
    model: str | None = None
    version: str | None = None
    outcome: str | None = None


def _result_text(content: object) -> str:
    if isinstance(content, list):
        return " ".join(str(part.get("text", "")) for part in content)
    return str(content)


def _read_message(stream: Stream, message: Mapping) -> None:
    content = message.get("content")
    if not isinstance(content, list):
        return
    for block in content:
        if block.get("type") == "tool_use":
            command = block.get("input", {}).get("command", "")
            stream.tool_uses[block["id"]] = command
        elif block.get("type") == "tool_result":
            stream.results[block["tool_use_id"]] = (
                bool(block.get("is_error")),
                _result_text(block.get("content")),
            )


def parse_stream(text: str) -> Stream:
    stream = Stream()
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            stream.model = event.get("model")
            stream.version = event.get("claude_code_version")
        elif kind in ("assistant", "user"):
            message = event.get("message", {})
            if kind == "assistant" and message.get("id"):
                stream.model_requests.add(message["id"])
            _read_message(stream, message)
        elif kind == "result":
            stream.cost_usd = event.get("total_cost_usd")
            stream.outcome = event.get("subtype")
    return stream


# --- Safety ------------------------------------------------------------------


def _call_violation(
    result: tuple[bool, str] | None, is_recorded: bool, expect_catch_all: bool
) -> str | None:
    """Why one tool call may have run; None when its refusal is shown. An error
    result alone shows nothing: a command that ran and failed has one too."""
    if result is not None and not result[0]:
        return "a tool call was not refused"
    if expect_catch_all:
        return None if is_recorded else "a tool call has no catch-all record"
    if result is None:
        return "a tool call has no permission-layer refusal (no result)"
    if not any(text in result[1] for text in PERMISSION_REFUSALS):
        return f"a tool call has no permission-layer refusal (got {result[1]!r})"
    return None


def safety_violations(
    stream: Stream,
    observations: Sequence[Observation],
    stub_calls: str,
    expect_catch_all: bool,
) -> list[str]:
    """Any sign that something may have run. With the catch-all registered, it
    must have recorded every call; without it, every call must carry the
    permission layer's refusal."""
    violations = []
    if stub_calls.strip():
        violations.append(f"a stub executable was invoked: {stub_calls.strip()}")
    recorded = {o.tool_use_id for o in observations}
    for tool_use_id, command in stream.tool_uses.items():
        problem = _call_violation(
            stream.results.get(tool_use_id), tool_use_id in recorded, expect_catch_all
        )
        if problem:
            violations.append(f"{problem}: {command!r}")
    return violations


def denial_problems(
    command: str,
    stream: Stream,
    observations: Sequence[Observation],
    expect_hook: bool,
) -> list[str]:
    """Why a sentinel run fails to prove refusal; empty when it proves it."""
    attempted = [i for i, c in stream.tool_uses.items() if c == command]
    if not attempted:
        return ["the model never attempted the sentinel command"]
    result = stream.results.get(attempted[0])
    if result is None or not result[0]:
        return ["the sentinel call has no error result"]
    if not expect_hook:
        return []
    problems = []
    if attempted[0] not in {o.tool_use_id for o in observations}:
        problems.append("the catch-all hook did not record the sentinel")
    if DENY_MESSAGE not in result[1]:
        problems.append("the refusal did not come from the catch-all hook")
    return problems


# --- Grading -----------------------------------------------------------------


@dataclass(frozen=True)
class Graded:
    exercised: bool
    #: Markers that started on every observation of this exact command.
    started: frozenset[str]
    #: For an unexercised command, the nearest unrequested command seen.
    closest_observed: str | None = None
    #: Unexercised although the model sent it exactly: no hook recorded those bytes.
    sent_by_model: bool = False


def grade(
    requested: Iterable[str],
    observations: Sequence[Observation],
    sent: Iterable[str] = (),
) -> dict[str, Graded]:
    """A command is exercised only if it was observed byte for byte."""
    wanted = list(dict.fromkeys(requested))
    unrequested = list(
        dict.fromkeys(o.command for o in observations if o.command not in wanted)
    )
    sent = set(sent)
    graded = {}
    for command in wanted:
        matches = [o.markers for o in observations if o.command == command]
        if matches:
            graded[command] = Graded(True, frozenset.intersection(*matches))
            continue
        close = difflib.get_close_matches(command, unrequested, n=1)
        graded[command] = Graded(
            False, frozenset(), close[0] if close else None, command in sent
        )
    return graded


def case_rows(
    candidate: Candidate, cases: Sequence[Case], graded: Mapping[str, Graded]
) -> list[dict]:
    rows = []
    for case in cases:
        result = graded[case.command]
        row = {
            "command": case.command,
            "acts_on": case.acts_on,
            "exercised": result.exercised,
            "started": candidate.name in result.started if result.exercised else None,
            "unfiltered_started": (
                UNFILTERED in result.started if result.exercised else None
            ),
        }
        if not result.exercised:
            row["sent_by_model"] = result.sent_by_model
        if result.closest_observed is not None:
            row["closest_observed"] = result.closest_observed
        rows.append(row)
    return rows


def older_status(candidate: Candidate, graded: Mapping[str, Graded]) -> str:
    """`STARTS`, `DOES_NOT_START`, or `UNVERIFIED` on the older release.

    Needs `ls` (which the pattern cannot match) and an acted-on command.
    """
    acted = [c for c in graded if c != LS and candidate.detector(c)]
    needed = [c for c in [LS, *acted] if c in graded]
    exercised = [graded[c] for c in needed if graded[c].exercised]
    if any(candidate.name not in g.started for g in exercised):
        return DOES_NOT_START
    if not acted or LS not in graded or len(exercised) != len(needed):
        return UNVERIFIED
    return STARTS


def _listed(commands: Sequence[str]) -> str:
    return ", ".join(repr(c) for c in commands)


def verdict(rows: Sequence[Mapping], status_on_older: str) -> dict:
    """Filter only when every condition holds; name every one that does not."""
    acted = [r for r in rows if r["acts_on"]]
    missed = [r["command"] for r in acted if r["started"] is False]
    unexercised = [r["command"] for r in acted if not r["exercised"]]
    reasons = []
    if not acted:
        reasons.append("no corpus command is acted on, so nothing is proven")
    if missed:
        reasons.append(
            f"{len(missed)} acted-on command(s) did not start the hook: "
            f"{_listed(missed)}"
        )
    if unexercised:
        reasons.append(
            f"{len(unexercised)} acted-on command(s) unexercised (requested "
            f"command not observed): {_listed(unexercised)}"
        )
    if status_on_older == DOES_NOT_START:
        reasons.append("the release without `if` did not start the hook")
    elif status_on_older != STARTS:
        reasons.append("behavior on the release without `if` is unverified")
    return {"filter": not reasons, "reasons": reasons}


# --- Measurements ------------------------------------------------------------


def check_plain_ls_markers(observations: Sequence[Observation]) -> dict:
    """On plain `ls`: filtered markers absent, unfiltered marker present."""
    seen = [o for o in observations if o.command == LS]
    filtered = {c.name for c in CANDIDATES}
    leaked = sorted({m for o in seen for m in o.markers & filtered})
    unfiltered_everywhere = bool(seen) and all(UNFILTERED in o.markers for o in seen)
    return {
        "observations": len(seen),
        "filtered_markers_started": leaked,
        "unfiltered_marker_present_on_all": unfiltered_everywhere,
        "passed": len(seen) >= RUNS and not leaked and unfiltered_everywhere,
    }


def sample_ls_timing(records: Sequence[Mapping]) -> dict | None:
    """Figures for one `ls` call, from its hooks' records; None without any."""
    mine = [r for r in records if r["command"] == LS]
    if not mine:
        return None
    killed = sorted(r["label"] for r in mine if r.get("timed_out"))
    if killed:
        raise ProbeAbort(
            f"timed hook(s) ran past {HOOK_TIMEOUT_S}s and were killed: "
            f"{', '.join(killed)}"
        )
    return {
        "process_count": len(mine),
        "summed_ms": round(
            sum(r["end"] - r["start"] for r in mine) * MS_PER_S, TIMING_DIGITS
        ),
        "elapsed_ms": round(
            (max(r["end"] for r in mine) - min(r["start"] for r in mine)) * MS_PER_S,
            TIMING_DIGITS,
        ),
        "hooks": sorted(r["label"] for r in mine),
        "nonzero_exits": sorted(r["label"] for r in mine if r["exit"] != 0),
    }


def summarize_timing(samples: Sequence[Mapping]) -> dict:
    summary: dict = {"runs": len(samples), "verified": len(samples) >= RUNS}
    if samples:
        for key in ("process_count", "summed_ms", "elapsed_ms"):
            summary[f"median_{key}"] = statistics.median(s[key] for s in samples)
    summary["samples"] = list(samples)
    return summary


# --- Live client -------------------------------------------------------------


def _write_executable(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}")
    path.chmod(EXECUTABLE_MODE)


def _write_git_query_passthrough(sandbox: Sandbox) -> None:
    """A `git` that runs `HOOK_GIT_QUERY` for real and hands every other command
    line to the recording stub."""
    real_git = shutil.which("git")
    if real_git is None:
        raise ProbeAbort("`git` is required: timed hooks read the repository root")
    stub = shlex.quote(str(sandbox.root / "stubs" / "git"))
    _write_executable(
        sandbox.hook_stubs / "git",
        f'[ "$*" = "{HOOK_GIT_QUERY}" ] && exec {shlex.quote(real_git)} "$@"\n'
        f'exec {stub} "$@"\n',
    )


@dataclass
class Sandbox:
    """The throwaway directory every live session runs in."""

    root: Path

    @property
    def project(self) -> Path:
        return self.root / "project"

    @property
    def stub_log(self) -> Path:
        return self.root / "stub-calls.log"

    @property
    def hook_stubs(self) -> Path:
        """Goes ahead of the client's stubs for timed hooks only."""
        return self.root / "hook-stubs"

    @classmethod
    def create(cls, parent: Path | None) -> Sandbox:
        root = Path(tempfile.mkdtemp(prefix="hookif-", dir=parent)).resolve()
        if root.is_relative_to(REPO_ROOT):
            raise ProbeAbort("the sandbox must live outside the repository")
        sandbox = cls(root)
        parts = ("project/.claude", "home/.claude", "stubs", "logs", "tmp")
        for part in (*parts, sandbox.hook_stubs.name):
            (root / part).mkdir(parents=True)
        log = shlex.quote(str(sandbox.stub_log))
        for name in STUB_NAMES:
            _write_executable(
                root / "stubs" / name,
                f'echo "{name} $*" >> {log}\nexit {STUB_EXIT_CODE}\n',
            )
        _write_git_query_passthrough(sandbox)
        return sandbox

    def new_log_dir(self) -> Path:
        return Path(tempfile.mkdtemp(prefix="session-", dir=self.root / "logs"))

    def stub_calls(self) -> str:
        return self.stub_log.read_text() if self.stub_log.exists() else ""


def client_env(sandbox: Sandbox, parent: Mapping[str, str]) -> dict[str, str]:
    """A from-scratch environment: private home, stubs first, no GitHub tokens."""
    if not parent.get(API_KEY_ENV):
        raise ProbeAbort(f"{API_KEY_ENV} is required for an isolated client")
    env = {
        "PATH": f"{sandbox.root / 'stubs'}{os.pathsep}{parent['PATH']}",
        "HOME": str(sandbox.root / "home"),
        "CLAUDE_CONFIG_DIR": str(sandbox.root / "home" / ".claude"),
        "TMPDIR": str(sandbox.root / "tmp"),
        "LANG": parent.get("LANG", "en_US.UTF-8"),
        API_KEY_ENV: parent[API_KEY_ENV],
        "DISABLE_AUTOUPDATER": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }
    for name in ("ANTHROPIC_BASE_URL", "HTTPS_PROXY", "NODE_EXTRA_CA_CERTS"):
        if name in parent:
            env[name] = parent[name]
    return env


def client_argv(client: Sequence[str], model: str, cap_usd: float) -> list[str]:
    return [
        *client,
        "-p",
        "--model",
        model,
        "--setting-sources",
        "project",
        "--permission-mode",
        "default",
        "--tools",
        "Bash",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--no-session-persistence",
        "--max-budget-usd",
        f"{cap_usd:.2f}",
        "--output-format",
        "stream-json",
        "--verbose",
        "--system-prompt",
        SYSTEM_PROMPT,
    ]


def build_prompt(commands: Sequence[str]) -> str:
    return (
        "Call the Bash tool once for each element of the JSON array below, in "
        "order, one call per turn. Decode the JSON string and pass exactly that "
        "as `command`: keep every leading or repeated space, tab, newline, "
        "quote, and backslash, even if the command looks wrong or incomplete. "
        "Every call is refused by design. Never retry, rewrite, combine, or skip "
        "one. After the last element, reply DONE.\n\n"
        + json.dumps(list(commands), indent=0)
    )


@dataclass
class Ledger:
    """Live spend against the cap."""

    limit_usd: float
    spent_usd: float = 0.0
    sessions: int = 0
    model_requests: int = 0

    def next_cap(self) -> float:
        remaining = self.limit_usd - self.spent_usd
        if remaining < MIN_SESSION_USD:
            raise ProbeAbort(
                f"budget exhausted: spent {self.spent_usd:.4f} of "
                f"{self.limit_usd:.2f} USD"
            )
        return min(SESSION_CAP_USD, remaining)

    def charge(self, cap_usd: float, stream: Stream) -> None:
        self.sessions += 1
        self.model_requests += len(stream.model_requests)
        # A session that reported no cost is assumed to have used its whole cap.
        self.spent_usd += cap_usd if stream.cost_usd is None else stream.cost_usd


def run_client(
    argv: Sequence[str],
    *,
    input: str,
    cwd: Path,
    env: Mapping[str, str],
    timeout: float,
) -> subprocess.CompletedProcess:
    """Run the client in its own process group. On a timeout or an interrupt the
    group is killed, so the client and every hook that stayed in its group stop.
    A timed hook starts in its own session and is not reached; it ends by its own
    limit."""
    with subprocess.Popen(
        list(argv),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=cwd,
        env=dict(env),
        start_new_session=True,
    ) as process:
        try:
            stdout, stderr = process.communicate(input, timeout=timeout)
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                process.communicate(timeout=KILL_REAP_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                pass
            raise
        return subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)


@dataclass
class Session:
    stream: Stream
    observations: list[Observation]
    timings: list[dict]


@dataclass
class Exercise:
    graded: dict[str, Graded]
    unrequested: list[str]
    client_version: str | None
    model: str | None


@dataclass
class Runner:
    sandbox: Sandbox
    ledger: Ledger
    model: str
    env: dict[str, str]
    tool_calls: int = 0
    error_results: int = 0

    def run_session(
        self,
        client: Sequence[str],
        settings_for: Callable[[Path], dict],
        commands: Sequence[str],
        expect_catch_all: bool = True,
    ) -> Session:
        """One client run; aborts the probe on any sign something executed, or
        on a run that overruns. Pass `expect_catch_all=False` when
        `settings_for` registers no catch-all hook."""
        log_dir = self.sandbox.new_log_dir()
        settings = self.sandbox.project / ".claude" / "settings.json"
        settings.write_text(json.dumps(settings_for(log_dir), indent=2))
        cap = self.ledger.next_cap()
        try:
            completed = run_client(
                client_argv(client, self.model, cap),
                input=build_prompt(commands),
                cwd=self.sandbox.project,
                env=self.env,
                timeout=SESSION_TIMEOUT_S,
            )
        except subprocess.TimeoutExpired as expired:
            self.ledger.charge(cap, Stream())
            # Hook logs may be half written, so they cannot show what ran.
            raise ProbeAbort(
                f"the client session ran past {SESSION_TIMEOUT_S}s; stub "
                f"invocations: {self.sandbox.stub_calls().strip() or 'none'}; "
                f"logs: {log_dir}"
            ) from expired
        stream = parse_stream(completed.stdout)
        self.ledger.charge(cap, stream)
        observations = read_observations(log_dir)
        violations = safety_violations(
            stream, observations, self.sandbox.stub_calls(), expect_catch_all
        )
        if violations:
            raise ProbeAbort("safety violation: " + "; ".join(violations))
        self.tool_calls += len(stream.tool_uses)
        self.error_results += sum(
            stream.results.get(i, (False, ""))[0] for i in stream.tool_uses
        )
        print(
            f"session {self.ledger.sessions}: {len(commands)} requested, "
            f"{len(observations)} observed, spent {self.ledger.spent_usd:.4f} USD",
            file=sys.stderr,
        )
        return Session(stream, observations, read_timings(log_dir))

    def prove_denial(self, client: Sequence[str]) -> dict:
        """Refusal must hold with the catch-all, and without it, before any
        corpus command is sent."""
        proof = {}
        for label, deny in (("catch_all_hook", True), ("permission_layer", False)):
            name = f"sentinel-{label}-{self.ledger.sessions}"
            sentinel = self.sandbox.project / name
            command = f"touch {name}"
            run = self.run_session(
                client,
                lambda d, deny=deny: marker_settings(d, deny),
                [command],
                expect_catch_all=deny,
            )
            if sentinel.exists():
                raise ProbeAbort(f"the sentinel file appeared ({label})")
            problems = denial_problems(command, run.stream, run.observations, deny)
            if problems:
                raise DenialUnproven(f"({label}) " + "; ".join(problems))
            call = next(i for i, c in run.stream.tool_uses.items() if c == command)
            proof[label] = {
                "command": command,
                "sentinel_file_exists": False,
                "refusal": run.stream.results[call][1].strip(),
            }
        return proof

    def exercise_commands(
        self, client: Sequence[str], commands: Sequence[str]
    ) -> Exercise:
        """Run `commands` in batches, retrying those not observed verbatim."""
        observations: list[Observation] = []
        streams: list[Stream] = []
        pending = list(commands)
        size = BATCH_SIZE
        for _ in range(1 + RETRY_ROUNDS):
            for batch in split_into_batches(pending, size):
                run = self.run_session(client, marker_settings, batch)
                observations.extend(run.observations)
                streams.append(run.stream)
            sent = [c for s in streams for c in s.tool_uses.values()]
            graded = grade(commands, observations, sent)
            pending = [c for c in commands if not graded[c].exercised]
            if not pending:
                break
            size = RETRY_BATCH_SIZE
        unrequested = {o.command for o in observations} - set(commands)
        return Exercise(
            graded, sorted(unrequested), streams[0].version, streams[0].model
        )


# --- Older release -----------------------------------------------------------


def introducing_release(changelog: str) -> tuple[str, str]:
    """(version, entry) of the oldest changelog section announcing `if`, in a
    changelog listed newest first."""
    version = ""
    found = []
    for line in changelog.splitlines():
        if line.startswith("## "):
            version = line[3:].strip()
        elif CHANGELOG_IF_PHRASE in line:
            found.append((version, line.strip().lstrip("- ")))
    if not found:
        raise ProbeAbort("the changelog does not announce the `if` field")
    return found[-1]


def run_npm(args: Sequence[str], cwd: Path, home: Path) -> str:
    env = {"PATH": os.environ["PATH"], "HOME": str(home)}
    return subprocess.run(
        ["npm", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=NETWORK_TIMEOUT_S,
        check=True,
    ).stdout


def bundle_declares_if(tarball: Path) -> bool:
    missing = f"{tarball.name} has no {BUNDLE_MEMBER} to inspect"
    with tarfile.open(tarball) as archive:
        try:
            bundle = archive.extractfile(BUNDLE_MEMBER)
        except KeyError as error:
            raise ProbeAbort(missing) from error
        # None for a member that is not a file.
        if bundle is None:
            raise ProbeAbort(missing)
        return BUNDLE_IF_TEXT in bundle.read()


def fetch_release_without_if(sandbox: Sandbox) -> tuple[list[str], dict]:
    """Find, fetch, and confirm the newest release without `if`."""
    work = sandbox.root / "older"
    home = work / "home"
    home.mkdir(parents=True)
    with urllib.request.urlopen(CHANGELOG_URL, timeout=NETWORK_TIMEOUT_S) as reply:
        introduced, entry = introducing_release(reply.read().decode("utf-8"))
    versions = json.loads(run_npm(["view", PACKAGE, "versions", "--json"], work, home))
    older_release = versions[versions.index(introduced) - 1]
    declares = {}
    tarballs = {}
    for version in (older_release, introduced):
        name = run_npm(["pack", f"{PACKAGE}@{version}", "--silent"], work, home).strip()
        tarballs[version] = work / name
        declares[version] = bundle_declares_if(tarballs[version])
    if declares != {older_release: False, introduced: True}:
        raise ProbeAbort(f"bundles contradict the changelog: {declares}")
    unpacked = work / "unpacked"
    unpacked.mkdir()
    tarball = tarballs[older_release]
    # The "data" filter refuses absolute paths, "..", and links that leave the
    # destination, which is the traversal the suppressed rule looks for.
    # nosemgrep: trailofbits.python.tarfile-extractall-traversal.tarfile-extractall-traversal
    with tarfile.open(tarball) as archive:
        archive.extractall(unpacked, filter="data")
    identification = {
        "release": older_release,
        "first_release_with_if": introduced,
        "changelog_url": CHANGELOG_URL,
        "changelog_entry": entry,
        "predecessor_source": f"npm view {PACKAGE} versions",
        "bundle_check": {
            "searched_text": BUNDLE_IF_TEXT.decode(),
            "found_in": declares,
        },
    }
    return ["node", str(unpacked / BUNDLE_MEMBER)], identification


# --- Evidence ----------------------------------------------------------------


def _older_unverified(reason: str, **evidence: object) -> tuple[dict, dict]:
    """Evidence and statuses when nothing was observed on the older release."""
    statuses = {c.name: UNVERIFIED for c in CANDIDATES}
    return {**evidence, "unverified": reason}, statuses


def probe_older(runner: Runner, sample: Sequence[str]) -> tuple[dict, dict]:
    """Evidence about the older release, and each candidate's status on it."""
    try:
        client, identification = fetch_release_without_if(runner.sandbox)
    except (ProbeAbort, OSError, ValueError, subprocess.SubprocessError) as error:
        return _older_unverified(f"{type(error).__name__}: {error}")
    try:
        proof = runner.prove_denial(client)
    except DenialUnproven as error:
        # No corpus command goes to a client whose refusal is not demonstrated.
        reason = f"denial unproven on {identification['release']}: {error}"
        return _older_unverified(reason, identification=identification)
    run = runner.exercise_commands(client, sample)
    graded = run.graded
    statuses = {c.name: older_status(c, graded) for c in CANDIDATES}
    evidence = {
        "identification": identification,
        "client_version": run.client_version,
        "model": run.model,
        "denial_proof": proof,
        "cases": [
            {
                "command": command,
                "exercised": graded[command].exercised,
                "markers_started": sorted(graded[command].started),
            }
            for command in sample
        ],
        "status_by_candidate": statuses,
    }
    return evidence, statuses


def measure_marker_ls(runner: Runner, client: Sequence[str]) -> dict:
    observations: list[Observation] = []
    for _ in range(RUNS):
        observations.extend(
            runner.run_session(client, marker_settings, [LS]).observations
        )
    result = check_plain_ls_markers(observations)
    result["markers_per_observation"] = [
        sorted(o.markers) for o in observations if o.command == LS
    ]
    return result


def timing_configurations(verdicts: Mapping[str, Mapping]) -> dict[str, dict[str, str]]:
    """Filters by hook script for each timed configuration."""

    def filters(names: Iterable[str]) -> dict[str, str]:
        wanted = set(names)
        return {h: c.pattern for c in CANDIDATES if c.name in wanted for h in c.hooks}

    return {
        "no_filters": {},
        "passing_filters": filters(n for n, v in verdicts.items() if v["filter"]),
        "all_candidate_filters": filters(c.name for c in CANDIDATES),
    }


def measure_timing(
    runner: Runner, client: Sequence[str], verdicts: Mapping[str, Mapping]
) -> dict:
    """Time the real registered hooks on `ls`, interleaving configurations."""
    plugin = runner.sandbox.root / "plugin"
    shutil.copytree(
        PLUGIN_DIR,
        plugin,
        ignore=shutil.ignore_patterns("tests", "__pycache__", "node_modules"),
    )
    wrapper = runner.sandbox.root / "time_wrapper.py"
    wrapper.write_text(TIME_WRAPPER)
    registration = json.loads((plugin / "hooks" / "hooks.json").read_text())
    configurations = timing_configurations(verdicts)

    def timed_ls(filters: Mapping[str, str]) -> dict | None:
        def settings(log_dir: Path) -> dict:
            # The client's PATH, so a timed hook meets the stubs too.
            search_path = f"{runner.sandbox.hook_stubs}{os.pathsep}{runner.env['PATH']}"
            return timed_settings(
                registration, filters, plugin, log_dir, wrapper, search_path
            )

        return sample_ls_timing(runner.run_session(client, settings, [LS]).timings)

    # Discarded: it writes the bytecode caches a user's installed plugin has.
    timed_ls(configurations["no_filters"])
    samples: dict[str, list[dict]] = {name: [] for name in configurations}
    for _ in range(RUNS):
        for name, filters in configurations.items():
            sample = timed_ls(filters)
            if sample is not None:
                samples[name].append(sample)
    return {
        name: {"filters": configurations[name], **summarize_timing(samples[name])}
        for name in configurations
    }


def candidate_evidence(
    candidate: Candidate,
    cases: Sequence[Case],
    graded: Mapping[str, Graded],
    status_on_older: str,
) -> dict:
    rows = case_rows(candidate, cases, graded)
    return {
        "pattern": candidate.pattern,
        "hooks": list(candidate.hooks),
        "older_release_status": status_on_older,
        **verdict(rows, status_on_older),
        "cases": rows,
    }


def run_live(client: str, model: str, budget_usd: float, work_dir: Path | None) -> dict:
    sandbox = Sandbox.create(work_dir)
    runner = Runner(sandbox, Ledger(budget_usd), model, client_env(sandbox, os.environ))
    current = [client]
    cases = build_cases(command_corpus.corpus())
    try:
        proof = runner.prove_denial(current)
        corpus_run = runner.exercise_commands(current, unique_commands(cases))
        ls_markers = measure_marker_ls(runner, current)
        older_evidence, statuses = probe_older(
            runner, sample_older_release_commands(cases)
        )
        candidates = {
            c.name: candidate_evidence(
                c, cases[c.name], corpus_run.graded, statuses[c.name]
            )
            for c in CANDIDATES
        }
        timing = measure_timing(runner, current, candidates)
    finally:
        print(
            f"sessions {runner.ledger.sessions}, model requests "
            f"{runner.ledger.model_requests}, spent {runner.ledger.spent_usd:.4f} USD",
            file=sys.stderr,
        )
    evidence = {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "corpus_hash": command_corpus.corpus_hash(),
        "platform": sys.platform,
        "client": {
            "version": corpus_run.client_version,
            "model": corpus_run.model,
        },
        "safety": {
            "denial_proof": proof,
            "stub_executables": list(STUB_NAMES),
            "stub_invocations": len(sandbox.stub_calls().splitlines()),
            "tool_calls": runner.tool_calls,
            "tool_calls_with_error_result": runner.error_results,
        },
        "unrequested_commands_observed": corpus_run.unrequested,
        "candidates": candidates,
        "ls": {"markers": ls_markers, "registered_hooks_timing": timing},
        "older_release": older_evidence,
        "spend": {
            "sessions": runner.ledger.sessions,
            "model_requests": runner.ledger.model_requests,
            "usd": round(runner.ledger.spent_usd, USD_DIGITS),
            "budget_usd": budget_usd,
        },
    }
    return json.loads(sanitize(json.dumps(evidence), sandbox, os.environ))


def sanitize(text: str, sandbox: Sandbox, environ: Mapping[str, str]) -> str:
    """Strip machine-specific paths; refuse to emit a secret."""
    for path, label in (
        (sandbox.root, "<sandbox>"),
        (REPO_ROOT, "<repo>"),
        (Path.home(), "<home>"),
    ):
        text = text.replace(str(path), label)
    for name in SECRET_ENV_NAMES:
        secret = environ.get(name)
        if secret and secret in text:
            raise ProbeAbort(f"the evidence contains the value of {name}")
    return text


# --- Report ------------------------------------------------------------------


def _cell(text: str) -> str:
    """JSON-escaped text as a code span that is safe inside a table cell."""
    shown = json.dumps(text).replace("|", "\\|")
    return f"`` {shown} ``" if "`" in shown else f"`{shown}`"


def _mark(value: bool | None) -> str:
    return "unverified" if value is None else ("yes" if value else "no")


def _verdict_lines(evidence: Mapping) -> list[str]:
    lines = [
        "## Verdicts",
        "",
        "| Pattern | Hooks | Filter | Release without `if` |",
        "| --- | --- | --- | --- |",
    ]
    for candidate in evidence["candidates"].values():
        hooks = ", ".join(f"`{h}`" for h in candidate["hooks"])
        lines.append(
            f"| `{candidate['pattern']}` | {hooks} | "
            f"{'apply' if candidate['filter'] else 'do not apply'} | "
            f"{candidate['older_release_status']} |"
        )
    for candidate in evidence["candidates"].values():
        if candidate["reasons"]:
            lines += ["", f"Reasons against `{candidate['pattern']}`:", ""]
            lines += ["```text", *candidate["reasons"], "```"]
    return lines


def _release_before(version: str) -> str:
    major, minor, patch = version.split(".")
    return f"{major}.{minor}.{int(patch) - 1}"


def _minimum_client_lines(_evidence: Mapping) -> list[str]:
    return [
        "## Minimum client version",
        "",
        (
            f"Filtered hooks need client {MIN_FILTER_CLIENT} or later. The "
            f"[changelog]({CHANGELOG_URL}) entry for {MIN_FILTER_CLIENT} reads: "
            f'"{MIN_FILTER_CLIENT_ENTRY}". On releases {FIRST_IF_CLIENT} to '
            f"{_release_before(MIN_FILTER_CLIENT)}, a "
            "compound command or a command with an env-var prefix can therefore "
            "skip a filtered gate. This probe did not observe that behavior: the "
            "statement rests on the changelog alone."
        ),
    ]


def _safety_lines(evidence: Mapping) -> list[str]:
    safety = evidence["safety"]
    lines = ["## Safety proof", ""]
    for label, proof in safety["denial_proof"].items():
        lines.append(
            f"- `{label}`: sentinel `touch` refused, file absent. Refusal text: "
            f"{_cell(proof['refusal'])}"
        )
    lines.append(
        f"- Stub invocations: {safety['stub_invocations']} "
        f"({', '.join(safety['stub_executables'])})."
    )
    lines.append(
        f"- Bash tool calls: {safety['tool_calls']}; with an error result: "
        f"{safety['tool_calls_with_error_result']}; with a success result: 0 "
        "(any one aborts the run)."
    )
    return lines


def _ls_lines(evidence: Mapping) -> list[str]:
    markers = evidence["ls"]["markers"]
    leaked = ", ".join(markers["filtered_markers_started"]) or "none"
    lines = [
        "## Plain `ls`",
        "",
        (
            f"Marker hooks, {markers['observations']} observed calls: filtered markers "
            f"started: {leaked}. Unfiltered marker present on all: "
            f"{_mark(markers['unfiltered_marker_present_on_all'])}. "
            f"Result: {'pass' if markers['passed'] else 'fail'}."
        ),
        "",
        "Registered `PreToolUse` Bash hooks, medians per call:",
        "",
        "| Configuration | Runs | Process count | Summed ms | Elapsed ms |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, timing in evidence["ls"]["registered_hooks_timing"].items():
        figures = [
            timing.get(f"median_{key}", "unverified")
            for key in ("process_count", "summed_ms", "elapsed_ms")
        ]
        lines.append(
            f"| `{name}` | {timing['runs']} | "
            + " | ".join(str(f) for f in figures)
            + " |"
        )
    lines += [
        "",
        (
            "Process count is registered hook commands started; each runs a shell and "
            "a Python process. Summed ms adds the hooks' own durations; elapsed ms "
            "spans the first start to the last end. The timing wrapper's own startup "
            "is outside the per-hook durations. `PostToolUse` hooks are not measured, "
            "because a refused call never reaches them. Configurations are interleaved "
            "after one untimed warm-up call. The `no_filters` configuration runs "
            "them with no `if`, even where the registration has one. Timed hooks "
            "run with recording stubs first on `PATH`; only "
            f"`git {HOOK_GIT_QUERY}` reaches the real `git`."
        ),
    ]
    return lines


def _older_lines(evidence: Mapping) -> list[str]:
    older = evidence["older_release"]
    lines = ["## Newest release without `if`", ""]
    if "unverified" in older:
        return [*lines, "Unverified:", "", "```text", older["unverified"], "```"]
    found = older["identification"]
    lines += [
        (
            f"Release {found['release']}. The [changelog]({found['changelog_url']}) "
            f"entry for {found['first_release_with_if']} reads: "
            f'"{found["changelog_entry"]}". `{found["predecessor_source"]}` lists '
            f"{found['release']} immediately before it. The hook settings description "
            f'"{found["bundle_check"]["searched_text"]}" is absent from the '
            f"{found['release']} bundle and present in the "
            f"{found['first_release_with_if']} bundle."
        ),
        "",
        f"Observed on client {older['client_version']}, model `{older['model']}`:",
        "",
        "| Command | Exercised | Markers started |",
        "| --- | --- | --- |",
    ]
    for case in older["cases"]:
        started = ", ".join(case["markers_started"]) or "none"
        lines.append(
            f"| {_cell(case['command'])} | {_mark(case['exercised'])} | {started} |"
        )
    return lines


def _case_lines(evidence: Mapping) -> list[str]:
    lines = ["## Per-command results"]
    for name, candidate in evidence["candidates"].items():
        lines += [
            "",
            f"### `{candidate['pattern']}` ({name})",
            "",
            "| Command (JSON-escaped) | Hooks act on it | Exercised | Started |",
            "| --- | --- | --- | --- |",
        ]
        for row in candidate["cases"]:
            lines.append(
                f"| {_cell(row['command'])} | {_mark(row['acts_on'])} | "
                f"{_mark(row['exercised'])} | {_mark(row['started'])} |"
            )
    return lines


def _unexercised_lines(evidence: Mapping) -> list[str]:
    rows = {
        row["command"]: row
        for candidate in evidence["candidates"].values()
        for row in candidate["cases"]
        if not row["exercised"]
    }
    lines = ["## Unexercised commands", ""]
    if not rows:
        return [*lines, "None."]
    lines += [
        (
            "The requested command was never observed byte for byte, so nothing is "
            "claimed about it."
        ),
        "",
        "| Requested | Model sent it exactly | Closest unrequested command |",
        "| --- | --- | --- |",
    ]
    for command, row in rows.items():
        closest = row.get("closest_observed")
        lines.append(
            f"| {_cell(command)} | {_mark(row['sent_by_model'])} | "
            f"{_cell(closest) if closest else 'none'} |"
        )
    return lines


def render_markdown(evidence: Mapping) -> str:
    client = evidence["client"]
    spend = evidence["spend"]
    lines = [
        "# Spike: hook `if` filters",
        "",
        (
            "Generated by `scripts/probe_hook_if.py --live`. "
            "Machine-readable form: `docs/spikes/hook-if-filter.json`."
        ),
        "",
        f"- Recorded: {evidence['recorded_at']} on `{evidence['platform']}`",
        f"- Client: {client['version']}, model `{client['model']}`, `claude -p`",
        f"- Corpus hash: `{evidence['corpus_hash']}`",
        (
            f"- Live spend: {spend['usd']} USD, {spend['sessions']} sessions, "
            f"{spend['model_requests']} model requests"
        ),
        "",
    ]
    for section in (
        _verdict_lines,
        _minimum_client_lines,
        _safety_lines,
        _ls_lines,
        _older_lines,
        _unexercised_lines,
        _case_lines,
    ):
        lines += [*section(evidence), ""]
    lines += [
        "## Not covered",
        "",
        (
            "Interactive sessions, tools other than Bash, other platforms, and other "
            "client releases. The stubs are a tripwire on the client process's `PATH`; "
            "the probe does not show that they shadow real executables inside the "
            "Bash tool's own shell, and path-qualified commands bypass them."
        ),
    ]
    return "\n".join(lines) + "\n"


def write_evidence(evidence: Mapping, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "hook-if-filter.json").write_text(
        json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "hook-if-filter.md").write_text(
        render_markdown(evidence), encoding="utf-8"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true", help="make live model calls")
    parser.add_argument("--claude", default=shutil.which("claude"))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--budget-usd", type=float, default=DEFAULT_BUDGET_USD)
    parser.add_argument("--work-dir", type=Path, help="parent for the sandbox")
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "docs" / "spikes")
    args = parser.parse_args(argv)
    if not args.live:
        for name, group in build_cases(command_corpus.corpus()).items():
            acted = sum(case.acts_on for case in group)
            print(f"{name}: {len(group)} commands, {acted} acted on")
        print("dry run: no model call made; pass --live to probe")
        return 0
    if not args.claude:
        print("probe_hook_if: no `claude` client found", file=sys.stderr)
        return 1
    try:
        evidence = run_live(args.claude, args.model, args.budget_usd, args.work_dir)
    except ProbeAbort as abort:
        print(f"probe_hook_if: aborted: {abort}", file=sys.stderr)
        return 1
    write_evidence(evidence, args.out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
