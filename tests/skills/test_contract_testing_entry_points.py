"""Entry points that route a user or a workflow to `/contract-testing`:
the cd-test-architecture next steps, the coverage-delta snapshot field,
the test-improve Story flow, and the virtual-service knowledge table."""

from __future__ import annotations

import re

from skill_doc_helpers import PLUGIN_ROOT, all_fenced_blocks, section

SKILLS = PLUGIN_ROOT / "skills"
CD_ARCH_SKILL = SKILLS / "cd-test-architecture" / "SKILL.md"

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
