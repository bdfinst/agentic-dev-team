#!/usr/bin/env python3
"""Install the REST contract-testing tools at the pins in tool-stacks.md.

The parity tests of the contract-testing skill run the real spectral, oasdiff,
schemathesis and prism. They skip on a developer machine that lacks a tool and
fail when `CI` is set, so a CI job installs the tools first. The pins come from
the `node` section of `references/tool-stacks.md`, the one place that holds
them, so a pin bump needs no second edit here.

    install_rest_contract_tools.py            install every tool
    install_rest_contract_tools.py --print    print the commands, run nothing
    install_rest_contract_tools.py --check    fail when a tool is not on PATH

Stdlib only. Dev tooling for this repo, not shipped with the plugin."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STACKS = REPO / "plugins/dev-team/skills/contract-testing/references/tool-stacks.md"
SECTION = "node"

# Tool name in tool-stacks -> (executable it provides, install command given
# its pin). Each command installs one tool globally or on the user PATH.
INSTALLERS = {
    "spectral": (
        "spectral",
        lambda pin: ["npm", "install", "--global", f"@stoplight/spectral-cli@{pin}"],
    ),
    "prism": (
        "prism",
        lambda pin: ["npm", "install", "--global", f"@stoplight/prism-cli@{pin}"],
    ),
    "schemathesis": (
        "schemathesis",
        lambda pin: ["pipx", "install", f"schemathesis=={pin}"],
    ),
    "oasdiff": (
        "oasdiff",
        lambda pin: ["go", "install", f"github.com/oasdiff/oasdiff@v{pin}"],
    ),
}


def suggested_pins(text: str, section: str = SECTION) -> dict[str, str]:
    """Tool -> pin for each `suggested` row of the section."""
    pins: dict[str, str] = {}
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line[3:].strip() == section
            continue
        if not inside or not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 4 or cells[2] != "suggested":
            continue
        pins.setdefault(cells[1], cells[3])
    return pins


def plan(stacks: Path = STACKS) -> list[tuple[str, list[str]]]:
    """(executable, install command) for each tool, or raise ValueError."""
    pins = suggested_pins(stacks.read_text(encoding="utf-8"))
    missing = [tool for tool in INSTALLERS if tool not in pins]
    if missing:
        raise ValueError(
            f"{stacks.name} section {SECTION!r} has no suggested row for: "
            + ", ".join(missing)
        )
    return [
        (INSTALLERS[tool][0], INSTALLERS[tool][1](pins[tool])) for tool in INSTALLERS
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--print", dest="show", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--stacks", type=Path, default=STACKS)
    args = parser.parse_args(argv)
    try:
        steps = plan(args.stacks)
    except (OSError, ValueError) as error:
        print(f"install_rest_contract_tools: {error}", file=sys.stderr)
        return 1
    if args.show:
        for _, command in steps:
            print(" ".join(command))
        return 0
    if args.check:
        absent = [exe for exe, _ in steps if shutil.which(exe) is None]
        for exe in absent:
            print(f"install_rest_contract_tools: {exe} is not on PATH", file=sys.stderr)
        return 1 if absent else 0
    for _, command in steps:
        print("+ " + " ".join(command), flush=True)
        result = subprocess.run(command, check=False)
        if result.returncode != 0:
            return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
