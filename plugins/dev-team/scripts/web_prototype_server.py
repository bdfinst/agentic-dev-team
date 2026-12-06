#!/usr/bin/env python3
"""Dev-server helper for the /web-prototype skill.

The skill, not the framework, chooses the port: this script picks a free port,
passes it in the framework's own form, waits for an HTTP answer, and only then
reports the URL. POSIX only; Windows exits non-zero with "not supported yet".

Usage:
    web_prototype_server.py detect  [--repo DIR]

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

EXIT_OK = 0
EXIT_FAILED = 1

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


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="web_prototype_server.py", description=__doc__
    )
    commands = parser.add_subparsers(dest="command", required=True)
    detect_cmd = commands.add_parser(
        "detect", help="print the detected commands as JSON"
    )
    detect_cmd.add_argument("--repo", type=Path, default=None)
    return parser


def main(argv: Sequence[str] | None = None, *, platform: str | None = None) -> int:
    if (platform or sys.platform).startswith("win"):
        print("web-prototype server: Windows is not supported yet", file=sys.stderr)
        return EXIT_FAILED
    args = _build_parser().parse_args(argv)
    repo = (args.repo or Path.cwd()).resolve()
    found = detect(DiskFiles(repo))
    print(json.dumps({**asdict(found), "needs_command": found.needs_command}))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
