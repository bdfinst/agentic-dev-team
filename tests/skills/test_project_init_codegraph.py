"""Doc-inspection tests for the state-aware CodeGraph step (Step 4c) in
/project-init. The command is an LLM-interpreted markdown spec; the only
stable test surface is the literal strings the spec must contain. Each test
pins one specific string the implementer must preserve.

CodeGraph's install/init state machine originally lived in
/init-dev-team's Step 2.5 and was migrated to /project-init's Step 4c
(issue #846), replacing the old "commit .mcp.json to share with the team"
behavior with a personal/user-scope MCP registration instead. This file was
ported and retargeted from
tests/commands/test_init_dev_team_codegraph.py accordingly.
"""

from __future__ import annotations

import pytest

from _repo_root import REPO_ROOT

CMD = REPO_ROOT / "plugins" / "dev-team" / "skills" / "project-init" / "SKILL.md"


@pytest.fixture(scope="module")
def text() -> str:
    return CMD.read_text(encoding="utf-8")


# contract-pin: command: command -v codegraph the skill runs to classify the installed state
def test_state_classifier_installed_detection_documented(text: str) -> None:
    assert "command -v codegraph" in text


# contract-pin: command: directory test on .codegraph the skill runs to classify the initialized state
def test_state_classifier_initialized_detection_documented(text: str) -> None:
    assert '[ -d "${PWD}/.codegraph" ]' in text


# ---------------------------------------------------------------------------
# Install prompt branch (installed=false, initialized=false)
# ---------------------------------------------------------------------------


# contract-pin: command: consent gate, CodeGraph install is asked as y/N and defaults to No
def test_install_prompt_text_present(text: str) -> None:
    assert "Install CodeGraph for code intelligence? (y/N)" in text


# contract-pin: command: manual-install URL the skill prints when npm install fails
def test_install_accept_url_present(text: str) -> None:
    # Kept as the non-fatal manual-install hint when npm install fails.
    assert "https://github.com/colbymchenry/codegraph#installation" in text


# contract-pin: command: npm install -g @colbymchenry/codegraph the skill runs after install consent
def test_install_runs_npm_package(text: str) -> None:
    # #1134: accepting installs the CLI keylessly rather than only printing a URL.
    assert "npm install -g @colbymchenry/codegraph" in text


# ---------------------------------------------------------------------------
# Init prompt branch (installed=true, initialized=false)
# ---------------------------------------------------------------------------


# contract-pin: command: consent gate, CodeGraph init is asked as y/N and defaults to No
def test_init_prompt_text_present(text: str) -> None:
    assert (
        "CodeGraph is installed but not initialized in this project. "
        "Initialize now? (y/N)" in text
    )


# contract-pin: command: codegraph init . the skill runs after init consent
def test_init_run_command_documented(text: str) -> None:
    # #1134: non-interactive init targeting the repo dir (no -i flag).
    assert "codegraph init ." in text


# contract-pin: command: the skill never runs the interactive codegraph init -i
def test_init_run_command_is_non_interactive(text: str) -> None:
    # The interactive `-i` form must not reappear anywhere in the spec.
    assert "codegraph init -i" not in text


# contract-pin: command: announcement the skill prints before running codegraph init .
def test_init_run_announcement_present(text: str) -> None:
    assert "Running 'codegraph init .' in this project..." in text


# contract-pin: command: claude mcp add codegraph -- codegraph serve --mcp the skill runs to register the MCP server
def test_mcp_registration_command_documented(text: str) -> None:
    assert "claude mcp add codegraph -- codegraph serve --mcp" in text


# ---------------------------------------------------------------------------
# MCP registration (personal, user-scope; the spec never commits .mcp.json).
# ---------------------------------------------------------------------------


# contract-pin: command: safety rule, never write .mcp.json or commit anything under .codegraph/
def test_mcp_registration_is_not_committed(text: str) -> None:
    flat = " ".join(text.split())
    assert "Do not attempt to write `.mcp.json` in the project root" in flat
    assert "`git add`/`git commit` for anything under `.codegraph/`" in flat


# contract-pin: path: .claude/init-state.json the skill tells the user to edit in their project to re-prompt
def test_decline_install_skip_note_text(text: str) -> None:
    assert (
        "CodeGraph: previously declined install (remove the codegraph key "
        "from .claude/init-state.json to re-prompt)" in text
    )


# contract-pin: path: .claude/init-state.json the skill tells the user to edit in their project to re-prompt
def test_decline_init_skip_note_text(text: str) -> None:
    assert (
        "CodeGraph: previously declined init (remove the codegraph key "
        "from .claude/init-state.json to re-prompt)" in text
    )


# contract-pin: schema-field: codegraph key install_accepted that project-init writes to and reads from .claude/init-state.json
def test_state_keys_install_accepted_documented(text: str) -> None:
    assert "install_accepted" in text


# contract-pin: schema-field: codegraph key install_declined that project-init writes to and reads from .claude/init-state.json
def test_state_keys_install_declined_documented(text: str) -> None:
    assert "install_declined" in text


# contract-pin: schema-field: codegraph key init_accepted that project-init writes to and reads from .claude/init-state.json
def test_state_keys_init_accepted_documented(text: str) -> None:
    assert "init_accepted" in text


# contract-pin: schema-field: codegraph key init_declined that project-init writes to and reads from .claude/init-state.json
def test_state_keys_init_declined_documented(text: str) -> None:
    assert "init_declined" in text
