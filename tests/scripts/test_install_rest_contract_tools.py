"""install_rest_contract_tools.py installs each REST contract tool at its pin.

The pins live in the `node` section of tool-stacks.md. The script reads the Pin
column, and these tests read the Install column of the same row, so a pin that
differs between the two columns fails here as well."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "install_rest_contract_tools.py"
STACKS = REPO / "plugins/dev-team/skills/contract-testing/references/tool-stacks.md"
# The version an Install cell ends with, by the tool the row names.
INSTALL_VERSION = {
    "spectral": r"spectral-cli@([\d.]+)`",
    "prism": r"prism-cli@([\d.]+)`",
    "schemathesis": r"schemathesis==([\d.]+)`",
    "oasdiff": r"oasdiff@v([\d.]+)`",
}


def run(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        env=env,
    )


def node_install_cell(tool: str) -> str:
    section = STACKS.read_text(encoding="utf-8").split("\n## node\n")[1]
    section = section.split("\n## ")[0]
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) > 4 and cells[1] == tool and cells[2] == "suggested":
            return cells[4]
    raise AssertionError(f"no suggested {tool} row in the node section")


@pytest.mark.parametrize("tool", sorted(INSTALL_VERSION))
def test_each_install_command_uses_the_version_of_the_install_cell(tool):
    printed = run("--print").stdout
    command = next(line for line in printed.splitlines() if tool in line)
    expected = re.search(INSTALL_VERSION[tool], node_install_cell(tool))
    assert expected is not None, node_install_cell(tool)
    assert expected.group(1) in command.replace("@v", "@").replace("==", "@")


def test_a_stacks_file_without_a_tool_row_fails_naming_the_tool(tmp_path):
    text = STACKS.read_text(encoding="utf-8")
    broken = "\n".join(
        line for line in text.splitlines() if "| oasdiff | suggested |" not in line
    )
    stacks = tmp_path / "tool-stacks.md"
    stacks.write_text(broken, encoding="utf-8")
    result = run("--print", "--stacks", str(stacks))
    assert result.returncode == 1
    assert "oasdiff" in result.stderr


def test_check_fails_for_each_missing_tool_and_passes_when_all_are_present(tmp_path):
    env = {"PATH": str(tmp_path)}
    missing = run("--check", env=env)
    assert missing.returncode == 1
    for tool in INSTALL_VERSION:
        assert f"{tool} is not on PATH" in missing.stderr
    for tool in INSTALL_VERSION:
        binary = tmp_path / tool
        binary.write_text("#!/bin/sh\n", encoding="utf-8")
        binary.chmod(0o755)
    assert run("--check", env=env).returncode == 0
