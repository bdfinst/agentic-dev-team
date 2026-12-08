"""Contract: /issues-from-assessment accepts --workflow <name> and templates
BOTH filesystem paths AND tracker-label strings so a workflow run doesn't
leak another workflow's name into operator-visible tags on
GitHub/GitLab/ADO/Jira.

Plan: plans/test-improve-orchestrator.md — Slice 11 (Step 11.1 + 11.4).

Note (issue #674 port): the bats original asserted a --workflow default of
`test-modernize`, retired by #566's consolidation of /test-modernize +
/test-upgrade into /test-improve. The assertion below tracks the current
shipped default (`test-improve`) — same invariant, current name.

Ported from tests/skills/issues_from_assessment_workflow_param_tests.bats
(issue #674).
"""

from __future__ import annotations

import re
from pathlib import Path

from skill_doc_helpers import (
    PLUGIN_ROOT,
    frontmatter_fields,
    grep,
    option_flags,
    parse_arguments_section,
)

SKILL = PLUGIN_ROOT / "skills" / "issues-from-assessment" / "SKILL.md"
COV_BASELINE = PLUGIN_ROOT / "skills" / "coverage-baseline" / "SKILL.md"
COV_DELTA = PLUGIN_ROOT / "skills" / "coverage-delta" / "SKILL.md"


def _text() -> str:
    return SKILL.read_text()


def _parse_arguments_section() -> str:
    return parse_arguments_section(_text())


def _assert_default_workflow_skill_exists(skill_md: Path) -> None:
    """The skill's `--workflow` bullet gives a default that names a skill."""
    arguments = parse_arguments_section(skill_md.read_text())
    default = re.search(r"Defaults to `([a-z-]+)`", arguments)
    assert default, f"{skill_md} documents no --workflow default"
    assert (PLUGIN_ROOT / "skills" / default.group(1) / "SKILL.md").is_file()


# --- Step 11.1: --workflow surface -------------------------------------------


def test_skill_parse_arguments_and_argument_hint_list_the_same_option_flags():
    hinted = option_flags(frontmatter_fields(_text())["argument-hint"])
    assert "--workflow" in hinted
    assert hinted == option_flags(_parse_arguments_section())


def test_skill_parse_arguments_documents_the_workflow_default_value():
    assert grep(
        r"default.*test-improve|Defaults to.*test-improve",
        _parse_arguments_section(),
        ignore_case=True,
    )


def test_argument_hint_frontmatter_names_workflow():
    assert grep(r"^argument-hint:.*--workflow", _text())


# --- Step 11.1: filesystem paths templated on <workflow> ---------------------


def test_skill_memory_paths_use_workflow_template():
    assert grep(r"\.claude/memory/<workflow>/", _text())


def test_skill_plan_paths_use_workflow_template():
    assert grep(r"\.claude/plans/<workflow>/", _text())


# --- Step 11.1: tracker-label strings templated on <workflow> ----------------
# The Design Critic finding: operator-visible labels must not leak a
# hardcoded workflow name. Every literal workflow name inside --label /
# System.Tags= / labels[] must be replaced with <workflow>.


def test_skill_label_strings_use_workflow_template_no_literal_test_modernize():
    # Look for --label lines and reject any that hard-code test-modernize.
    lines = [ln for ln in _text().splitlines() if grep(r"--label", ln)]
    assert lines
    assert not any(grep(r"--label[^\n]*test-modernize", ln) for ln in lines)


def test_skill_system_tags_strings_use_workflow_template_no_literal_test_modernize():
    lines = [ln for ln in _text().splitlines() if grep(r"System\.Tags=", ln)]
    assert lines
    assert not any(grep(r"System\.Tags=[^\n]*test-modernize", ln) for ln in lines)


def test_skill_label_snippet_references_workflow():
    assert grep(r"--label[^\n]*<workflow>", _text())


def test_skill_system_tags_snippet_references_workflow():
    assert grep(r"System\.Tags=[^\n]*<workflow>", _text())


# --- Step 11.1: test-improve example ------------------------------------------


def test_skill_default_workflow_names_an_existing_skill():
    _assert_default_workflow_skill_exists(SKILL)


# --- Step 11.4: coverage-baseline + coverage-delta name test-improve ---------


def test_coverage_baseline_default_workflow_names_an_existing_skill():
    _assert_default_workflow_skill_exists(COV_BASELINE)


def test_coverage_delta_default_workflow_names_an_existing_skill():
    _assert_default_workflow_skill_exists(COV_DELTA)
