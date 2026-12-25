#!/usr/bin/env python3
"""Dev-server helper for the /web-prototype skill.

The skill, not the framework, chooses the port: this script picks a free port,
passes it in the framework's own form, waits for an HTTP answer, and only then
reports the URL. POSIX only; Windows exits non-zero with "not supported yet".

Usage:
    web_prototype_server.py detect [--repo DIR]
    web_prototype_server.py config set [--cmd COMMAND] [--timeout SECONDS] [--repo DIR]
    web_prototype_server.py start  [--repo DIR]
    web_prototype_server.py install [--status] [--repo DIR]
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
its own port or host gets exit 3. The answering socket counts as the server's when
`lsof` shows it in the spawned process group; without that evidence (no `lsof`, or
a listener of another user) the check is "it is still alive 0.5 s after the first
answer", not proof.
`start`, `stop`, `find`, and `install` take a per-worktree lock, which the
worktree script's `remove` takes too, and `config set` a lock on the shared
config; each fails at once when another run holds it. `install` stops a
package manager that runs past `INSTALL_TIMEOUT_S`.

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import argparse
import contextlib
import enum
import hashlib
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
from typing import NamedTuple, Protocol, TextIO

try:
    import fcntl
except ImportError:  # Windows: `main` exits with "not supported yet" first
    fcntl = None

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

#: Seconds the spawned process must outlive answers from a listener outside its
#: process group. A framework that lost the port fails to bind and exits well
#: within this; a command whose listener is another process by design (`docker
#: run -p`, whose port the Docker daemon holds) stays alive and is accepted.
FOREIGN_LISTENER_CONFIRM_S = 10

#: How far apart two readings of one process's start time may be. `ps` derives
#: the start time from the current clock and the uptime, so it can drift a second.
START_TIME_TOLERANCE_S = 2

#: Lines of the server log shown when a start fails.
LOG_TAIL_LINES = 40

#: How many times `start` spawns the server: once, plus one retry after a lost
#: race for the port.
MAX_START_ATTEMPTS = 2

#: Seconds allowed for one HTTP probe of the server's URL.
HTTP_PROBE_TIMEOUT_S = 2

#: Seconds allowed for one `ps` call about one process.
PS_PROCESS_TIMEOUT_S = 5

#: The `ps -o stat=` letter that starts a zombie's state.
ZOMBIE_STAT_PREFIX = "Z"

#: Seconds allowed for one `ps` call that lists every process.
PS_LISTING_TIMEOUT_S = 10

#: The only URLs `start` ever records; anything else in state was hand-edited.
STATE_URL = re.compile(r"http://(?:localhost|127\.0\.0\.1):\d{1,5}")

#: The lowest pid a server can have: 0 and 1 are the kernel and init.
LOWEST_SERVER_PID = 2

#: The highest pid any process can have: pid_t is a signed 32-bit integer.
HIGHEST_PID = 2**31 - 1

#: The highest TCP port.
HIGHEST_PORT = 65535

#: Loopback address every built-in command binds to. A framework default or a
#: project config can listen on 0.0.0.0 (`next dev`, react-scripts, Vite and
#: `ng serve` with `host: 0.0.0.0`), which would put a prototype on the local
#: network. The command-line host overrides the config file
#: (https://nextjs.org/docs/app/api-reference/cli/next,
#: https://create-react-app.dev/docs/advanced-configuration/,
#: https://vite.dev/config/server-options#server-host,
#: https://angular.dev/cli/serve).
LOOPBACK_HOST = "127.0.0.1"

#: Where a command starts inside a script body: the body's start, or after `&&`,
#: `||`, `;`, or `|`; then optional `VAR=value` words, an optional `cross-env`,
#: an optional `npx` with its options, and an optional `node_modules/.bin/`
#: path. A framework name anywhere else
#: (`node vite.js`, `--config vite.config.ts`) is an argument, not the framework.
COMMAND_START = (
    r"(?:^|[;&|])\s*(?:\w+=\S*\s+)*(?:cross-env\s+(?:\w+=\S*\s+)*)?"
    r"(?:npx\s+(?:-\S*\s+)*)?(?:\S*node_modules/\.bin/)?"
)
#: The framework word ends at whitespace, a command separator, or the body's end.
WORD_END = r"(?=[\s;&|]|$)"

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

#: Largest project file `detect` reads; a package.json is far smaller.
MAX_PROJECT_FILE_BYTES = 10 * 1024 * 1024

#: Directory name under a git dir for everything the script writes.
TOOL_DIR = "web-prototype"

#: npm scripts that start a dev server, in the order the skill prefers them.
SCRIPT_PRECEDENCE = ("dev:prototype", "dev", "start")

#: Script body -> how the framework takes a port. Each row is
#: (body pattern, environment prefix, arguments after `npm run <script> --`).
#: A body that only builds (`vite build`, `react-scripts build`) must not match.
PORT_FORMS = (
    (
        re.compile(COMMAND_START + r"vite" + WORD_END + r"(?!\s+build\b)"),
        "",
        f"--port {{port}} --strictPort --host {LOOPBACK_HOST}",
    ),
    (
        re.compile(COMMAND_START + r"next\s+dev" + WORD_END),
        "",
        f"-p {{port}} -H {LOOPBACK_HOST}",
    ),
    (
        re.compile(COMMAND_START + r"ng\s+serve" + WORD_END),
        "",
        f"--port {{port}} --host {LOOPBACK_HOST}",
    ),
    (
        re.compile(COMMAND_START + r"react-scripts\s+start" + WORD_END),
        f"HOST={LOOPBACK_HOST} PORT={{port}} ",
        "",
    ),
)

#: After the framework, a body that runs another command (`vite & node api.js`,
#: `vite | pino-pretty`) or goes through a runner of several (`concurrently`)
#: would hand appended arguments to the wrong command.
MORE_COMMANDS_AFTER = re.compile(r"[&|;\n]|(?:^|\s)#")
#: A body whose end would swallow or break appended arguments: a control
#: character (`\r`, `\n`, ...) or a trailing backslash that escapes the space.
UNSAFE_BODY_END = re.compile(r"[\x00-\x1f]|\\\s*$")
#: A single `&` or `|` runs a second command at the same time as the first.
RUNS_BESIDE = re.compile(r"(?<![&|])[&|](?![&|])")
#: A redirection such as `2>&1` holds an `&` but runs no other command.
FD_REDIRECTION = re.compile(r"\d*[<>]&\d*-?")
MULTI_COMMAND_RUNNER = re.compile(
    r"(?<![\w-])(?:concurrently|run-p|run-s|npm-run-all)(?![\w-])"
)

#: A script body that already fixes its own port: `PORT=3000 ...`, `cross-env
#: PORT=3000 ...`, `--port 3000`, `--port=3000`, `-p 3000`. Appending ours would
#: give the command two ports. Over-matching (`mkdir -p dist && vite`) is safe:
#: the result is a request for a configured command, never a wrong one.
PORT_ALREADY_SET = re.compile(r"(?<![\w-])PORT=|(?<!\S)--port\b|(?<!\S)-p(?:\s|=|\d)")

#: A script body that already chooses its own address: `HOST=0.0.0.0 ...`,
#: `--host`, `-H`. Ours would then be a second, conflicting one.
HOST_ALREADY_SET = re.compile(
    r"(?<![\w-])HOST=|(?<!\S)--host(?:name)?\b|(?<!\S)-H(?:\s|=)"
)


def _unquoted(body: str) -> str:
    """The body with shell quoting removed, so `'--host' 0.0.0.0` reads as
    `--host 0.0.0.0`; the body itself when it does not parse."""
    try:
        return " ".join(shlex.split(body))
    except ValueError:
        return body


#: Config files at the project root that name a framework when no dev script
#: exists. Order matters: SvelteKit projects carry a vite config too. `npx --no`
#: runs only a locally installed binary; without it, npx with no TTY installs a
#: missing package from the registry without asking
#: (https://docs.npmjs.com/cli/commands/npm-exec).
MARKER_COMMANDS = (
    (
        ("svelte.config.js", "svelte.config.ts", "svelte.config.mjs"),
        f"npx --no -- vite dev --port {{port}} --strictPort --host {LOOPBACK_HOST}",
    ),
    (
        ("next.config.js", "next.config.mjs", "next.config.ts", "next.config.cjs"),
        f"npx --no -- next dev -p {{port}} -H {LOOPBACK_HOST}",
    ),
    (
        ("angular.json",),
        f"npx --no -p @angular/cli -- ng serve --port {{port}} --host {LOOPBACK_HOST}",
    ),
    (
        (
            "vite.config.ts",
            "vite.config.js",
            "vite.config.mjs",
            "vite.config.mts",
            "vite.config.cjs",
            "vite.config.cts",
        ),
        f"npx --no -- vite --port {{port}} --strictPort --host {LOOPBACK_HOST}",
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

    def __init__(self, root: Path, max_bytes: int = MAX_PROJECT_FILE_BYTES):
        self.root = root
        self.max_bytes = max_bytes

    def read_text(self, name: str) -> str | None:
        """The file's text; None when it is missing, not a regular file (a
        device such as /dev/zero would never end), larger than `max_bytes`, or
        not UTF-8."""
        path = self.root / name
        try:
            if not path.is_file() or path.stat().st_size > self.max_bytes:
                return None
            return path.read_text(encoding="utf-8")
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
    except (ValueError, AttributeError, RecursionError):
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


def _port_reaches_another_command(body: str) -> bool:
    """True when the port would reach a command other than the framework. Port
    arguments go to whatever runs after the framework. A port in the environment
    (react-scripts) reaches every command in the body, so any command that runs
    beside the framework (`&`, `|`) would compete for the port too."""
    for pattern, _env_prefix, port_args in PORT_FORMS:
        match = pattern.search(body)
        if not match:
            continue
        after = FD_REDIRECTION.sub("", body[match.end() :])
        if MORE_COMMANDS_AFTER.search(after):
            return True
        return not port_args and bool(RUNS_BESIDE.search(FD_REDIRECTION.sub("", body)))
    return False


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
        raw = scripts[chosen]
        body = raw.strip()
        if UNSAFE_BODY_END.search(raw):
            reason = (
                f'script "{chosen}" ends in or holds a control character or a '
                "trailing backslash, so appended arguments would not reach it"
            )
            return Detection(None, chosen, install, reason)
        command = _command_for_script(chosen, body)
        if MULTI_COMMAND_RUNNER.search(body) or (
            command is not None and _port_reaches_another_command(body)
        ):
            reason = (
                f'script "{chosen}" runs "{body}", which runs more than one '
                "command, so the port would not reach the framework"
            )
            return Detection(None, chosen, install, reason)
        if command is None:
            reason = f'script "{chosen}" runs "{body}", which has no known port form'
            return Detection(None, chosen, install, reason)
        if PORT_ALREADY_SET.search(_unquoted(body)):
            reason = f'script "{chosen}" runs "{body}", which already sets a port'
            return Detection(None, chosen, install, reason)
        if HOST_ALREADY_SET.search(_unquoted(body)):
            reason = f'script "{chosen}" runs "{body}", which already sets a host'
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
    lock: Path


#: The longest any one git command may run before the scripts give up on it.
GIT_TIMEOUT_S = 300


def resolved(path: Path) -> Path:
    """`path` made absolute with symlinks resolved, or as given when that
    fails: a symlink loop raises RuntimeError before Python 3.13."""
    try:
        return path.resolve()
    except (OSError, RuntimeError):
        return path


def paths(repo: Path, *, timeout_s: float = GIT_TIMEOUT_S) -> Paths:
    """The config, state, log, and install-marker locations for a checkout."""
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--git-dir", "--git-common-dir"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="surrogateescape",
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as err:
        raise ScriptError(f"git rev-parse timed out after {timeout_s} s") from err
    if result.returncode != 0:
        raise ScriptError(f"not a git repository: {repo}")
    git_dir, common_dir = (resolved(repo / line) for line in result.stdout.splitlines())
    return paths_in(git_dir, common_dir)


def paths_in(git_dir: Path, common_dir: Path) -> Paths:
    """The same locations, from a worktree's git dir and the common dir; for
    a worktree whose directory is gone, where git cannot run."""
    state_dir = git_dir / TOOL_DIR
    return Paths(
        config=common_dir / TOOL_DIR / "config.json",
        state_dir=state_dir,
        state=state_dir / "state.json",
        log=state_dir / "server.log",
        install_marker=state_dir / "install-marker",
        lock=state_dir / "lock",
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


def _check_dev_command(value: object, label: str = "the dev command") -> str:
    """The dev command if it is a string with `{port}` in it; the one rule for a
    command given to `config set` and one read from a hand-edited config."""
    if not isinstance(value, str) or PORT_PLACEHOLDER not in value:
        raise ScriptError(
            f"{label} needs {PORT_PLACEHOLDER} where the port goes, "
            f"for example: node server.js --port {PORT_PLACEHOLDER}"
        )
    return value


def _check_start_timeout(value: object, label: str = "the start timeout") -> int:
    """The start timeout if it is a whole number of seconds, 1 or more."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ScriptError(f"{label} must be a whole number of seconds, 1 or more")
    return value


def set_config(
    where: Paths, *, command: str | None = None, timeout_s: int | None = None
) -> dict:
    """Save a dev command and/or a start timeout; refuse before writing anything."""
    if command is None and timeout_s is None:
        raise ScriptError("config set needs --cmd and/or --timeout")
    if command is not None:
        _check_dev_command(command)
    if timeout_s is not None:
        _check_start_timeout(timeout_s)
    with config_lock(where):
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
        with opener.open(url, timeout=HTTP_PROBE_TIMEOUT_S):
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
            timeout=PS_PROCESS_TIMEOUT_S,
            check=False,
            env={**os.environ, "LC_ALL": "C"},  # month and day names in English
        )
        started = time.strptime(result.stdout.strip(), "%a %b %d %H:%M:%S %Y")
        return int(time.mktime(started))
    except (OSError, ValueError, OverflowError, subprocess.TimeoutExpired):
        return None


def port_listener_groups(port: int) -> set[int] | None:
    """Process group ids of the processes this user can see listening on TCP
    `port`, from `lsof`; None when `lsof` is missing or fails. A listener owned
    by another user is invisible, so an empty set proves nothing."""
    try:
        result = subprocess.run(
            ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"],
            capture_output=True,
            text=True,
            timeout=PS_PROCESS_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode not in (0, 1) or (result.returncode == 1 and result.stderr):
        return None
    groups = set()
    for line in result.stdout.split():
        with contextlib.suppress(ValueError, OSError):
            groups.add(os.getpgid(int(line)))
    return groups


def process_stat(pid: int) -> str | None:
    """The `ps -o stat=` state letters of `pid` (`Z` first for a zombie), or None
    when there is no such process or `ps` cannot say."""
    try:
        result = subprocess.run(
            ["ps", "-o", "stat=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=PS_PROCESS_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() or None


def is_live_group_leader(
    pid: int,
    read_stat: Callable[[int], str | None] | None = None,
    has_live_members: Callable[[int], bool] | None = None,
) -> bool:
    """True when `pid` is a live process group leader, which is what `start`
    makes every server. A process that is not a leader is a stranger that reused
    the pid, and must never be signalled. A zombie is dead unless its group still
    holds live workers: where init does not reap orphans (a container), a killed
    server stays one, and its group id still reads as its pid. When `ps` cannot
    say, the leader counts as alive, so the state is kept rather than a live
    server forgotten."""
    try:
        reaped, _ = os.waitpid(pid, os.WNOHANG)  # reap our own exited child
    except ChildProcessError:
        pass  # not our child, or already reaped
    else:
        if reaped == pid:
            return False
    try:
        if os.getpgid(pid) != pid:
            return False
    except ProcessLookupError:
        return False
    stat = (read_stat or process_stat)(pid)
    if stat is None or not stat.startswith(ZOMBIE_STAT_PREFIX):
        return True
    # A dead leader whose workers still run is still a server to stop.
    return (has_live_members or _group_has_live_members)(pid)


def _group_has_live_members(pgid: int) -> bool:
    """True when a process other than a zombie is in group `pgid`. When `ps` cannot
    say, assume so: the caller then reports a failure instead of a success."""
    try:
        listing = subprocess.run(
            ["ps", "-A", "-o", "pgid=", "-o", "stat="],
            capture_output=True,
            text=True,
            timeout=PS_LISTING_TIMEOUT_S,
            check=False,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return True
    for line in listing.splitlines():
        fields = line.split()
        if (
            len(fields) == 2
            and fields[0] == str(pgid)
            and not fields[1].startswith(ZOMBIE_STAT_PREFIX)
        ):
            return True
    return False


def is_own_process_or_group(pid: int) -> bool:
    """True for this script's own process or process group: never a target."""
    return pid in (os.getpid(), os.getpgrp())


def kill_process_group(pid: int) -> None:
    """Stop every process in the group `pid` leads. Refuses this script's own
    process and group, whatever the caller believes the pid is.

    A group that is already gone is not an error. macOS answers EPERM, not ESRCH,
    for a group that holds only zombies, so EPERM is swallowed only when no live
    member remains; with one, nothing was signalled and the failure is reported."""
    if is_own_process_or_group(pid):
        raise ScriptError(
            f"refusing to signal {pid}: it is this script's own process or process group"
        )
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
        probe.bind((LOOPBACK_HOST, 0))
        return probe.getsockname()[1]


#: The longest an install may run; past it the package manager's whole
#: process group is killed, so a hung install cannot hold the worktree lock.
INSTALL_TIMEOUT_S = 10 * 60

#: The exit code `run_shell` reports for a command it stopped at its timeout.
TIMED_OUT_EXIT_CODE = 124

#: How long `run_shell` reads a killed command's last output: a process that
#: left its group can hold the pipe open for good.
DRAIN_AFTER_KILL_S = 5


def run_shell(
    command: str, cwd: Path, *, timeout_s: float = INSTALL_TIMEOUT_S
) -> tuple[int, str]:
    """Run a shell command to completion, or until `timeout_s`; return its exit
    code and combined output. The command runs in its own process group, so a
    timeout, or an interrupt of this script, ends every process it started."""
    process = subprocess.Popen(
        command,
        shell=True,  # the command comes from a lockfile table, never from user input
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        start_new_session=True,
    )
    try:
        output, _ = process.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        _kill_group_quietly(process.pid)
        try:
            output, _ = process.communicate(timeout=DRAIN_AFTER_KILL_S)
        except subprocess.TimeoutExpired as err:
            # a process outside the group still holds the pipe open
            output = err.output or ""
            if isinstance(output, bytes):
                output = output.decode(errors="replace")
            if process.stdout:
                process.stdout.close()
            process.wait()
        return TIMED_OUT_EXIT_CODE, f"{output}\ntimed out after {timeout_s} s\n"
    except BaseException:
        _kill_group_quietly(process.pid)
        process.wait()
        raise
    return process.returncode, output


def _kill_group_quietly(pgid: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pgid, signal.SIGKILL)


@dataclass(frozen=True)
class Runtime:
    """Everything `start` needs from the outside world, so tests can replace it."""

    http_get: Callable[[str], bool] = http_answers
    spawn: Callable[[str, Path, Path], Process] = spawn_process
    kill_group: Callable[[int], None] = kill_process_group
    pick_port: Callable[[], int] = pick_free_port
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    leader_alive: Callable[[int], bool] = is_live_group_leader
    start_time: Callable[[int], int | None] = process_start_epoch
    run_install: Callable[[str, Path], tuple[int, str]] = run_shell
    listener_groups: Callable[[int], set[int] | None] = port_listener_groups


def _read_start_timeout_s(config: dict) -> int:
    return _check_start_timeout(
        config.get("start_timeout_s", DEFAULT_START_TIMEOUT_S),
        "start_timeout_s in the config",
    )


#: A command that binds the loopback address through a host flag or `HOST=`;
#: the address elsewhere (`API=http://127.0.0.1:8000`) says nothing of the bind.
BINDS_LOOPBACK = re.compile(
    r"(?:(?<![\w-])HOST=|(?<!\S)--host(?:name)?[= ]|(?<!\S)-H[= ]?)"
    + re.escape(LOOPBACK_HOST)
    + r"(?![\d.])"
)


def _url_host(command: str) -> str:
    """The host for the reported URL: the loopback address when the command binds
    it, so the URL reaches the checked server even when another process holds the
    port on ::1; else `localhost`, since a configured command may bind either."""
    return LOOPBACK_HOST if BINDS_LOOPBACK.search(command) else "localhost"


def resolve_command(repo: Path, config: dict) -> str:
    """The saved command if there is one, else the detected one."""
    saved = config.get("dev_command")
    if saved is not None:
        return _check_dev_command(saved, "dev_command in the config")
    found = detect(DiskFiles(repo))
    if found.dev_command is None:
        raise NeedsCommand(
            f"no dev command known for this project ({found.reason}). Save one that "
            f"has {PORT_PLACEHOLDER} where the port goes, for example:\n"
            "  web_prototype_server.py config set --cmd "
            f'"node server.js --port {PORT_PLACEHOLDER}"'
        )
    return found.dev_command


def log_shows_lost_port_race(log_text: str, port: int) -> bool:
    """True when the log says `port`, the one this script chose, was taken. A bind
    failure on another port (Vite's HMR port, say) is no reason to retry. A line
    that names no port (Python's `Errno 98`, Node's `code: 'EADDRINUSE'`) is about
    the chosen port only when no bind failure in the log names another one."""
    saw_other_port_failure = False
    saw_unnamed_port_failure = False
    for line in log_text.splitlines():
        if not BIND_RACE.search(line):
            continue
        named = {int(found) for found in PORT_IN_LOG_LINE.findall(line)}
        if port in named:
            return True
        if named:
            saw_other_port_failure = True
        else:
            saw_unnamed_port_failure = True
    return saw_unnamed_port_failure and not saw_other_port_failure


def _read_log_tail(log: Path) -> str:
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return "(no server log)"
    return "\n".join(lines[-LOG_TAIL_LINES:])


class WaitOutcome(enum.Enum):
    """How waiting for the spawned server ended."""

    ANSWERED = "answered"
    EXITED = "exited"
    TIMED_OUT = "timed out"


def _wait_for_answer(
    proc: Process, url: str, port: int, timeout_s: int, rt: Runtime
) -> WaitOutcome:
    """Poll until the URL answers, the process exits, or the timeout passes.

    An answer counts at once when a listener on the port is in the spawned
    process group. Answers from a visible listener outside the group count only
    once the spawned process has outlived them for `FOREIGN_LISTENER_CONFIRM_S`:
    a server that lost the port to a stranger exits sooner. When `lsof` shows no
    listener (it is missing, or the listener is another user's), the answer
    counts only while the spawned process lives, and again after
    `ANSWER_CONFIRM_S`. Neither fallback is proof."""
    deadline = rt.clock() + timeout_s
    foreign_since = None
    while True:
        if proc.poll() is not None:
            return WaitOutcome.EXITED
        if rt.http_get(url):
            groups = rt.listener_groups(port)
            if groups and proc.pid in groups:
                return WaitOutcome.ANSWERED
            if groups:
                if foreign_since is None:
                    foreign_since = rt.clock()
                if rt.clock() - foreign_since >= FOREIGN_LISTENER_CONFIRM_S:
                    return WaitOutcome.ANSWERED
            else:
                rt.sleep(ANSWER_CONFIRM_S)
                if proc.poll() is not None:
                    return WaitOutcome.EXITED
                return WaitOutcome.ANSWERED
        if rt.clock() >= deadline:
            return WaitOutcome.TIMED_OUT
        rt.sleep(POLL_INTERVAL_S)


def _write_state(
    where: Paths,
    pid: int,
    port: int,
    url: str,
    command: str,
    start_epoch: int,
) -> None:
    state = {
        "pid": pid,
        "start_epoch": start_epoch,
        "port": port,
        "url": url,
        "command": command,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    _write_atomic(where.state, json.dumps(state, indent=2) + "\n")


def _peek_state(where: Paths) -> dict | None:
    """The recorded server, or None, changing nothing. None for a missing,
    unreadable, or malformed state file, and for one whose pid could not be a
    server's (0, 1, negative, above pid_t) or whose URL names a port above
    65535."""
    state = _load_state(where)
    pid = state.get("pid") if isinstance(state, dict) else None
    if (
        not isinstance(pid, int)
        or not LOWEST_SERVER_PID <= pid <= HIGHEST_PID
        or not isinstance(state.get("url"), str)
        or not STATE_URL.fullmatch(state["url"])
        or int(state["url"].rsplit(":", 1)[1]) > HIGHEST_PORT
    ):
        return None
    return state


def _load_state(where: Paths) -> object:
    try:
        return json.loads(where.state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_state(where: Paths) -> dict | None:
    """The recorded server, or None; a state file `_peek_state` rejects is
    discarded."""
    if not where.state.exists():
        return None
    state = _peek_state(where)
    if state is None:
        where.state.unlink(missing_ok=True)
    return state


class ServerStatus(enum.Enum):
    RUNNING = "running"
    NOT_RUNNING = "not running"
    UNRESPONSIVE = "unresponsive"  # the process lives but the URL does not answer
    PORT_TAKEN = "port taken"  # the process lives; another process answers the URL
    UNKNOWN = "unknown"  # a live leader whose start time `ps` cannot read now


class Identity(enum.Enum):
    """Whether the recorded pid is still the process `start` made."""

    OURS = "ours"
    NOT_OURS = "not ours"  # dead, or a different process that reused the pid
    UNKNOWN = "unknown"  # a live leader, but `ps` gave no start time to compare


def identify_server(state: dict, rt: Runtime) -> Identity:
    """OURS only for the process `start` recorded: a live group leader that is not
    this script's own group and still has the start time recorded with its pid.
    A stranger that reused the pid must never be signalled. State with no recorded
    start time is NOT_OURS without asking `ps` (`start` never records a server
    without one). When `ps` cannot read the start time of a live leader, the
    answer is UNKNOWN: the state is kept, not deleted with the server running."""
    pid = state["pid"]
    if is_own_process_or_group(pid) or not rt.leader_alive(pid):
        return Identity.NOT_OURS
    recorded = state.get("start_epoch")
    if isinstance(recorded, bool) or not isinstance(recorded, int):
        return Identity.NOT_OURS
    actual = rt.start_time(pid)
    if actual is None:
        return Identity.UNKNOWN
    if abs(actual - recorded) <= START_TIME_TOLERANCE_S:
        return Identity.OURS
    return Identity.NOT_OURS


class LiveGroup(NamedTuple):
    """The recorded server's process group while any of it may still run."""

    pgid: int
    leader_exited: bool  # only members of the group are left


def surviving_group(where: Paths, rt: Runtime) -> LiveGroup | None:
    """The recorded server's process group while it may still run, else None.
    Changes nothing, so a status check may call it. The leader counts while it
    may still be the process `start` made (ours, or `ps` cannot tell). Once the
    leader has exited, its group id cannot be reused while a member lives, so
    live members of a group whose recorded leader had a start time still
    count: `find` and `stop` forget such a server, but its workers run on."""
    state = _peek_state(where)
    if state is None:
        return None
    pid = state["pid"]
    if identify_server(state, rt) is not Identity.NOT_OURS:
        return LiveGroup(pid, leader_exited=False)
    recorded = state.get("start_epoch")
    if (
        isinstance(recorded, bool)
        or not isinstance(recorded, int)
        or _pid_exists(pid)
        or not _group_has_live_members(pid)
    ):
        return None
    return LiveGroup(pid, leader_exited=True)


def _pid_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def orphaned_group_advice(pgid: int) -> str:
    """What to tell a user whose recorded server's leader exited, leaving
    group `pgid`: nothing proves the group is the server's, so they check."""
    return (
        f"process group {pgid} still has live processes though the dev server "
        f"that led it exited; check with ps -A -o pid,pgid,command that they "
        f"are the dev server's, then end them with kill -- -{pgid}"
    )


def find_server(where: Paths, rt: Runtime) -> tuple[ServerStatus, dict | None]:
    """Confirm the recorded server is alive and answering. State left by a dead
    process is removed. State of a live process that does not answer is kept: only
    `stop` may signal it."""
    state = read_state(where)
    if state is None:
        return ServerStatus.NOT_RUNNING, None
    identity = identify_server(state, rt)
    if identity is Identity.UNKNOWN:
        return ServerStatus.UNKNOWN, state
    if identity is Identity.NOT_OURS:
        where.state.unlink(missing_ok=True)
        return ServerStatus.NOT_RUNNING, None
    if not rt.http_get(state["url"]):
        return ServerStatus.UNRESPONSIVE, state
    groups = (
        rt.listener_groups(state["port"])
        if state.get("listener_in_group") is True and "port" in state
        else None
    )
    if groups and state["pid"] not in groups:
        return ServerStatus.PORT_TAKEN, state
    return ServerStatus.RUNNING, state


def _unknown_identity_message(state: dict) -> str:
    return (
        f"cannot tell whether process {state['pid']} is the dev server: ps gave "
        "no start time for it. The state is kept; try again"
    )


class Locked(ScriptError):
    """Another run of this script holds the lock it needs."""


@contextlib.contextmanager
def _exclusive_lock(lock: Path, busy_message: str):
    """Hold `lock`, or raise `Locked` with `busy_message` at once. Makes the
    lock's own directory but never its parent, a git dir: a worktree removed
    after this run read its paths must not get its admin dir back."""
    try:
        lock.parent.mkdir(exist_ok=True)
    except FileNotFoundError as err:
        raise ScriptError(
            f"{lock.parent.parent} is gone; was the worktree removed?"
        ) from err
    with lock.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as err:
            raise Locked(busy_message) from err
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def worktree_lock(where: Paths):
    """Hold this worktree's lock, or raise `Locked` at once. Serialises start,
    stop, find, install, and the worktree script's remove, so two starts
    cannot each spawn a server and leave one untracked, a find cannot delete
    state a start has just written, and two installs cannot leave a marker
    that disagrees with the last result."""
    return _exclusive_lock(
        where.lock,
        "another start, stop, find, install, or remove is running in this worktree; "
        "wait for it to finish",
    )


def create_lock(where: Paths):
    """Hold the repository's create lock, or raise `Locked` at once, so two
    worktree creates never act on one branch or registration together."""
    return _exclusive_lock(
        where.config.parent / "create.lock",
        "another create is running in this repository; wait for it to finish",
    )


def config_lock(where: Paths):
    """Hold the shared config's lock, or raise `Locked` at once, so two
    `config set` runs cannot each read the old config and lose one change."""
    return _exclusive_lock(
        where.config.parent / "config.lock",
        "another config set is running in this repository; wait for it to finish",
    )


def find_command(repo: Path, rt: Runtime, out: TextIO) -> int:
    where = paths(repo)
    with worktree_lock(where):
        status, state = find_server(where, rt)
    if status is ServerStatus.RUNNING:
        print(state["url"], file=out)
        return EXIT_OK
    if status is ServerStatus.UNKNOWN:
        print(_unknown_identity_message(state), file=out)
    elif status is ServerStatus.UNRESPONSIVE:
        print(
            f"no server answering: process {state['pid']} is running but "
            f"{state['url']} does not respond; run stop to end it",
            file=out,
        )
    elif status is ServerStatus.PORT_TAKEN:
        print(
            f"no server answering: process {state['pid']} is running but another "
            f"process answers on port {state['port']}; run stop to end it",
            file=out,
        )
    else:
        print("no server running", file=out)
    return EXIT_FAILED


def stop_command(repo: Path, rt: Runtime, out: TextIO) -> int:
    where = paths(repo)
    with worktree_lock(where):
        state = read_state(where)
        if state is None:
            print("no server running", file=out)
            return EXIT_OK
        identity = identify_server(state, rt)
        if identity is Identity.UNKNOWN:
            raise ScriptError(_unknown_identity_message(state))
        if identity is Identity.OURS:
            rt.kill_group(state["pid"])
            print(f"stopped the dev server (process group {state['pid']})", file=out)
        else:
            print("no server running (cleared stale state)", file=out)
        where.state.unlink(missing_ok=True)
    return EXIT_OK


def _stop_and_forget(where: Paths, proc: Process, rt: Runtime) -> None:
    """Stop a spawned server that will not be reported, and forget it."""
    rt.kill_group(proc.pid)
    proc.wait()
    where.state.unlink(missing_ok=True)


def _record_listener_ownership(where: Paths, pid: int, port: int, rt: Runtime) -> None:
    """Note in the state whether the server's own group held the port when it was
    accepted. Only then can `find` call a listener outside the group a stranger;
    for a server whose listener is another process by design it is the server."""
    state = read_state(where)
    if state is not None:
        state["listener_in_group"] = pid in (rt.listener_groups(port) or set())
        _write_atomic(where.state, json.dumps(state, indent=2) + "\n")


def _spawn_and_record(
    where: Paths, repo: Path, rt: Runtime, command: str, port: int, url: str
) -> Process:
    """Spawn the server and record it. A failure between the two (a full disk,
    a signal) stops the server, so no running server is left without state. A
    server whose start time `ps` cannot read is stopped at once: a later process
    with its pid could not be told from it, and state without a start time would
    be taken for a stranger's."""
    proc = rt.spawn(command, repo, where.log)
    try:
        start_epoch = rt.start_time(proc.pid)
        if start_epoch is None:
            raise ScriptError(
                f"cannot read the start time of process {proc.pid} with ps, so "
                "a later process with the same pid could not be told from the "
                "server; stopped it"
            )
        _write_state(where, proc.pid, port, url, command, start_epoch)
    except BaseException:
        _stop_and_forget(where, proc, rt)
        raise
    return proc


def start_server(repo: Path, rt: Runtime, out: TextIO, err: TextIO) -> int:
    """Start the dev server on a port this script chooses; report its URL only once
    it answers. Retries once when the server loses the race for its port."""
    where = paths(repo)
    with worktree_lock(where):
        return _start_locked(where, repo, rt, out, err)


def _start_locked(
    where: Paths, repo: Path, rt: Runtime, out: TextIO, err: TextIO
) -> int:
    status, running = find_server(where, rt)
    if status is ServerStatus.RUNNING:
        print("the dev server is already running", file=out)
        print(running["url"], file=out, flush=True)
        return EXIT_OK
    if status is ServerStatus.UNKNOWN:
        raise ScriptError(_unknown_identity_message(running))
    if status in (ServerStatus.UNRESPONSIVE, ServerStatus.PORT_TAKEN):
        raise ScriptError(
            f"process {running['pid']} from an earlier start is still running but "
            "does not answer; run stop first"
        )
    config = load_config(where)
    command = resolve_command(repo, config)
    timeout_s = _read_start_timeout_s(config)
    for attempt in range(1, MAX_START_ATTEMPTS + 1):
        port = rt.pick_port()
        url = f"http://{_url_host(command)}:{port}"
        command_with_port = command.replace(PORT_PLACEHOLDER, str(port))
        proc = _spawn_and_record(where, repo, rt, command_with_port, port, url)
        print(
            f"waiting up to {timeout_s} s for the dev server on port {port}",
            file=out,
            flush=True,
        )
        outcome = _wait_for_answer(proc, url, port, timeout_s, rt)
        if outcome is WaitOutcome.ANSWERED:
            _record_listener_ownership(where, proc.pid, port, rt)
            print(url, file=out, flush=True)
            return EXIT_OK
        _stop_and_forget(where, proc, rt)
        retry = (
            outcome is WaitOutcome.EXITED
            and attempt < MAX_START_ATTEMPTS
            and log_shows_lost_port_race(_read_log_tail(where.log), port)
        )
        if not retry:
            _report_failed_start(where, outcome, proc, timeout_s, err)
            return EXIT_FAILED
    raise AssertionError("unreachable: the last attempt never retries")


def _report_failed_start(
    where: Paths, outcome: WaitOutcome, proc: Process, timeout_s: int, err: TextIO
) -> None:
    if outcome is WaitOutcome.TIMED_OUT:
        reason = f"did not answer within {timeout_s} s"
    else:
        reason = f"exited (code {proc.poll()}) before answering"
    print(f"the dev server {reason}. Last {LOG_TAIL_LINES} log lines:", file=err)
    print(_read_log_tail(where.log), file=err)


class InstallState(enum.Enum):
    """What the install marker file says about a worktree's dependencies."""

    INCOMPLETE = "incomplete"
    COMPLETE = "complete"


def _lockfile_fingerprint(repo: Path) -> str:
    """Which lockfile the project has and a hash of its bytes; `none` without one.
    A marker records it, so a lockfile added or changed after an install makes
    the install incomplete again."""
    files = DiskFiles(repo)
    for lockfile, _command in INSTALL_BY_LOCKFILE:
        if files.exists(lockfile):
            try:
                digest = hashlib.sha256((repo / lockfile).read_bytes()).hexdigest()
            except OSError:
                digest = "unreadable"
            return f"{lockfile}:{digest}"
    return "none"


def install_state(where: Paths, repo: Path) -> InstallState | None:
    """The marker's state, or None when install never ran. A `complete` marker
    for another lockfile, or other lockfile contents, reads as incomplete."""
    try:
        lines = where.install_marker.read_text(encoding="utf-8").split()
        state = InstallState(lines[0])
    except (OSError, ValueError, IndexError):
        return None
    if state is InstallState.COMPLETE and lines[1:] != [_lockfile_fingerprint(repo)]:
        return InstallState.INCOMPLETE
    return state


def _set_install_state(where: Paths, repo: Path, state: InstallState) -> None:
    _write_atomic(
        where.install_marker, f"{state.value}\n{_lockfile_fingerprint(repo)}\n"
    )


#: What `install --status` prints when install never ran in this worktree.
INSTALL_NOT_RUN = "not run"


def install_status_command(repo: Path, out: TextIO) -> int:
    """Print the install marker's state: complete, incomplete, or not run."""
    state = install_state(paths(repo), repo)
    print(state.value if state else INSTALL_NOT_RUN, file=out)
    return EXIT_OK


def install_dependencies(repo: Path, rt: Runtime, out: TextIO, err: TextIO) -> int:
    """Install with the lockfile's package manager. The marker reads `incomplete`
    while an install runs and `complete` after one that exited 0, or at once when
    no lockfile exists (there is nothing to install)."""
    where = paths(repo)
    with worktree_lock(where):
        return _install_locked(where, repo, rt, out, err)


def _install_locked(
    where: Paths, repo: Path, rt: Runtime, out: TextIO, err: TextIO
) -> int:
    command = detect(DiskFiles(repo)).install_command
    if command is None:
        _set_install_state(where, repo, InstallState.COMPLETE)
        print("nothing to install: no lockfile found", file=out)
        return EXIT_OK
    _set_install_state(where, repo, InstallState.INCOMPLETE)
    print(f"installing dependencies: {command}", file=out, flush=True)
    code, output = rt.run_install(command, repo)
    if code != 0:
        print(
            f"install failed with exit code {code}. "
            f"Last {LOG_TAIL_LINES} output lines:",
            file=err,
        )
        print("\n".join(output.splitlines()[-LOG_TAIL_LINES:]), file=err)
        return EXIT_FAILED
    _set_install_state(where, repo, InstallState.COMPLETE)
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
    install_cmd.add_argument(
        "--status",
        action="store_true",
        help="print the install marker (complete, incomplete, or not run) instead",
    )
    return parser


def _run(args: argparse.Namespace, runtime: Runtime) -> int:
    repo = resolved(args.repo or Path.cwd())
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
    if args.command == "install" and args.status:
        return install_status_command(repo, sys.stdout)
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
