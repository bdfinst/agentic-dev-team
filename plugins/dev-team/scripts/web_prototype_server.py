#!/usr/bin/env python3
"""Dev-server helper for the /web-prototype skill.

The skill, not the framework, chooses the port: this script picks a free port,
passes it in the framework's own form, waits for an HTTP answer, and only then
reports the URL. POSIX only; Windows exits non-zero with "not supported yet".

Usage:
    web_prototype_server.py detect [--repo DIR]
    web_prototype_server.py config set [--cmd COMMAND] [--timeout SECONDS] [--repo DIR]

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

EXIT_OK = 0
EXIT_FAILED = 1

PORT_PLACEHOLDER = "{port}"

#: Directory name under a git dir for everything the script writes.
TOOL_DIR = "web-prototype"

#: npm scripts that start a dev server, in the order the skill prefers them.
SCRIPT_PRECEDENCE = ("dev:prototype", "dev", "start")

#: Script body -> how the framework takes a port. Each row is
#: (body pattern, environment prefix, arguments after `npm run <script> --`).
#: A body that only builds (`vite build`, `react-scripts build`) must not match.
PORT_FORMS = (
    (re.compile(r"\bvite\b(?!\s+build\b)"), "", "--port {port} --strictPort"),
    (re.compile(r"\bnext\s+dev\b"), "", "-p {port}"),
    (re.compile(r"\bng\s+serve\b"), "", "--port {port}"),
    (re.compile(r"\breact-scripts\s+start\b"), "PORT={port} ", ""),
)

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
    return parser


def _run(args: argparse.Namespace) -> int:
    repo = (args.repo or Path.cwd()).resolve()
    if args.command == "detect":
        found = detect(DiskFiles(repo))
        print(json.dumps({**asdict(found), "needs_command": found.needs_command}))
        return EXIT_OK
    set_config(paths(repo), command=args.cmd, timeout_s=args.timeout)
    print("saved")
    return EXIT_OK


def main(argv: Sequence[str] | None = None, *, platform: str | None = None) -> int:
    if (platform or sys.platform).startswith("win"):
        print("web-prototype server: Windows is not supported yet", file=sys.stderr)
        return EXIT_FAILED
    args = _build_parser().parse_args(argv)
    try:
        return _run(args)
    except ScriptError as err:
        print(f"web-prototype server: {err}", file=sys.stderr)
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
