"""Guards for `project-init/SKILL.md`'s Repowise install: the `--yes` consent
gate (Repowise writes to the tracked `.claude/CLAUDE.md`, so its install is
skipped rather than auto-confirmed, and the skip records no durable decline),
and the section header and `.mcp.json` write the skill names.
"""

from __future__ import annotations

from skill_doc_helpers import PLUGIN_ROOT, collapsed, section_outside_code

PROJECT_INIT = (PLUGIN_ROOT / "skills" / "project-init" / "SKILL.md").read_text(
    encoding="utf-8"
)


def _install_steps_step_2() -> str:
    """Bound to Step 2's own paragraph (index + .mcp.json + CLAUDE.md write
    awareness) — not the whole Repowise sub-section."""
    return section_outside_code(
        PROJECT_INIT,
        r"^2\. Index keyless",
        boundary_pattern=r"^3\. ",
        include_start_line=True,
    )


def _yes_semantics_conservative_repowise_bullet() -> str:
    """Bound to just the Conservative bucket's `Step 4c Repowise` bullet —
    not the whole `--yes` semantics section — so a match can't be satisfied
    by the sibling *Graphify* bullet instead."""
    return section_outside_code(
        PROJECT_INIT,
        r"^- \*\*Step 4c Repowise",
        boundary_pattern=r"^- \*\*Step 1 zero/ambiguous stack",
        include_start_line=True,
    )


# contract-pin: command: consent gate, the Repowise install is skipped under --yes and records no durable decline
def test_yes_semantics_note_why_repowise_moved_to_the_conservative_bucket():
    # Repowise writes to the tracked CLAUDE.md the same as Graphify does, so
    # under `--yes` it is skipped rather than auto-confirmed. Assert on the
    # skip-note itself, not on "Repowise"/"CLAUDE.md" alone, which also appear
    # in nearby prose.
    text = collapsed(_yes_semantics_conservative_repowise_bullet())
    assert "Repowise: skipped under --yes" in text
    assert "not** record a durable decline" in text


# contract-pin: anchor: ## Codebase Intelligence section header, detected by claude_md_guard.py
def test_repowise_claude_md_write_names_the_codebase_intelligence_section_in_step_2():
    assert "Codebase Intelligence" in collapsed(_install_steps_step_2())


# contract-pin: anchor: ## Codebase Intelligence section header, detected by claude_md_guard.py
def test_repowise_prompt_bullet_uses_the_full_section_header():
    # Step 4c's confirmation prompt and Step 2 must name the same section
    # header, so an operator who greps for it after the run finds it.
    prompt_bullet = section_outside_code(
        PROJECT_INIT,
        r"^    - Repowise   — local keyless index",
        boundary_pattern=r"^  ```",
    )
    assert "Codebase Intelligence for <project> (Repowise)" in collapsed(prompt_bullet)


# contract-pin: anchor: ## Codebase Intelligence section header, detected by claude_md_guard.py
def test_step_6_summary_reports_the_claude_md_write():
    step_6 = section_outside_code(
        PROJECT_INIT, r"^### Step 6: Summary", boundary_pattern=r"^## "
    )
    assert "Codebase Intelligence for <project> (Repowise)" in collapsed(step_6)


# contract-pin: path: .mcp.json in the user's project, which the Repowise install writes
def test_repowise_step_2_still_notes_the_mcp_json_write():
    assert ".mcp.json" in collapsed(_install_steps_step_2())
