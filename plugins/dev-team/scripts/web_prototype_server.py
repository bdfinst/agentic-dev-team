#!/usr/bin/env python3
"""Dev-server helper for the /web-prototype skill.

The skill, not the framework, chooses the port: this script picks a free port,
passes it in the framework's own form, waits for an HTTP answer, and only then
reports the URL. POSIX only; Windows exits non-zero with "not supported yet".

Usage:
    web_prototype_server.py detect [--repo DIR]
    web_prototype_server.py config set [--cmd COMMAND] [--timeout SECONDS] [--repo DIR]
    web_prototype_server.py start  [--repo DIR]
    web_prototype_server.py install [--repo DIR]
    web_prototype_server.py find   [--repo DIR]
    web_prototype_server.py stop   [--repo DIR]

Exit codes: 0 success; 1 failure; 3 no dev command known, so the caller must
ask the user for one that contains {port}. `find` exits 1 when no server
answers. `stop` exits 0 when nothing runs.

State lives under git dirs, so no checkout shows an untracked file: the shared
config in <git-common-dir>/web-prototype/, and per worktree the server state,
log, and install marker in <git-dir>/web-prototype/.

`start` records the server's start time (from `ps`) next to its pid. `find` and
`stop` trust a pid only while its start time still matches, so a pid that a later
process reused is stale state, never a target. Limits: a script that already sets
its own port gets exit 3, and the check that the answering socket belongs to the
spawned process is "it is still alive 0.5 s after the first answer", not proof.

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import argparse
import enum
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path
from typing import Protocol, TextIO

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_NEEDS_COMMAND = 3  # no command known; ask the user for one

PORT_PLACEHOLDER = "{port}"

#: Seconds to wait for the dev server to answer unless the config says otherwise.
DEFAULT_START_TIMEOUT_S = 120

#: Seconds between HTTP polls while waiting for the server.
POLL_INTERVAL_S = 0.25

#: Seconds the spawned process must outlive the first HTTP answer. A server that
#: lost the race for its port dies while another process answers on that port.
ANSWER_CONFIRM_S = 0.5

#: How far apart two readings of one process's start time may be. `ps` derives
#: the start time from the current clock and the uptime, so it can drift a second.
START_TIME_TOLERANCE_S = 2

#: Lines of the server log shown when a start fails.
LOG_TAIL_LINES = 40

#: How a server's log says some port was taken: Node, Vite, react-scripts, and
#: Python's `OSError: [Errno 48|98]`.
BIND_RACE = re.compile(
    r"address already in use|EADDRINUSE|port \d+ is (?:already )?in use"
    r"|already running on port \d+|errno (?:48|98)",
    re.IGNORECASE,
)

#: A port a log line names: "port 3000", ":::3000", "127.0.0.1:3000". Four or five
#: digits, so clock times such as 12:30:45 do not count.
PORT_IN_LOG_LINE = re.compile(r"(?:\bport\s+|:)(\d{4,5})\b", re.IGNORECASE)

#: Directory name under a git dir for everything the script writes.
TOOL_DIR = "web-prototype"

#: npm scripts that start a dev server, in the order the skill prefers them.
SCRIPT_PRECEDENCE = ("dev:prototype", "dev", "start")

#: Script body -> how the framework takes a port. Each row is
#: (body pattern, environment prefix, arguments after `npm run <script> --`).
#: A body that only builds (`vite build`, `react-scripts build`) must not match.
PORT_FORMS = (
    (
        re.compile(r"(?<![\w-])vite(?![\w-])(?!\s+build\b)"),
        "",
        "--port {port} --strictPort",
    ),
    (re.compile(r"\bnext\s+dev\b"), "", "-p {port}"),
    (re.compile(r"\bng\s+serve\b"), "", "--port {port}"),
    (re.compile(r"\breact-scripts\s+start\b"), "PORT={port} ", ""),
)

#: A script body that already fixes its own port: `PORT=3000 ...`, `cross-env
#: PORT=3000 ...`, `--port 3000`, `--port=3000`, `-p 3000`. Appending ours would
#: give the command two ports. Over-matching (`mkdir -p dist && vite`) is safe:
#: the result is a request for a configured command, never a wrong one.
PORT_ALREADY_SET = re.compile(r"(?<![\w-])PORT=|(?<!\S)--port\b|(?<!\S)-p(?:\s|=|\d)")

#: Config files at the project root that name a framework when no dev script
#: exists. Order matters: SvelteKit projects carry a vite config too.
MARKER_COMMANDS = (
    (
        ("svelte.config.js", "svelte.config.ts", "svelte.config.mjs"),
        "npx vite dev --port {port} --strictPort",
    ),
    (
        ("next.config.js", "next.config.mjs", "next.config.ts", "next.config.cjs"),
        "npx next dev -p {port}",
    ),
    (("angular.json",), "npx ng serve --port {port}"),
    (
        (
            "vite.config.ts",
            "vite.config.js",
            "vite.config.mjs",
            "vite.config.mts",
            "vite.config.cjs",
            "vite.config.cts",
        ),
        "npx vite --port {port} --strictPort",
    ),
)

#: Lockfile -> the frozen install command for its package manager.
INSTALL_BY_LOCKFILE = (
    ("package-lock.json", "npm ci"),
    ("pnpm-lock.yaml", "pnpm install --frozen-lockfile"),
    ("yarn.lock", "yarn install --frozen-lockfile"),
)


class Files(Protocol):
    """Read access to a project root. `detect` does no other I/O."""

    def read_text(self, name: str) -> str | None: ...

    def exists(self, name: str) -> bool: ...


class DiskFiles:
    """`Files` over a directory on disk."""

    def __init__(self, root: Path):
        self.root = root

    def read_text(self, name: str) -> str | None:
        try:
            return (self.root / name).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None

    def exists(self, name: str) -> bool:
        return (self.root / name).is_file()


@dataclass(frozen=True)
class Detection:
    """What `detect` found. `dev_command` carries a literal `{port}`."""

    dev_command: str | None
    script: str | None
    install_command: str | None
    reason: str

    @property
    def needs_command(self) -> bool:
        return self.dev_command is None


def _scripts(files: Files) -> dict[str, str]:
    text = files.read_text("package.json")
    if text is None:
        return {}
    try:
        scripts = json.loads(text).get("scripts")
    except (ValueError, AttributeError):
        return {}
    if not isinstance(scripts, dict):
        return {}
    return {k: v for k, v in scripts.items() if isinstance(v, str)}


def _command_for_script(script: str, body: str) -> str | None:
    for pattern, env_prefix, port_args in PORT_FORMS:
        if pattern.search(body):
            tail = f" -- {port_args}" if port_args else ""
            return f"{env_prefix}npm run {shlex.quote(script)}{tail}"
    return None


def _install_command(files: Files) -> str | None:
    for lockfile, command in INSTALL_BY_LOCKFILE:
        if files.exists(lockfile):
            return command
    return None


def detect(files: Files) -> Detection:
    """Find the dev command and the install command for a project."""
    install = _install_command(files)
    scripts = _scripts(files)
    chosen = next((s for s in SCRIPT_PRECEDENCE if scripts.get(s, "").strip()), None)
    if chosen is not None:
        body = scripts[chosen].strip()
        command = _command_for_script(chosen, body)
        if command is None:
            reason = f'script "{chosen}" runs "{body}", which has no known port form'
            return Detection(None, chosen, install, reason)
        if PORT_ALREADY_SET.search(body):
            reason = f'script "{chosen}" runs "{body}", which already sets a port'
            return Detection(None, chosen, install, reason)
        return Detection(command, chosen, install, f'script "{chosen}"')
    for markers, command in MARKER_COMMANDS:
        found = next((m for m in markers if files.exists(m)), None)
        if found is not None:
            return Detection(command, None, install, f"marker {found}")
    return Detection(None, None, install, "no dev script and no framework marker found")


class ScriptError(Exception):
    """A failure with a message fit to show the user as is."""


@dataclass(frozen=True)
class Paths:
    """Every location the script writes. All sit under git dirs, so no checkout
    shows an untracked file and the skill's dirty checks stay honest."""

    config: Path  # shared by every worktree: <git-common-dir>/web-prototype/
    state_dir: Path  # per worktree: <git-dir>/web-prototype/
    state: Path
    log: Path
    install_marker: Path


def paths(repo: Path) -> Paths:
    """The config, state, log, and install-marker locations for a checkout."""
    result = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--git-dir", "--git-common-dir"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise ScriptError(f"not a git repository: {repo}")
    git_dir, common_dir = (
        (repo / line).resolve() for line in result.stdout.splitlines()
    )
    state_dir = git_dir / TOOL_DIR
    return Paths(
        config=common_dir / TOOL_DIR / "config.json",
        state_dir=state_dir,
        state=state_dir / "state.json",
        log=state_dir / "server.log",
        install_marker=state_dir / "install-marker",
    )


def load_config(where: Paths) -> dict:
    """The saved config, or {} when none is saved."""
    try:
        text = where.config.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as err:
        raise ScriptError(f"cannot read {where.config}: {err}") from err
    try:
        config = json.loads(text)
    except ValueError as err:
        raise ScriptError(
            f"{where.config} is not valid JSON; fix or delete it"
        ) from err
    if not isinstance(config, dict):
        raise ScriptError(f"{where.config} must hold a JSON object; fix or delete it")
    return config


def _write_atomic(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def set_config(
    where: Paths, *, command: str | None = None, timeout_s: int | None = None
) -> dict:
    """Save a dev command and/or a start timeout; refuse before writing anything."""
    if command is None and timeout_s is None:
        raise ScriptError("config set needs --cmd and/or --timeout")
    if command is not None and PORT_PLACEHOLDER not in command:
        raise ScriptError(
            f"the dev command needs {PORT_PLACEHOLDER} where the port goes, "
            f"for example: node server.js --port {PORT_PLACEHOLDER}"
        )
    if timeout_s is not None and timeout_s < 1:
        raise ScriptError("the start timeout must be at least 1 second")
    config = load_config(where)
    if command is not None:
        config["dev_command"] = command
    if timeout_s is not None:
        config["start_timeout_s"] = timeout_s
    _write_atomic(where.config, json.dumps(config, indent=2) + "\n")
    return config


class NeedsCommand(ScriptError):
    """No dev command is known for the project; the user must supply one."""


class Process(Protocol):
    pid: int

    def poll(self) -> int | None: ...

    def wait(self, timeout: float | None = None) -> int | None: ...


def http_answers(url: str) -> bool:
    """True when the URL gives any HTTP response, including an error status."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=2):
            return True
    except urllib.error.HTTPError:
        return True
    except (urllib.error.URLError, HTTPException, OSError):
        return False


def spawn_process(command: str, cwd: Path, log: Path) -> subprocess.Popen:
    """Run `command` in its own session so the whole process tree can be signalled
    as one group; its output goes to `log`."""
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("wb") as sink:
        return subprocess.Popen(
            command,
            shell=True,  # the command is user-saved or detected, and may set env vars
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=sink,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )


def process_start_epoch(pid: int) -> int | None:
    """When `pid` started, in epoch seconds, from `ps -o lstart=` (the same on
    Linux and macOS); None when there is no such process or `ps` cannot say.

    Recorded next to a pid, it tells the process that was started from one that
    later reused the pid, for example after a reboot."""
    try:
        result = subprocess.run(
            ["ps", "-o", "lstart=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            env={**os.environ, "LC_ALL": "C"},  # month and day names in English
        )
        started = time.strptime(result.stdout.strip(), "%a %b %d %H:%M:%S %Y")
        return int(time.mktime(started))
    except (OSError, ValueError, OverflowError, subprocess.TimeoutExpired):
        return None


def process_alive(pid: int) -> bool:
    """True when `pid` is a live process group leader, which is what `start`
    makes every server. A process that is not a leader is a stranger that reused
    the pid, and must never be signalled."""
    try:
        reaped, _ = os.waitpid(pid, os.WNOHANG)  # reap our own exited child
    except ChildProcessError:
        pass  # not our child, or already reaped
    else:
        if reaped == pid:
            return False
    try:
        return os.getpgid(pid) == pid
    except ProcessLookupError:
        return False


def _group_has_live_members(pgid: int) -> bool:
    """True when a process other than a zombie is in group `pgid`. When `ps` cannot
    say, assume so: the caller then reports a failure instead of a success."""
    try:
        listing = subprocess.run(
            ["ps", "-A", "-o", "pgid=", "-o", "stat="],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return True
    for line in listing.splitlines():
        fields = line.split()
        if (
            len(fields) == 2
            and fields[0] == str(pgid)
            and not fields[1].startswith("Z")
        ):
            return True
    return False


def kill_process_group(pid: int) -> None:
    """Stop every process in the group `pid` leads. Refuses this script's own
    process and group, whatever the caller believes the pid is.

    A group that is already gone is not an error. macOS answers EPERM, not ESRCH,
    for a group that holds only zombies, so EPERM is swallowed only when no live
    member remains; with one, nothing was signalled and the failure is reported."""
    if pid in (os.getpid(), os.getpgrp()):
        raise ScriptError(f"refusing to signal {pid}: it is this script's own group")
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except PermissionError as err:
        if _group_has_live_members(pid):
            raise ScriptError(
                f"not permitted to signal process group {pid}; it was not stopped"
            ) from err


def pick_free_port() -> int:
    """Ask the OS for a free port on the loopback interface."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def run_shell(command: str, cwd: Path) -> tuple[int, str]:
    """Run a shell command to completion; return its exit code and combined output."""
    result = subprocess.run(
        command,
        shell=True,  # the command comes from a lockfile table, never from user input
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        check=False,
    )
    return result.returncode, result.stdout


@dataclass(frozen=True)
class Runtime:
    """Everything `start` needs from the outside world, so tests can replace it."""

    http_get: Callable[[str], bool] = http_answers
    spawn: Callable[[str, Path, Path], Process] = spawn_process
    kill_group: Callable[[int], None] = kill_process_group
    pick_port: Callable[[], int] = pick_free_port
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    pid_alive: Callable[[int], bool] = process_alive
    start_time: Callable[[int], int | None] = process_start_epoch
    run_install: Callable[[str, Path], tuple[int, str]] = run_shell


def _timeout_s(config: dict) -> int:
    value = config.get("start_timeout_s", DEFAULT_START_TIMEOUT_S)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ScriptError(
            "start_timeout_s in the config must be a whole number of seconds, 1 or more"
        )
    return value


def resolve_command(repo: Path, config: dict) -> str:
    """The saved command if there is one, else the detected one."""
    saved = config.get("dev_command")
    if saved is not None:
        if not isinstance(saved, str) or PORT_PLACEHOLDER not in saved:
            raise ScriptError(
                f"dev_command in the config needs {PORT_PLACEHOLDER} where the port goes"
            )
        return saved
    found = detect(DiskFiles(repo))
    if found.dev_command is None:
        raise NeedsCommand(
            f"no dev command known for this project ({found.reason}). Save one that "
            f"has {PORT_PLACEHOLDER} where the port goes, for example:\n"
            f'  web_prototype_server.py config set --cmd "node server.js --port {PORT_PLACEHOLDER}"'
        )
    return found.dev_command


def lost_port_race(log_text: str, port: int) -> bool:
    """True when the log says `port`, the one this script chose, was taken. A line
    about another port (Vite's HMR port, say) is no reason to retry; a line that
    names no port (Python's `Errno 98`) is taken to be about the only one chosen."""
    for line in log_text.splitlines():
        if not BIND_RACE.search(line):
            continue
        named = {int(found) for found in PORT_IN_LOG_LINE.findall(line)}
        if not named or port in named:
            return True
    return False


def _log_tail(log: Path) -> str:
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return "(no server log)"
    return "\n".join(lines[-LOG_TAIL_LINES:])


def _wait_for_answer(proc: Process, url: str, timeout_s: int, rt: Runtime) -> str:
    """Poll until the URL answers, the process exits, or the timeout passes.

    An answer counts only while the spawned process still lives, and again after
    `ANSWER_CONFIRM_S`: otherwise a stranger that holds the port would pass for
    the server. This cannot prove the process owns the socket, but a process that
    lost the race for the port exits within that time."""
    deadline = rt.clock() + timeout_s
    while True:
        if proc.poll() is not None:
            return "exited"
        if rt.http_get(url):
            rt.sleep(ANSWER_CONFIRM_S)
            return "exited" if proc.poll() is not None else "answered"
        if rt.clock() >= deadline:
            return "timed out"
        rt.sleep(POLL_INTERVAL_S)


def _write_state(
    where: Paths,
    proc: Process,
    port: int,
    url: str,
    command: str,
    start_epoch: int | None,
) -> None:
    state = {
        "pid": proc.pid,
        "start_epoch": start_epoch,
        "port": port,
        "url": url,
        "command": command,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    _write_atomic(where.state, json.dumps(state, indent=2) + "\n")


def read_state(where: Paths) -> dict | None:
    """The recorded server, or None. A missing, unreadable, or malformed state file
    is discarded; so is one whose pid could not be a server's (0, 1, negative)."""
    try:
        state = json.loads(where.state.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        state = None
    pid = state.get("pid") if isinstance(state, dict) else None
    if (
        not isinstance(pid, int)
        or isinstance(pid, bool)
        or pid <= 1
        or not isinstance(state.get("url"), str)
    ):
        where.state.unlink(missing_ok=True)
        return None
    return state


class ServerStatus(enum.Enum):
    RUNNING = "running"
    NONE = "none"
    UNRESPONSIVE = "unresponsive"  # the process lives but the URL does not answer


def is_our_server(state: dict, rt: Runtime) -> bool:
    """True only for the process `start` recorded: a live group leader that is not
    this script's own group and still has the start time recorded with its pid.
    Anything else is a stranger that reused the pid and must never be signalled."""
    pid = state["pid"]
    if pid in (os.getpid(), os.getpgrp()) or not rt.pid_alive(pid):
        return False
    recorded = state.get("start_epoch")
    if isinstance(recorded, bool) or not isinstance(recorded, int):
        return False
    actual = rt.start_time(pid)
    return actual is not None and abs(actual - recorded) <= START_TIME_TOLERANCE_S


def find_server(where: Paths, rt: Runtime) -> tuple[ServerStatus, dict | None]:
    """Confirm the recorded server is alive and answering. State left by a dead
    process is removed. State of a live process that does not answer is kept: only
    `stop` may signal it."""
    state = read_state(where)
    if state is None:
        return ServerStatus.NONE, None
    if not is_our_server(state, rt):
        where.state.unlink(missing_ok=True)
        return ServerStatus.NONE, None
    if not rt.http_get(state["url"]):
        return ServerStatus.UNRESPONSIVE, state
    return ServerStatus.RUNNING, state


def find_command(repo: Path, rt: Runtime, out: TextIO) -> int:
    status, state = find_server(paths(repo), rt)
    if status is ServerStatus.RUNNING:
        print(state["url"], file=out)
        return EXIT_OK
    if status is ServerStatus.UNRESPONSIVE:
        print(
            f"no server answering: process {state['pid']} is running but "
            f"{state['url']} does not respond; run stop to end it",
            file=out,
        )
    else:
        print("no server running", file=out)
    return EXIT_FAILED


def stop_command(repo: Path, rt: Runtime, out: TextIO) -> int:
    where = paths(repo)
    state = read_state(where)
    if state is None:
        print("no server running", file=out)
        return EXIT_OK
    if is_our_server(state, rt):
        rt.kill_group(state["pid"])
        print(f"stopped the dev server (process group {state['pid']})", file=out)
    else:
        print("no server running (cleared stale state)", file=out)
    where.state.unlink(missing_ok=True)
    return EXIT_OK


def start_server(repo: Path, rt: Runtime, out: TextIO, err: TextIO) -> int:
    """Start the dev server on a port this script chooses; report its URL only once
    it answers. Retries once when the server loses the race for its port."""
    where = paths(repo)
    status, running = find_server(where, rt)
    if status is ServerStatus.RUNNING:
        print("the dev server is already running", file=out)
        print(running["url"], file=out, flush=True)
        return EXIT_OK
    if status is ServerStatus.UNRESPONSIVE:
        raise ScriptError(
            f"process {running['pid']} from an earlier start is still running but "
            "does not answer; run stop first"
        )
    config = load_config(where)
    command = resolve_command(repo, config)
    timeout_s = _timeout_s(config)
    for attempt in (1, 2):
        port = rt.pick_port()
        url = f"http://localhost:{port}"
        proc = rt.spawn(command.replace(PORT_PLACEHOLDER, str(port)), repo, where.log)
        start_epoch = rt.start_time(proc.pid)
        _write_state(
            where,
            proc,
            port,
            url,
            command.replace(PORT_PLACEHOLDER, str(port)),
            start_epoch,
        )
        print(
            f"waiting up to {timeout_s} s for the dev server on port {port}",
            file=out,
            flush=True,
        )
        outcome = _wait_for_answer(proc, url, timeout_s, rt)
        if outcome == "answered":
            if start_epoch is None:
                rt.kill_group(proc.pid)
                proc.wait()
                where.state.unlink(missing_ok=True)
                raise ScriptError(
                    f"cannot read the start time of process {proc.pid} with ps, so "
                    "a later process with the same pid could not be told from the "
                    "server; stopped it"
                )
            print(url, file=out, flush=True)
            return EXIT_OK
        rt.kill_group(proc.pid)
        proc.wait()
        where.state.unlink(missing_ok=True)
        if not (
            outcome == "exited"
            and attempt == 1
            and lost_port_race(_log_tail(where.log), port)
        ):
            break
    reason = (
        f"did not answer within {timeout_s} s"
        if outcome == "timed out"
        else f"exited (code {proc.poll()}) before answering"
    )
    print(f"the dev server {reason}. Last {LOG_TAIL_LINES} log lines:", file=err)
    print(_log_tail(where.log), file=err)
    return EXIT_FAILED


class InstallState(enum.Enum):
    """What the install marker file says about a worktree's dependencies."""

    INCOMPLETE = "incomplete"
    COMPLETE = "complete"


def install_state(where: Paths) -> InstallState | None:
    """The marker's state, or None when install never ran."""
    try:
        return InstallState(where.install_marker.read_text(encoding="utf-8").strip())
    except (FileNotFoundError, ValueError):
        return None


def _set_install_state(where: Paths, state: InstallState) -> None:
    _write_atomic(where.install_marker, state.value + "\n")


def install_dependencies(repo: Path, rt: Runtime, out: TextIO, err: TextIO) -> int:
    """Install with the lockfile's package manager. The marker reads `incomplete`
    from the start and `complete` only after an install that exited 0."""
    where = paths(repo)
    command = detect(DiskFiles(repo)).install_command
    if command is None:
        _set_install_state(where, InstallState.COMPLETE)
        print("nothing to install: no lockfile found", file=out)
        return EXIT_OK
    _set_install_state(where, InstallState.INCOMPLETE)
    print(f"installing dependencies: {command}", file=out, flush=True)
    code, output = rt.run_install(command, repo)
    if code != 0:
        print(
            f"install failed with exit code {code}. Last {LOG_TAIL_LINES} output lines:",
            file=err,
        )
        print("\n".join(output.splitlines()[-LOG_TAIL_LINES:]), file=err)
        return EXIT_FAILED
    _set_install_state(where, InstallState.COMPLETE)
    print("dependencies installed", file=out)
    return EXIT_OK


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="web_prototype_server.py", description=__doc__
    )
    commands = parser.add_subparsers(dest="command", required=True)
    detect_cmd = commands.add_parser(
        "detect", help="print the detected commands as JSON"
    )
    detect_cmd.add_argument("--repo", type=Path, default=None)
    config_cmd = commands.add_parser("config", help="save shared server settings")
    config_cmd.add_argument("action", choices=["set"])
    config_cmd.add_argument("--repo", type=Path, default=None)
    config_cmd.add_argument(
        "--cmd", help=f"dev command; must contain {PORT_PLACEHOLDER}"
    )
    config_cmd.add_argument(
        "--timeout", type=int, help="seconds to wait for the server"
    )
    start_cmd = commands.add_parser(
        "start", help="start the dev server and print its URL once it answers"
    )
    start_cmd.add_argument("--repo", type=Path, default=None)
    for name, text in (
        ("find", "print the URL of the running dev server"),
        ("stop", "end the dev server's whole process group"),
    ):
        commands.add_parser(name, help=text).add_argument(
            "--repo", type=Path, default=None
        )
    install_cmd = commands.add_parser(
        "install", help="install dependencies and record the result in a marker"
    )
    install_cmd.add_argument("--repo", type=Path, default=None)
    return parser


def _run(args: argparse.Namespace, runtime: Runtime) -> int:
    repo = (args.repo or Path.cwd()).resolve()
    if args.command == "detect":
        found = detect(DiskFiles(repo))
        print(json.dumps({**asdict(found), "needs_command": found.needs_command}))
        return EXIT_OK
    if args.command == "start":
        return start_server(repo, runtime, sys.stdout, sys.stderr)
    if args.command == "find":
        return find_command(repo, runtime, sys.stdout)
    if args.command == "stop":
        return stop_command(repo, runtime, sys.stdout)
    if args.command == "install":
        return install_dependencies(repo, runtime, sys.stdout, sys.stderr)
    set_config(paths(repo), command=args.cmd, timeout_s=args.timeout)
    print("saved")
    return EXIT_OK


def main(
    argv: Sequence[str] | None = None,
    *,
    platform: str | None = None,
    runtime: Runtime | None = None,
) -> int:
    if (platform or sys.platform).startswith("win"):
        print("web-prototype server: Windows is not supported yet", file=sys.stderr)
        return EXIT_FAILED
    args = _build_parser().parse_args(argv)
    try:
        return _run(args, runtime or Runtime())
    except NeedsCommand as err:
        print(f"web-prototype server: {err}", file=sys.stderr)
        return EXIT_NEEDS_COMMAND
    except ScriptError as err:
        print(f"web-prototype server: {err}", file=sys.stderr)
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
