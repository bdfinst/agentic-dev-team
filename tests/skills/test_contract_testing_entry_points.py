"""Entry points that route a user or a workflow to `/contract-testing`:
the cd-test-architecture next steps, the coverage-delta snapshot field,
the test-improve Story flow, and the virtual-service knowledge table."""

from __future__ import annotations

import re

import pytest
from skill_doc_helpers import (
    PLUGIN_ROOT,
    all_fenced_blocks,
    fenced_blocks,
    frontmatter_fields,
    section,
    table_rows,
)

SKILLS = PLUGIN_ROOT / "skills"
CD_ARCH_SKILL = SKILLS / "cd-test-architecture" / "SKILL.md"
COVERAGE_DELTA_SKILL = SKILLS / "coverage-delta" / "SKILL.md"
TEST_IMPROVE_DIR = SKILLS / "test-improve"
TEST_IMPROVE_SKILL = TEST_IMPROVE_DIR / "SKILL.md"
PHASE_4 = TEST_IMPROVE_DIR / "references" / "phase-4-plan-fixes.md"
PHASE_5 = TEST_IMPROVE_DIR / "references" / "phase-5-improve.md"
CONTRACT_RESULTS = ["passed", "not-run", "draft-only", "blocked", "failed"]

CONTRACT_COMMAND = re.compile(r"`(/contract-testing [^`]*)`")


def _text(path) -> str:
    return path.read_text(encoding="utf-8")


# --- cd-test-architecture: next steps -------------------------------------


def next_step_bullets(skill_text: str) -> list[str]:
    """The bullets under `### Next steps` in the report template block."""
    for block in all_fenced_blocks(skill_text):
        if "### Next steps" not in block:
            continue
        after = block.split("### Next steps", 1)[1]
        body = after.split("## Provenance", 1)[0]
        return [
            line.removeprefix("- ").strip()
            for line in body.splitlines()
            if line.startswith("- ")
        ]
    raise AssertionError("no report template block holds a `### Next steps` heading")


def contract_bullet(skill_text: str) -> str:
    matching = [b for b in next_step_bullets(skill_text) if "/contract-testing" in b]
    assert len(matching) == 1, f"expected one contract next step, got {matching}"
    return matching[0]


def contract_step_problems(skill_text: str) -> list[str]:
    """What is wrong with the contract next step; empty when it is right."""
    bullet = contract_bullet(skill_text)
    condition, _, action = bullet.partition("→")
    problems = []
    if "Contract" not in condition or "Provider-side contract" not in condition:
        problems.append("condition does not name both contract gap types")
    if "CD-fitness gaps" not in condition:
        problems.append("condition does not cite the CD-fitness gaps table")
    command = CONTRACT_COMMAND.search(action)
    if command is None:
        problems.append("action holds no /contract-testing command")
    elif command.group(1) != '/contract-testing "<target>" --component "<component>"':
        problems.append(f"command is {command.group(1)!r}")
    if "the user runs" not in action:
        problems.append("action does not say the user runs it")
    return problems


def runs_outside_next_steps(skill_text: str) -> list[str]:
    """Lines of the skill that name /contract-testing, other than the
    next-step bullet."""
    bullet = contract_bullet(skill_text)
    return [
        line
        for line in skill_text.splitlines()
        if "/contract-testing" in line and line.removeprefix("- ").strip() != bullet
    ]


# contract-pin: command: the next step hands the user the contract-testing command
def test_contract_gap_next_step_names_the_command_for_the_user():
    assert contract_step_problems(_text(CD_ARCH_SKILL)) == []


def test_next_step_check_fails_when_the_component_flag_is_dropped():
    text = _text(CD_ARCH_SKILL).replace(' --component "<component>"`', "`")
    assert contract_step_problems(text) == [
        "command is '/contract-testing \"<target>\"'"
    ]


def test_next_step_check_fails_when_the_skill_runs_the_command_itself():
    text = _text(CD_ARCH_SKILL).replace("the user runs ", "run ")
    assert contract_step_problems(text) == ["action does not say the user runs it"]


def test_no_step_of_the_assessment_runs_contract_testing():
    assert runs_outside_next_steps(_text(CD_ARCH_SKILL)) == []


def test_step_check_fails_when_a_step_names_the_skill():
    text = _text(CD_ARCH_SKILL).replace(
        "### 5. Produce a migration path\n",
        "### 5. Produce a migration path\n\nRun /contract-testing here.\n",
    )
    assert runs_outside_next_steps(text) == ["Run /contract-testing here."]


def test_gap_table_type_line_lists_both_contract_types():
    block = section(
        _text(CD_ARCH_SKILL), r"^### CD-fitness gaps", boundary_pattern=r"^### Provider"
    )
    assert "`Contract`" in block and "`Provider-side contract`" in block


# --- coverage-delta: story kind -------------------------------------------


def snapshot_fields(skill_text: str) -> list[str]:
    """Field names of the snapshot block: the json block that holds
    `line_pct`. The block has placeholders, so it is read for keys, not
    parsed as JSON."""
    for block in fenced_blocks(skill_text, "json"):
        if '"line_pct"' in block:
            return re.findall(r'^\s*"(\w+)":', block, re.MULTILINE)
    raise AssertionError("no json block holds the snapshot's line_pct field")


# contract-pin: schema-field: the snapshot block carries story_kind
def test_snapshot_block_has_a_story_kind_field():
    assert "story_kind" in snapshot_fields(_text(COVERAGE_DELTA_SKILL))


def test_snapshot_field_check_fails_when_the_field_is_removed():
    text = _text(COVERAGE_DELTA_SKILL).replace(
        '  "story_kind": "<name-or-null>",\n', ""
    )
    assert "story_kind" not in snapshot_fields(text)


# contract-pin: frontmatter: the argument hint lists --story-kind
def test_argument_hint_lists_story_kind():
    hint = frontmatter_fields(_text(COVERAGE_DELTA_SKILL))["argument-hint"]
    assert "--story-kind <name>" in hint


def test_arguments_section_documents_story_kind():
    arguments = section(
        _text(COVERAGE_DELTA_SKILL),
        r"^## Parse Arguments",
        boundary_pattern=r"^## Steps",
    )
    assert any(
        line.startswith("- `--story-kind <name>`") for line in arguments.splitlines()
    )


# --- test-improve: contract Stories ----------------------------------------


def delegated_skills(skill_text: str) -> set[str]:
    """The slash commands in the orchestrator constraint that lists the
    skills each phase delegates to."""
    constraint = section(
        skill_text,
        r"^1\. \*\*Delegate every phase",
        boundary_pattern=r"^2\. ",
    )
    return set(re.findall(r"`(/[\w-]+)`", constraint))


def contract_story_rows(phase_5_text: str) -> dict[str, str]:
    """The Contract Stories table as `{case: action}`."""
    block = section(
        phase_5_text, r"^#### Contract Stories", boundary_pattern=r"^#### Pending"
    )
    return {
        row["Case"].strip(): row["Action or Story state"] for row in table_rows(block)
    }


def phase_4_contract_fields(phase_4_text: str) -> set[str]:
    paragraph = next(
        p for p in phase_4_text.split("\n\n") if p.startswith("**Contract Stories.**")
    )
    return set(re.findall(r"`([a-z]+: [^`]+)`", paragraph))


def test_contract_testing_is_a_delegated_skill():
    assert "/contract-testing" in delegated_skills(_text(TEST_IMPROVE_SKILL))


def test_delegated_skills_check_fails_when_the_skill_is_removed():
    text = _text(TEST_IMPROVE_SKILL).replace(
        "/apply-fixes`,\n   `/contract-testing`", "/apply-fixes`"
    )
    assert "/contract-testing" not in delegated_skills(text)


def test_phase_4_writes_a_contract_story_with_its_kind_and_component():
    assert {"kind: contract", "component: <component>"} <= phase_4_contract_fields(
        _text(PHASE_4)
    )


def test_phase_4_names_the_skill_in_the_contract_story_paragraph():
    paragraph = next(
        p for p in _text(PHASE_4).split("\n\n") if p.startswith("**Contract Stories.**")
    )
    assert "`/contract-testing`" in paragraph


# contract-pin: command: Phase 5 runs the skill with the component and --yes
def test_phase_5_command_replaces_build_and_passes_the_component_and_yes():
    command = contract_story_rows(_text(PHASE_5))["Command"]
    assert command == (
        '`/contract-testing "<repo-path>" --component "<component>" --yes`'
    )


def test_phase_5_commit_owner_is_phase_5_not_the_skill():
    action = contract_story_rows(_text(PHASE_5))["Commit owner"]
    assert action.startswith("Phase 5 commits")
    assert "skill never commits" in action


# contract-pin: command: the coverage delta of a contract Story passes the story kind
def test_phase_5_coverage_delta_passes_story_kind_and_no_story_files():
    action = contract_story_rows(_text(PHASE_5))["Coverage delta"]
    assert "--story-kind contract" in action
    assert "--story-files" in action and "no `--story-files`" in action


@pytest.mark.parametrize("result", CONTRACT_RESULTS)
def test_phase_5_maps_every_result_value_to_a_story_state(result):
    action = contract_story_rows(_text(PHASE_5))[f"Result `{result}`"]
    if result == "passed":
        assert action == "Story done"
    else:
        assert action.startswith(
            f"Story blocked, reason `contract-testing-result: {result}`"
        )


def test_the_result_mapping_covers_exactly_the_skills_result_values():
    skill_results = re.findall(
        r"contract-testing-result: <([a-z|-]+)>",
        _text(SKILLS / "contract-testing" / "SKILL.md"),
    )
    assert skill_results and set(skill_results[0].split("|")) == set(CONTRACT_RESULTS)


def test_phase_5_sends_a_production_change_to_refactor_required():
    action = contract_story_rows(_text(PHASE_5))["Needs a production change"]
    assert action.startswith("`REFACTOR_REQUIRED`")
    assert "no production file is changed" in action


def test_phase_5_keeps_baseline_coverage_delta_and_review_for_a_contract_story():
    action = contract_story_rows(_text(PHASE_5))["Baseline, coverage delta, review"]
    assert action.startswith("still run")
