"""Structural invariants for the security-assessment plugin's /upgrade
command. The plugin ships its own /upgrade (parallel to dev-team's) so
users with only the security plugin installed have an in-session update
path.

Ported from tests/commands/security_upgrade_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import json
import re

import pytest

from _repo_root import REPO_ROOT

PLUGIN_DIR = REPO_ROOT / "plugins" / "security-assessment"
UPGRADE = PLUGIN_DIR / "commands" / "upgrade.md"
MANIFEST = PLUGIN_DIR / ".claude-plugin" / "plugin.json"


@pytest.fixture(scope="module")
def text() -> str:
    return UPGRADE.read_text(encoding="utf-8")


def test_ships_upgrade_md_command() -> None:
    assert UPGRADE.is_file()


def test_upgrade_frontmatter_declares_name_and_user_invocable(text: str) -> None:
    # YAML frontmatter is between the first two '---' lines.
    lines = text.splitlines()
    fence_indices = [i for i, line in enumerate(lines) if line == "---"]
    assert len(fence_indices) >= 2
    frontmatter = "\n".join(lines[fence_indices[0] + 1 : fence_indices[1]])
    assert re.search(r"^name:\s*upgrade$", frontmatter, re.MULTILINE)
    assert re.search(r"^user-invocable:\s*true$", frontmatter, re.MULTILINE)


def test_upgrade_targets_correct_plugin_id(text: str) -> None:
    # The detection block's PLUGIN constant must be this plugin's manifest name.
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    match = re.search(r'PLUGIN\s*=\s*"([^"]+)"', text)
    assert match is not None, "upgrade.md lost its PLUGIN constant"
    assert match.group(1) == manifest["name"]


# contract-pin: command: claude plugin update --scope {scope} security-assessment@{marketplace}
def test_upgrade_uses_scope_on_plugin_update(text: str) -> None:
    # Same scope-detection contract as dev-team's /upgrade — must not let
    # the CLI default to user-scope against a project-scope install.
    assert re.search(
        r"claude plugin update --scope \{scope\} security-assessment@\{marketplace\}",
        text,
    )


# contract-pin: command: consent prompt guarding the auto-update enable block of /upgrade
def test_upgrade_asks_before_enabling_auto_update(text: str) -> None:
    prompt = text.find("Would you like to enable auto-update")
    gate = text.find("**Enable block** (run only if the user consents)")
    assert prompt != -1, "upgrade.md lost the auto-update consent prompt"
    assert gate != -1, "upgrade.md lost the consent gate on the enable block"
    assert prompt < gate


# contract-pin: command: claude plugin install --scope {scope} dev-team@{marketplace}
def test_upgrade_surfaces_companion_dependency_check(text: str) -> None:
    # If dev-team isn't installed, the user should be told.
    assert re.search(
        r"(dev-team@.* is not installed|"
        r"claude plugin install --scope \{scope\} dev-team@\{marketplace\})",
        text,
    )


def test_upgrade_registered_in_claude_md_dispatch_table() -> None:
    claude_md = (PLUGIN_DIR / "CLAUDE.md").read_text(encoding="utf-8")
    commands = {p.stem for p in (PLUGIN_DIR / "commands").glob("*.md")}
    registered = set(re.findall(r"^\| `/([\w-]+)", claude_md, re.MULTILINE))
    assert "upgrade" in commands
    assert "upgrade" in registered
    assert commands <= registered
    count = re.search(r"\*\*Commands\*\* \((\d+)\)", claude_md)
    assert count is not None, "CLAUDE.md lost its **Commands** (N) count"
    assert int(count.group(1)) == len(commands)


def test_upgrade_documented_in_readme() -> None:
    readme = (PLUGIN_DIR / "README.md").read_text(encoding="utf-8")
    commands = {p.stem for p in (PLUGIN_DIR / "commands").glob("*.md")}
    listed = set(re.findall(r"^\| `/([\w-]+)", readme, re.MULTILINE))
    assert "upgrade" in listed
    assert commands <= listed
