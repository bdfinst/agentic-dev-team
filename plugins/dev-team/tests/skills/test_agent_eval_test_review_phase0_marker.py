"""agent-eval/SKILL.md's test-review Phase 0 pre-phase names scripts that exist
and that its allowed-tools grant permits.

`/agent-eval`'s unit-tier dispatch passes only the fixture file to a review
agent, but `test-review`'s Phase 0 mechanical pre-phase needs its
`test_review_mechanics.py` result supplied as caller context, since the agent
has no Bash tool and never runs the script itself. The dispatch site therefore
lives in SKILL.md Step 3, and the tool grant that lets the skill run the script
lives in its `allowed-tools` frontmatter.
"""

from __future__ import annotations

import fnmatch
import re

from skill_doc_helpers import PLUGIN_ROOT, frontmatter_fields

from _repo_root import REPO_ROOT

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "agent-eval" / "SKILL.md"

_STEP3_MARKER = "### 3. Run agents against fixtures"
_NEXT_STEP_MARKER = "### 4. Grade each result"
_CALL = re.compile(r'python3 "\$CLAUDE_PLUGIN_ROOT/(scripts/[\w.-]+\.py)"([^\n`]*)')
_SCRIPT_NAME = re.compile(r"\b[\w-]+\.py\b")


def _step3_section() -> str:
    text = SKILL.read_text(encoding="utf-8")
    assert _STEP3_MARKER in text, "Step 3 heading not found"
    return text.split(_STEP3_MARKER, 1)[1].split(_NEXT_STEP_MARKER, 1)[0]


def _bash_grants() -> list[str]:
    allowed = frontmatter_fields(SKILL.read_text(encoding="utf-8"))["allowed-tools"]
    match = re.search(r"Bash\(([^)]*)\)", allowed)
    assert match, "allowed-tools has no Bash grant"
    return [entry.strip() for entry in match.group(1).split(", ")]


def test_step3_pre_phase_call_names_a_script_that_exists() -> None:
    scripts = {script for script, _ in _CALL.findall(_step3_section())}
    assert "scripts/test_review_mechanics.py" in scripts
    for script in scripts:
        assert (PLUGIN_ROOT / script).is_file(), f"Step 3 calls missing {script}"


def test_constraint_3_names_only_scripts_that_exist() -> None:
    text = SKILL.read_text(encoding="utf-8")
    constraints = text.split("## Orchestrator constraints", 1)[1].split(
        "## Parse Arguments", 1
    )[0]
    assert "3. **" in constraints and "4. **" in constraints
    item_3 = constraints.split("3. **", 1)[1].split("4. **", 1)[0]
    names = set(_SCRIPT_NAME.findall(item_3))
    assert "test_review_mechanics.py" in names
    for name in names:
        assert (PLUGIN_ROOT / "scripts" / name).is_file(), f"missing scripts/{name}"


def test_allowed_tools_grants_the_step3_test_review_mechanics_call() -> None:
    (call,) = [
        f'python3 "$CLAUDE_PLUGIN_ROOT/{script}"{args}'.rstrip()
        for script, args in _CALL.findall(_step3_section())
        if script == "scripts/test_review_mechanics.py"
    ]
    assert any(fnmatch.fnmatchcase(call, grant) for grant in _bash_grants()), (
        f"no allowed-tools Bash grant matches the documented call {call!r}"
    )
