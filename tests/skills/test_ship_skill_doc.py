"""Doc-shape contract for the /ship skill: the script-backed single-issue
resume guard, its verdict table, the iteration-journal-gate identifier, and
the Step 6 PR hand-off. `/ship` takes one issue; there is no batch mode.
"""

from __future__ import annotations

import re

from skill_doc_helpers import PLUGIN_ROOT, collapsed, grep, section

SKILL = PLUGIN_ROOT / "skills" / "ship" / "SKILL.md"


def _text() -> str:
    return SKILL.read_text()


def _resume_guard_section() -> str:
    return section(
        _text(),
        r"^#### 1a\. Resume guard",
        boundary_pattern=r"^#### 1b\.",
    )


def _iteration_journal_gate_section() -> str:
    return section(
        _text(),
        r"^## Iteration journal gate",
        boundary_pattern=r"^## ",
    )


def test_ship_has_no_batch_mode():
    text = _text()
    assert not grep(r"--issues", text)
    assert not grep(r"batch-blocked|partial-batch", text)


def test_iteration_journal_gate_issue_identifier_names_resume_guard():
    section_text = collapsed(_iteration_journal_gate_section())
    assert grep(
        r"the same identifier the Step 1a resume guard resolves",
        section_text,
    )


# --- Resume guard is script-backed (#2213) ------------------------------------

_VERDICTS = ("shipped", "monitor", "resume", "first-run", "probe-failed")


def _plugin_scripts(text: str) -> list[str]:
    return re.findall(r"\$\{?CLAUDE_PLUGIN_ROOT\}?/(scripts/[\w.-]+\.py)", text)


def test_resume_guard_runs_a_script_that_exists():
    scripts = _plugin_scripts(_resume_guard_section())
    assert "scripts/ship_resume_guard.py" in scripts
    assert [path for path in scripts if not (PLUGIN_ROOT / path).is_file()] == []


def test_resume_guard_action_table_names_every_verdict():
    body = _resume_guard_section()
    missing = [v for v in _VERDICTS if f"`{v}`" not in body]
    assert not missing, missing


# contract-pin: command: safety gate in /ship Step 1a; the resume verdict comes from the guard script, never off conversation memory, and the user confirms through AskUserQuestion
def test_resume_guard_table_keeps_safety_actions():
    body = collapsed(_resume_guard_section())
    assert "AskUserQuestion" in body
    assert "never off conversation memory" in body.replace("**never** off", "never off")


def test_review_phase_runs_a_gate_script_that_exists():
    body = section(_text(), r"^### 5\. Review", boundary_pattern=r"^### 6\.")
    scripts = _plugin_scripts(body)
    assert "scripts/ship_review_gate.py" in scripts
    assert [path for path in scripts if not (PLUGIN_ROOT / path).is_file()] == []
