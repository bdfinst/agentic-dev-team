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
from _agent_text_helpers import has_sentence_with_all, required_section, sentences

from _repo_root import REPO_ROOT

PLUGIN_ROOT = REPO_ROOT / "plugins" / "dev-team"
sys.path.insert(0, str(PLUGIN_ROOT / "skills" / "refine-spec" / "scripts"))

import finding_schema  # type: ignore[import-not-found]
import panel_roster  # type: ignore[import-not-found]
from compose_prompt import MODE_MARKER  # type: ignore[import-not-found]

# The four required plan critics, each of which documents a spec mode.
ACCEPTANCE_CRITIC = "plan-review-acceptance"
STRATEGIC_CRITIC = "plan-review-strategic"
DESIGN_CRITIC = "plan-review-design"
UX_CRITIC = "plan-review-ux"
REQUIRED_CRITICS = (ACCEPTANCE_CRITIC, STRATEGIC_CRITIC, DESIGN_CRITIC, UX_CRITIC)
# Every agent that documents the `## Spec mode` section: the required critics
# and the conditional `security-engineer`.
SPEC_MODE_AGENTS = (*REQUIRED_CRITICS, panel_roster.SECURITY_PANELIST)

SECTION_HEADING = "## Spec mode"
RUBRIC_REF = "${CLAUDE_PLUGIN_ROOT}/knowledge/spec-review-rubric.md"
WHOLE_FILE_TOKEN = "Whole-file load:"
PLAN_ONLY_SCRIPT = "plan_falsifiers.py"
WRITE_VERBS = (
    "Write",
    "Save",
    "Persist",
    "Record",
    "Create",
    "Generate",
    "Produce",
    "Emit",
)
# A bullet that forbids the write is exempt.
NEGATED_WRITE_PREFIX = "Create no "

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


@pytest.mark.parametrize("agent", REQUIRED_CRITICS)
def test_section_overrides_the_plan_mode_output_rules(agent: str) -> None:
    assert has_sentence_with_all(
        _section(agent), "overrides", "output format", "severity rules", "verdict rules"
    )


def test_acceptance_section_also_overrides_the_plan_only_gherkin_scope() -> None:
    assert has_sentence_with_all(
        _section(ACCEPTANCE_CRITIC), "overrides", "plan-only Gherkin scope"
    )


def test_acceptance_section_applies_bdd_scenario_quality_to_gherkin_in_any_input() -> (
    None
):
    assert has_sentence_with_all(
        _section(ACCEPTANCE_CRITIC),
        "BDD Scenario Quality checks apply to Gherkin in any input",
        ".feature",
    )


def test_acceptance_section_raises_no_falsifier_blocker() -> None:
    assert has_sentence_with_all(
        _section(ACCEPTANCE_CRITIC), "No Falsifier blocker", "spec mode"
    )


def _agent_checks(agent: str) -> set[str]:
    """The `### <name>` check headings of the agent's plan-mode review."""
    return set(re.findall(r"^### (.+)$", _outside_section(agent), re.MULTILINE))


_APPLY_SENTENCE = re.compile(r"^(?:Otherwise )?apply\b", re.IGNORECASE)


def _applies(agent: str, check: str) -> bool:
    """Whether a sentence of the section starts with 'Apply' and names `check`."""
    return any(
        _APPLY_SENTENCE.match(sentence.removeprefix("- ")) and f'"{check}"' in sentence
        for sentence in sentences(_section(agent))
    )


def test_strategic_section_skips_the_slice_boundary_and_step_count_checks() -> None:
    assert has_sentence_with_all(
        _section(STRATEGIC_CRITIC), "Skip", "slice-boundary", "step-count"
    )


@pytest.mark.parametrize(
    "check", ["Problem-Solution Fit", "Scope Assessment", "Risk Assessment"]
)
def test_strategic_section_applies_each_check_the_agent_defines(check: str) -> None:
    assert _applies(STRATEGIC_CRITIC, check), check
    assert check in _agent_checks(STRATEGIC_CRITIC), check


def test_strategic_section_reports_unrelated_features_as_scope_violations() -> None:
    assert has_sentence_with_all(
        _section(STRATEGIC_CRITIC), "unrelated features", "`scope-violation`"
    )


@pytest.mark.parametrize("check", ["Architectural Consistency", "Dependency Direction"])
def test_design_section_applies_each_check_the_agent_defines(check: str) -> None:
    assert _applies(DESIGN_CRITIC, check), check
    assert check in _agent_checks(DESIGN_CRITIC), check


@pytest.mark.parametrize(
    "check", ["Abstraction Quality", "Structural Risks", "Testability"]
)
def test_design_section_skips_each_plan_only_check_the_agent_defines(
    check: str,
) -> None:
    assert has_sentence_with_all(_section(DESIGN_CRITIC), "Skip", f'"{check}"'), check
    assert check in _agent_checks(DESIGN_CRITIC), check


@pytest.mark.parametrize(
    "agent",
    [STRATEGIC_CRITIC, DESIGN_CRITIC, UX_CRITIC, panel_roster.SECURITY_PANELIST],
)
def test_categories_a_section_names_are_rubric_categories(agent: str) -> None:
    named = re.findall(r"\b(?:as|or|and) an? `([a-z-]+)`", _section(agent))

    assert named
    assert set(named) <= set(finding_schema.CATEGORIES)


def test_design_section_cites_conflicts_with_an_input_and_a_repo_citation() -> None:
    section = _section(DESIGN_CRITIC)

    assert has_sentence_with_all(
        section,
        "conflict",
        "input source",
        "repo citation",
        "(`path`, `line`, `quote`)",
    )
    assert 'See "Repo citations" in the rubric' in section


# contract-pin: anchor: ### Repo citations heading of spec-review-rubric.md named by the design section
def test_rubric_has_the_repo_citations_heading_the_design_section_names() -> None:
    rubric = (PLUGIN_ROOT / "knowledge" / "spec-review-rubric.md").read_text(
        encoding="utf-8"
    )

    assert re.search(r"^### Repo citations$", rubric, re.MULTILINE)


def test_design_section_compares_the_spec_with_code_adrs_and_patterns() -> None:
    assert has_sentence_with_all(
        _section(DESIGN_CRITIC), "Compare the spec", "code", "ADRs", "patterns"
    )


def test_ux_section_returns_the_skip_envelope_for_a_spec_with_no_surface() -> None:
    assert has_sentence_with_all(
        _section(UX_CRITIC),
        "When the spec has no user-facing surface, return the rubric's skip envelope",
        "`skipped` set to `true`",
        "`reason` set to `no user-facing surface`",
    )


def test_ux_section_overrides_the_plan_mode_scope_skip_reply() -> None:
    assert has_sentence_with_all(_section(UX_CRITIC), "overrides", '"Scope" skip reply')


def test_security_section_overrides_the_output_discipline_and_output_format() -> None:
    assert has_sentence_with_all(
        _section(panel_roster.SECURITY_PANELIST),
        "overrides",
        "output discipline",
        "output format",
        "write threat models to files",
        "summary sentence",
    )


# contract-pin: anchor: ## Output discipline heading the spec-mode security override targets
def test_security_output_discipline_the_section_overrides_still_exists() -> None:
    outside = _outside_section(panel_roster.SECURITY_PANELIST)

    assert "## Output discipline" in outside
    assert "Write threat models, assessments, and remediation plans to files" in outside
    assert "End-of-turn:" in outside


def test_security_section_returns_one_json_object_and_creates_no_file() -> None:
    section = _section(panel_roster.SECURITY_PANELIST)

    assert has_sentence_with_all(section, "one JSON object", "nothing else")
    assert has_sentence_with_all(section, "Create no report", "threat-model")


def test_security_section_applies_the_security_checks_to_the_spec() -> None:
    assert has_sentence_with_all(
        _section(panel_roster.SECURITY_PANELIST),
        "authentication",
        "authorization",
        "data handling",
        "secrets",
        "external integrations",
    )


def test_required_critics_are_the_roster_required_panelists() -> None:
    assert set(REQUIRED_CRITICS) == set(panel_roster.REQUIRED_PANELISTS)


def test_ux_section_gives_examples_of_a_user_facing_surface() -> None:
    assert has_sentence_with_all(
        _section(UX_CRITIC),
        "user-facing surface",
        "screen",
        "command's output",
        "API response",
        "error message",
    )


@pytest.mark.parametrize(
    "check", ["User Journey Completeness", "Error Experience", "Accessibility"]
)
def test_ux_section_applies_each_check_the_agent_defines(check: str) -> None:
    assert _applies(UX_CRITIC, check), check
    assert check in _agent_checks(UX_CRITIC), check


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
    assert not [
        b
        for b in bullets
        if b[2:].startswith(WRITE_VERBS) and not b[2:].startswith(NEGATED_WRITE_PREFIX)
    ]
