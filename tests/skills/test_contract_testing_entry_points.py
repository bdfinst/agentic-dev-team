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
KNOWLEDGE = PLUGIN_ROOT / "knowledge"
VIRTUAL_SERVICES = KNOWLEDGE / "virtual-service-libraries.md"
CD_ARCH_KNOWLEDGE = KNOWLEDGE / "cd-test-architecture.md"
MICROSERVICE_TESTING = KNOWLEDGE / "microservice-testing.md"
TEST_DESIGN_ADVISOR = SKILLS / "test-design-advisor" / "SKILL.md"
CONTRACT_REFERENCES = SKILLS / "contract-testing" / "references"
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


# contract-pin: schema-field: the gap types that the contract next step cites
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


# contract-pin: command: Phase 5 runs the skill with the component and --yes
def test_phase_5_command_replaces_build_and_passes_the_component_and_yes():
    command = contract_story_rows(_text(PHASE_5))["Command"]
    assert command == (
        '`/contract-testing "<repo-path>" --component "<component>" --yes`'
    )


# contract-pin: command: the coverage delta of a contract Story passes the story kind
def test_phase_5_coverage_delta_passes_story_kind_and_no_story_files():
    action = contract_story_rows(_text(PHASE_5))["Coverage delta"]
    assert "--story-kind contract" in action
    assert "--story-files" in action and "no `--story-files`" in action


@pytest.mark.parametrize(
    ("result", "story_state"),
    [
        ("passed", "Story done"),
        ("not-run", "Story blocked, reason `contract-testing-result: not-run`"),
        ("draft-only", "Story blocked, reason `contract-testing-result: draft-only`"),
        ("blocked", "Story blocked, reason `contract-testing-result: blocked`"),
        ("failed", "Story blocked, reason `contract-testing-result: failed`"),
    ],
)
def test_phase_5_maps_every_result_value_to_a_story_state(result, story_state):
    action = contract_story_rows(_text(PHASE_5))[f"Result `{result}`"]
    assert action.split(", plus ")[0] == story_state


def test_the_result_mapping_covers_exactly_the_skills_result_values():
    skill_results = re.findall(
        r"contract-testing-result: <([a-z|-]+)>",
        _text(SKILLS / "contract-testing" / "SKILL.md"),
    )
    assert skill_results and set(skill_results[0].split("|")) == set(CONTRACT_RESULTS)


# contract-pin: schema-field: the Story state that a needed production change gives
def test_phase_5_sends_a_production_change_to_refactor_required():
    action = contract_story_rows(_text(PHASE_5))["Needs a production change"]
    assert action.startswith("`REFACTOR_REQUIRED`")


# --- knowledge: the ephemeral Microcks mock ---------------------------------


def virtual_service_rows(text: str) -> list[dict[str, str]]:
    return table_rows(section(text, r"^## Catalog", boundary_pattern=r"^## "))


def microcks_gate(text: str) -> str:
    rows = [r for r in virtual_service_rows(text) if "Microcks" in r["Library"]]
    assert len(rows) == 1, f"expected one Microcks row, got {rows}"
    return rows[0]["Gate"]


# contract-pin: anchor: the catalog's Microcks row is gate-eligible
def test_virtual_service_table_has_a_microcks_row_gated_pre_merge():
    assert microcks_gate(_text(VIRTUAL_SERVICES)) == "pre-merge"


def test_microcks_gate_check_fails_when_the_cell_changes():
    text = _text(VIRTUAL_SERVICES).replace(
        "GraphQL | pre-merge |", "GraphQL | out-of-band |"
    )
    assert microcks_gate(text) == "out-of-band"


def test_every_catalog_row_has_a_gate_value():
    assert all(r["Gate"] for r in virtual_service_rows(_text(VIRTUAL_SERVICES)))


# How far from "Microcks" a qualifier may sit and still describe the mock.
_QUALIFIER_REACH = 40


def gate_eligible_double_problems(text: str) -> list[str]:
    """What is missing from the doubles that the pre-merge gate rule
    admits; empty when the ephemeral, pinned Microcks mock is named
    there. The doubles sit in the out-of-band bullet, as the exception
    to it."""
    bullet = next(
        (
            line
            for line in text.splitlines()
            if line.startswith("- **Out-of-band / scheduled, always**")
        ),
        None,
    )
    if bullet is None:
        return ["out-of-band bullet not found"]
    if "pre-merge-gate-eligible" not in bullet:
        return ["bullet does not state the doubles are gate-eligible"]
    gate_clause = bullet.split("pre-merge-gate-eligible", 1)[0]
    at = gate_clause.find("Microcks")
    if at < 0:
        return ["Microcks is not among the gate-eligible doubles"] + [
            f"the Microcks mock is not {word}" for word in ("ephemeral", "pinned")
        ]
    # The qualifiers sit beside the name, so a word elsewhere in the clause
    # does not count.
    beside = gate_clause[max(0, at - _QUALIFIER_REACH) : at + _QUALIFIER_REACH]
    return [
        f"the Microcks mock is not {word}"
        for word in ("ephemeral", "pinned")
        if word not in beside
    ]


# contract-pin: anchor: the gate rule admits the ephemeral, pinned Microcks mock
def test_cd_test_architecture_lists_microcks_among_gate_eligible_doubles():
    assert gate_eligible_double_problems(_text(CD_ARCH_KNOWLEDGE)) == []


def test_cd_test_architecture_microcks_check_fails_when_the_bullet_is_missing():
    original = _text(CD_ARCH_KNOWLEDGE)
    text = original.replace("- **Out-of-band / scheduled, always**", "- **Other**")
    assert text != original
    assert gate_eligible_double_problems(text) == ["out-of-band bullet not found"]


def test_cd_test_architecture_microcks_check_fails_when_a_qualifier_sits_far_away():
    original = _text(CD_ARCH_KNOWLEDGE)
    text = original.replace(
        "an ephemeral, pinned Microcks mock",
        "a Microcks mock" + " " * 60 + "ephemeral pinned",
    )
    assert text != original
    assert gate_eligible_double_problems(text) == [
        "the Microcks mock is not ephemeral",
        "the Microcks mock is not pinned",
    ]


def test_cd_test_architecture_microcks_check_fails_when_microcks_is_removed():
    original = _text(CD_ARCH_KNOWLEDGE)
    text = original.replace(
        " or an ephemeral, pinned Microcks mock served from the contract artifact (`/contract-testing`)",
        "",
    )
    assert text != original
    assert gate_eligible_double_problems(text) == [
        "Microcks is not among the gate-eligible doubles",
        "the Microcks mock is not ephemeral",
        "the Microcks mock is not pinned",
    ]


# --- routing: generation goes to the skill, the checklist stays put ----------


# contract-pin: anchor: the checklist heading that the contract references link to
def test_microservice_testing_keeps_the_contract_test_checks_heading():
    assert "\n## Contract test checks\n" in _text(MICROSERVICE_TESTING)


# contract-pin: path: the advisor sends generation to the skill and the checklist to knowledge
def test_test_design_advisor_routes_generation_to_the_skill_and_the_checklist_to_knowledge():
    exclusion = next(
        line
        for line in _text(TEST_DESIGN_ADVISOR).splitlines()
        if line.startswith("**Exclusion.**")
    )
    assert "`knowledge/microservice-testing.md`" in exclusion
    assert "`/contract-testing`" in exclusion


@pytest.mark.parametrize("name", ["consumer-tests.md", "provider-tests.md"])
def test_contract_testing_references_cite_the_general_rules(name):
    links = re.findall(r"\]\(([^)]+)\)", _text(CONTRACT_REFERENCES / name))
    target = "../../../knowledge/microservice-testing.md#contract-test-checks"
    assert target in links
    resolved = (CONTRACT_REFERENCES / target.split("#")[0]).resolve()
    assert resolved == MICROSERVICE_TESTING
