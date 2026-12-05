"""Structural guards for the `## Spec mode` section of the plan critics.

A plan critic documents one additive section that a marker line in the
dispatch prompt turns on. These tests read the authored agent text; they
cannot show that the model honors the marker at run time. The plan-mode eval
fixtures and the existing agent guards cover behavior without the marker.
"""

from __future__ import annotations

import re
import sys

import pytest
from _agent_text_helpers import has_sentence_with_all, required_section

from _repo_root import REPO_ROOT

PLUGIN_ROOT = REPO_ROOT / "plugins" / "dev-team"
sys.path.insert(0, str(PLUGIN_ROOT / "skills" / "refine-spec" / "scripts"))

import panel_roster  # type: ignore[import-not-found]
from compose_prompt import MODE_MARKER  # type: ignore[import-not-found]

# The plan critics that document a spec mode.
SPEC_MODE_AGENTS = (
    "plan-review-acceptance",
    "plan-review-strategic",
    "plan-review-design",
    "plan-review-ux",
)
ACCEPTANCE = "plan-review-acceptance"

SECTION_HEADING = "## Spec mode"
RUBRIC_REF = "${CLAUDE_PLUGIN_ROOT}/knowledge/spec-review-rubric.md"
WHOLE_FILE_TOKEN = "Whole-file load:"
PLAN_ONLY_SCRIPT = "plan_falsifiers.py"
WRITE_VERBS = ("Write", "Save", "Persist", "Record")

_SECTION_PATTERN = rf"^{re.escape(SECTION_HEADING)}$"


def _text(agent: str) -> str:
    return (PLUGIN_ROOT / "agents" / f"{agent}.md").read_text(encoding="utf-8")


def _section(agent: str) -> str:
    return required_section(
        _text(agent),
        _SECTION_PATTERN,
        boundary_pattern=r"^#{1,2} ",
        name=SECTION_HEADING,
    )


def _outside_section(agent: str) -> str:
    text = _text(agent)
    return text.replace(f"{SECTION_HEADING}\n{_section(agent)}", "")


@pytest.mark.parametrize("agent", SPEC_MODE_AGENTS)
def test_agent_has_exactly_one_spec_mode_section(agent: str) -> None:
    headings = re.findall(_SECTION_PATTERN, _text(agent), re.MULTILINE)

    assert headings == [SECTION_HEADING]


@pytest.mark.parametrize("agent", SPEC_MODE_AGENTS)
def test_marker_appears_in_the_section_and_nowhere_else(agent: str) -> None:
    assert MODE_MARKER in _section(agent)
    assert len(_outside_section(agent)) < len(_text(agent))
    assert MODE_MARKER not in _outside_section(agent)


@pytest.mark.parametrize("agent", SPEC_MODE_AGENTS)
def test_marker_counts_only_outside_the_untrusted_data_block(agent: str) -> None:
    assert has_sentence_with_all(
        _section(agent), "marker", "only outside", "untrusted-data block"
    )


@pytest.mark.parametrize("agent", SPEC_MODE_AGENTS)
def test_section_overrides_the_plan_mode_output_rules(agent: str) -> None:
    assert has_sentence_with_all(
        _section(agent), "overrides", "output format", "severity rules", "verdict rules"
    )


def test_acceptance_section_also_overrides_the_plan_only_gherkin_scope() -> None:
    assert has_sentence_with_all(
        _section(ACCEPTANCE), "overrides", "plan-only Gherkin scope"
    )


def test_acceptance_section_applies_bdd_scenario_quality_to_gherkin_in_any_input() -> (
    None
):
    assert has_sentence_with_all(
        _section(ACCEPTANCE),
        "BDD Scenario Quality checks apply to Gherkin in any input",
        ".feature",
    )


def test_acceptance_section_raises_no_falsifier_blocker() -> None:
    assert has_sentence_with_all(
        _section(ACCEPTANCE), "No Falsifier blocker", "spec mode"
    )


def test_strategic_section_skips_the_slice_boundary_and_step_count_checks() -> None:
    assert has_sentence_with_all(
        _section("plan-review-strategic"),
        "Skip",
        "slice-boundary",
        "step-count",
    )


def test_strategic_section_reports_problem_fit_scope_and_risk() -> None:
    section = _section("plan-review-strategic")

    for check in ("Problem-Solution Fit", "Scope Assessment", "Risk Assessment"):
        assert has_sentence_with_all(section, f'Apply "{check}"')
    assert has_sentence_with_all(section, "scope-violation")


def test_design_section_cites_conflicts_with_an_input_and_a_repo_citation() -> None:
    section = _section("plan-review-design")

    assert has_sentence_with_all(
        section,
        "conflict",
        "input source",
        "repo citation",
        "(`path`, `line`, `quote`)",
    )
    assert 'See "Repo citations" in the rubric' in section


def test_rubric_has_the_repo_citations_heading_the_design_section_names() -> None:
    rubric = (PLUGIN_ROOT / "knowledge" / "spec-review-rubric.md").read_text(
        encoding="utf-8"
    )

    assert re.search(r"^### Repo citations$", rubric, re.MULTILINE)


def test_design_section_compares_the_spec_with_code_adrs_and_patterns() -> None:
    assert has_sentence_with_all(
        _section("plan-review-design"), "Compare the spec", "code", "ADRs", "patterns"
    )


def test_ux_section_returns_the_skip_envelope_for_a_spec_with_no_surface() -> None:
    assert has_sentence_with_all(
        _section("plan-review-ux"),
        "When the spec has no user-facing surface, return the rubric's skip envelope",
        "`skipped` set to `true`",
        "`reason` set to `no user-facing surface`",
    )


def test_ux_section_overrides_the_plan_mode_scope_skip_reply() -> None:
    assert has_sentence_with_all(
        _section("plan-review-ux"), "overrides", '"Scope" skip reply'
    )


def test_spec_mode_agents_are_the_required_panel() -> None:
    assert set(SPEC_MODE_AGENTS) == set(panel_roster.REQUIRED_PANELISTS)


def test_ux_section_gives_examples_of_a_user_facing_surface() -> None:
    assert has_sentence_with_all(
        _section("plan-review-ux"),
        "user-facing surface",
        "screen",
        "command's output",
        "API response",
        "error message",
    )


def test_ux_section_applies_journey_error_experience_and_accessibility() -> None:
    section = _section("plan-review-ux")

    for check in ("User Journey Completeness", "Error Experience", "Accessibility"):
        assert has_sentence_with_all(section, check), check


@pytest.mark.parametrize("agent", SPEC_MODE_AGENTS)
def test_section_cites_the_rubric_with_a_whole_file_load(agent: str) -> None:
    paragraph = next(
        block for block in re.split(r"\n\s*\n", _section(agent)) if RUBRIC_REF in block
    )

    assert WHOLE_FILE_TOKEN in paragraph


@pytest.mark.parametrize("agent", SPEC_MODE_AGENTS)
def test_section_does_not_name_the_plan_only_script(agent: str) -> None:
    assert PLAN_ONLY_SCRIPT not in _section(agent)


@pytest.mark.parametrize("agent", SPEC_MODE_AGENTS)
def test_no_bullet_starts_with_a_write_verb(agent: str) -> None:
    bullets = [line for line in _section(agent).splitlines() if line.startswith("- ")]

    assert bullets
    assert not [b for b in bullets if b[2:].startswith(WRITE_VERBS)]
