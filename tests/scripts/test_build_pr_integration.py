"""Pins build/pr SKILL.md wiring to progress_guardian.py: the script exists,
accepts the flag the pr skill passes it, and the skills do not dispatch the
progress-guardian agent.

Ported from tests/scripts/build_pr_integration_tests.bats (issue #676).
"""

from __future__ import annotations

import re
import subprocess
import sys

from _repo_root import REPO_ROOT

PROGRESS_GUARDIAN = (
    REPO_ROOT / "plugins" / "dev-team" / "scripts" / "progress_guardian.py"
)
BUILD_SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "build" / "SKILL.md"
PR_SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "pr" / "SKILL.md"


def _dispatches(skill_text: str, agent_id: str) -> list[str]:
    """Dispatch phrasings of ``agent_id`` in the skill text, negated ones excluded."""
    flat = re.sub(r"\s+", " ", skill_text)
    ident = re.escape(agent_id)
    pattern = re.compile(
        rf"(?:Agent:|subagent_type:)\s*`?{ident}(?![\w-])"
        rf"|\bdispatch(?:es|ing)?\s+(?:the\s+)?`?{ident}(?![\w-])"
    )
    return [
        m.group(0)
        for m in pattern.finditer(flat)
        if not re.search(r"\b(?:not|never)\b\W*$", flat[: m.start()])
    ]


def test_build_skill_references_progress_guardian_py() -> None:
    assert "scripts/progress_guardian.py" in BUILD_SKILL.read_text()
    assert PROGRESS_GUARDIAN.is_file()


# contract-pin: command: progress-guardian agent the Agent tool dispatches; this skill must not
def test_build_skill_does_not_dispatch_progress_guardian_agent() -> None:
    assert not _dispatches(BUILD_SKILL.read_text(), "progress-guardian")


def test_pr_skill_references_progress_guardian_py_pre_pr() -> None:
    # The skill's command line may quote the script path
    # (`"${CLAUDE_PLUGIN_ROOT}/scripts/progress_guardian.py" --pre-pr ...`);
    # quoting doesn't change which command runs, so match on the script name.
    command_lines = [
        line
        for line in PR_SKILL.read_text().splitlines()
        if "scripts/progress_guardian.py" in line
    ]
    flags = {flag for line in command_lines for flag in re.findall(r"--[a-z-]+", line)}
    assert "--pre-pr" in flags
    help_text = subprocess.run(
        [sys.executable, str(PROGRESS_GUARDIAN), "--help"],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout
    # The usage line (up to the first blank line) lists only the real options.
    accepted = set(re.findall(r"--[a-z-]+", help_text.split("\n\n")[0]))
    assert flags <= accepted


# contract-pin: command: progress-guardian agent the Agent tool dispatches; this skill must not
def test_pr_skill_does_not_dispatch_progress_guardian_agent() -> None:
    assert not _dispatches(PR_SKILL.read_text(), "progress-guardian")
