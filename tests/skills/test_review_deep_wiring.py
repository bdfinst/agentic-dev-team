"""Wiring of `/code-review --deep` (the refute pass) into the skill, its
reference, the output format, and the docs.

The scripts behind the pass (`refute_pass.py`, `validate_verdict.py`) have
their own tests under `plugins/dev-team/tests/scripts/`. This file pins only
what other files or the model read as a contract: the flag, the error and
notice text, the script names in call order, the field names, and the section
headings and step labels. It does not pin sentence wording.
"""

from __future__ import annotations

import importlib.util
import json
import re
from itertools import pairwise

import pytest
from skill_doc_helpers import (
    PLUGIN_ROOT,
    REPO_ROOT,
    fenced_blocks,
    frontmatter_fields,
    section,
)

SKILL_DIR = PLUGIN_ROOT / "skills" / "code-review"
SKILL = SKILL_DIR / "SKILL.md"
REFERENCE = SKILL_DIR / "references" / "refute-pass.md"
OUTPUT_FORMAT = SKILL_DIR / "output-format.md"
PR_SKILL = PLUGIN_ROOT / "skills" / "pr" / "SKILL.md"
PROCESS_DOC = PLUGIN_ROOT / "docs" / "code-review-process.md"
REGISTRY_DOC = PLUGIN_ROOT / "knowledge" / "skills-registry.md"
VERIFIER = PLUGIN_ROOT / "agents" / "finding-verifier.md"
LENS_CLASSIFICATION = PLUGIN_ROOT / "knowledge" / "review-lens-classification.md"
AGENT_REGISTRY = PLUGIN_ROOT / "knowledge" / "agent-registry.md"
REVIEW_ROSTER = PLUGIN_ROOT / "scripts" / "lib" / "review_roster.py"
DECISIONS = REPO_ROOT / "docs" / "model-effort-decisions.md"
ADR_DIR = REPO_ROOT / "docs" / "adr"
ADR = ADR_DIR / "0048-refuted-findings-leave-the-review-score.md"
ADR_README = ADR_DIR / "README.md"

BACKGROUND_ERROR = (
    "ERROR: --deep cannot be combined with --background. Re-run with one of "
    "them; --deep needs a foreground session to dispatch verifiers."
)
SLICED_NOTICE = "--deep is ignored in sliced mode."
REFUTED_CLOSING = (
    "These issues do not count toward the status or the gate. "
    "Re-run without --deep to score them."
)
DEEP_FIELDS = ["verdict", "refuted", "deep"]


@pytest.fixture(scope="module")
def skill_text() -> str:
    return SKILL.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def reference_text() -> str:
    return REFERENCE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def output_format_text() -> str:
    return OUTPUT_FORMAT.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def verifier_text() -> str:
    return VERIFIER.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def review_roster():
    """`review_roster.py` loaded by path, so the test touches no `sys.path`."""
    spec = importlib.util.spec_from_file_location("review_roster", REVIEW_ROSTER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _skill_step(skill_text: str, heading: str) -> str:
    """One skill step, from its heading to the next `###` or `####` heading."""
    return section(skill_text, rf"^#{{3,4}} {heading}", boundary_pattern=r"^#{3,4} ")


def _body(step: str) -> str:
    """A section without its heading line."""
    return step.split("\n", 1)[1]


def _deep_fields_block(output_format_text: str) -> str:
    """The `--deep` fields part of output-format.md: from its bold lead-in to
    the next bold lead-in."""
    start = output_format_text.index("**`--deep` fields.**")
    end = output_format_text.index("**`--json` output contract.**", start)
    return output_format_text[start:end]


def _decision_row() -> dict[str, str]:
    """The finding-verifier row of the model/effort decisions table, by column."""
    lines = DECISIONS.read_text(encoding="utf-8").splitlines()
    header = next(line for line in lines if line.startswith("| Agent |"))
    names = [cell.strip() for cell in header.strip("|").split("|")]
    rows = [line for line in lines if line.startswith("| finding-verifier |")]
    assert len(rows) == 1
    cells = [cell.strip() for cell in rows[0].strip("|").split("|")]
    return dict(zip(names, cells, strict=True))


# ---------------------------------------------------------------- verifier agent


# contract-pin: frontmatter: model and effort the harness resolves for the verifier, which the decisions table must agree with (ADR 0026)
def test_verifier_agent_model_and_effort_match_the_decisions_row(
    verifier_text: str,
) -> None:
    fields = frontmatter_fields(verifier_text)
    row = _decision_row()
    assert fields["model"] == row["Final model"]
    assert fields["effort"] == row["Final effort"]


# contract-pin: allowed-tools: the verifier is read-only, so its tool grant must hold no write or run tool
def test_verifier_agent_tools_exclude_write_edit_and_bash(verifier_text: str) -> None:
    tools = {t.strip() for t in frontmatter_fields(verifier_text)["tools"].split(",")}
    assert tools
    assert not tools & {"Write", "Edit", "Bash"}


# contract-pin: schema-field: JSON keys and verdict names that validate_verdict.py parses from the verifier's reply
def test_verifier_agent_output_block_holds_the_contract_keys(
    verifier_text: str,
) -> None:
    output = section(verifier_text, r"^## Output format", boundary_pattern=r"^## ")
    blocks = fenced_blocks(output, "json")
    assert len(blocks) == 1
    reply = json.loads(blocks[0])
    assert set(reply) == {"verdict", "evidence", "failureScenario"}
    for verdict in ("CONFIRMED", "PLAUSIBLE", "REFUTED"):
        assert verdict in reply["verdict"]


# contract-pin: anchor: the Verdicts and Quoted-line rule headings that carry the PLAUSIBLE default and the quote rule
def test_verifier_agent_body_has_the_default_and_quote_rule_sections(
    verifier_text: str,
) -> None:
    verdicts = section(verifier_text, r"^## Verdicts", boundary_pattern=r"^## ")
    assert "PLAUSIBLE" in verdicts
    assert re.search(r"^## Quoted-line rule for REFUTED$", verifier_text, re.MULTILINE)


def test_verifier_agent_is_not_a_dispatchable_lens(review_roster) -> None:
    assert "finding-verifier" in review_roster.NON_REVIEW_AGENTS


# contract-pin: schema-field: the finding-verifier row that the registry sync and lens classification gates read
@pytest.mark.parametrize(
    "doc", [LENS_CLASSIFICATION, AGENT_REGISTRY], ids=lambda p: p.name
)
def test_verifier_agent_is_listed_in(doc) -> None:
    assert re.search(
        r"^\| finding-verifier \|", doc.read_text(encoding="utf-8"), re.MULTILINE
    )


def test_verifier_agent_has_a_keep_row_in_model_effort_decisions() -> None:
    assert _decision_row()["Decision"] == "keep"


# ---------------------------------------------------------------- skill wiring


# contract-pin: command: the --deep flag in the argument table and argument-hint
def test_skill_wiring_declares_deep_flag(skill_text: str) -> None:
    assert "--deep" in frontmatter_fields(skill_text)["argument-hint"]
    assert re.search(r"^\| `--deep` \|", skill_text, re.MULTILINE)


# contract-pin: command: the exact error a user sees for --deep with --background, stated before the Steps
def test_skill_wiring_background_error_precedes_the_steps(skill_text: str) -> None:
    assert BACKGROUND_ERROR in skill_text
    assert skill_text.index(BACKGROUND_ERROR) < skill_text.index("\n## Steps")


# contract-pin: command: the exact notice printed when --deep meets a sliced review, stated in Step 1's sliced-mode text
def test_skill_wiring_sliced_notice_sits_in_step_1_sliced_mode(
    skill_text: str,
) -> None:
    step_1 = section(
        skill_text, r"^### 1\. Determine target files", boundary_pattern=r"^### "
    )
    assert "Sliced large-repo review" in step_1
    assert step_1.index("Sliced large-repo review") < step_1.index(SLICED_NOTICE)


# contract-pin: anchor: the Step 5d heading whose body loads the reference only under --deep
def test_skill_wiring_step_5d_points_at_the_reference_under_deep(
    skill_text: str,
) -> None:
    body = _body(_skill_step(skill_text, r"5d\."))
    assert "references/refute-pass.md" in body, "Step 5d must point at the reference"
    assert "--deep" in body, "Step 5d must say it runs only under --deep"


# contract-pin: schema-field: the REFUTED verdict and is_actionable predicate that keep refuted issues out of the fix loop
def test_skill_wiring_step_6_names_is_actionable_and_refuted(skill_text: str) -> None:
    step = _skill_step(skill_text, r"6\. Present findings")
    assert "is_actionable" in step, "Step 6 must name the actionability predicate"
    assert "REFUTED" in step, "Step 6 must name the verdict it excludes"


# contract-pin: command: the --prior-refuted flag that Step 6a passes to the refute pass
def test_skill_wiring_step_6a_names_prior_refuted(skill_text: str) -> None:
    step = _skill_step(skill_text, r"6a\. Review-fix loop")
    assert "--prior-refuted" in step


# contract-pin: command: the --deep-applied flag that Step 6a passes to the round ledger only when this round's apply produced the aggregate
def test_skill_wiring_step_6a_names_deep_applied(skill_text: str) -> None:
    step = _skill_step(skill_text, r"6a\. Review-fix loop")
    assert "--deep-applied" in step


# contract-pin: anchor: the ## Refuted section heading that Step 7 renders
def test_skill_wiring_step_7_names_the_refuted_section(skill_text: str) -> None:
    step = _skill_step(skill_text, r"7\. Generate report")
    assert "## Refuted" in step


#: Each procedure step's bold label with the script or agent that step runs,
#: in the order the procedure runs them.
PROCEDURE_STEPS = [
    ("Select", "refute_pass.py select"),
    ("Dispatch", "finding-verifier"),
    ("Validate and retry", "validate_verdict.py"),
    ("Apply", "refute_pass.py apply"),
]


def _procedure_step_bodies(reference_text: str) -> dict[str, str]:
    """Each `PROCEDURE_STEPS` step's text, from its label to the next label."""
    procedure = reference_text[reference_text.index("## Procedure") :]
    starts = [procedure.index(f"**{label}.**") for label, _ in PROCEDURE_STEPS]
    ends = [*starts[1:], len(procedure)]
    return {
        label: procedure[start:end]
        for (label, _), start, end in zip(PROCEDURE_STEPS, starts, ends, strict=True)
    }


# contract-pin: anchor: the step labels that order the procedure, each holding the script or agent it runs
def test_skill_wiring_reference_runs_scripts_in_order(reference_text: str) -> None:
    procedure = reference_text[reference_text.index("## Procedure") :]
    positions = {
        label: procedure.index(f"**{label}.**") for label, _ in PROCEDURE_STEPS
    }
    for (earlier, _), (later, _) in pairwise(PROCEDURE_STEPS):
        assert positions[earlier] < positions[later], (
            f"step {earlier!r} must come before step {later!r}"
        )
    bodies = _procedure_step_bodies(reference_text)
    for label, command in PROCEDURE_STEPS:
        assert command in bodies[label], f"step {label!r} must name {command!r}"


# contract-pin: command: the start and per-wave progress lines the procedure prints
def test_skill_wiring_reference_holds_progress_lines(reference_text: str) -> None:
    assert "Refute pass: verifying" in reference_text
    assert "Refute pass: wave <i> of <w> done" in reference_text


# contract-pin: command: the retry limit the Validate and retry step gives the dispatching model
def test_skill_wiring_reference_retries_an_invalid_output_once(
    reference_text: str,
) -> None:
    body = _procedure_step_bodies(reference_text)["Validate and retry"]
    assert "retried once" in body


# contract-pin: command: /pr must not pass --deep, so its review stays the single-pass gate
def test_skill_wiring_pr_skill_never_passes_deep() -> None:
    assert "--deep" not in PR_SKILL.read_text(encoding="utf-8")


# ---------------------------------------------------------------- output format


# contract-pin: schema-field: verdict, refuted, and deep fields that exist only under --deep
@pytest.mark.parametrize("field", DEEP_FIELDS)
def test_output_format_documents_field_as_deep_only(
    output_format_text: str, field: str
) -> None:
    block = _deep_fields_block(output_format_text)
    assert re.search(rf"^- `{field}` \(only under `--deep`\)", block, re.MULTILINE)


# contract-pin: command: the --json flag named in the same part of output-format.md as the three --deep fields
def test_output_format_names_the_json_flag_beside_the_deep_fields(
    output_format_text: str,
) -> None:
    assert "`--json`" in _deep_fields_block(output_format_text)


# contract-pin: schema-field: the totals description that names REFUTED issues under --deep
def test_output_format_totals_description_mentions_refuted(
    output_format_text: str,
) -> None:
    paragraphs = _deep_fields_block(output_format_text).split("\n\n")
    assert any("`totals`" in p and "REFUTED" in p for p in paragraphs)


# contract-pin: anchor: the ## Refuted heading in the prose template that Step 7 renders
def test_output_format_template_has_the_refuted_heading(
    output_format_text: str,
) -> None:
    assert re.search(r"^## Refuted$", output_format_text, re.MULTILINE)


# contract-pin: anchor: the closing line that ends the ## Refuted section of the prose template
def test_output_format_refuted_section_ends_with_the_closing_sentence(
    output_format_text: str,
) -> None:
    refuted = section(output_format_text, r"^## Refuted$", boundary_pattern=r"^```")
    lines = [line for line in refuted.splitlines() if line.strip()]
    assert lines[-1] == REFUTED_CLOSING


# ---------------------------------------------------------------- ADR


# contract-pin: path: the ADR file that output-format.md and the README link to
def test_adr_file_exists_and_is_accepted() -> None:
    text = ADR.read_text(encoding="utf-8")
    assert re.search(r"^## Status\n\nAccepted$", text, re.MULTILINE)


# contract-pin: path: the README index row for the ADR
def test_adr_is_linked_from_the_readme() -> None:
    readme = ADR_README.read_text(encoding="utf-8")
    assert f"]({ADR.name})" in readme


# contract-pin: path: the ADR link in output-format.md
def test_adr_is_linked_from_output_format(output_format_text: str) -> None:
    assert f"docs/adr/{ADR.name}" in output_format_text


# ---------------------------------------------------------------- process doc


def _invocation_section() -> str:
    text = PROCESS_DOC.read_text(encoding="utf-8")
    return section(text, r"^## Invocation", boundary_pattern=r"^## ")


# contract-pin: command: the --deep entry of the Invocation section, which must name --background
def test_process_doc_deep_entry_names_background() -> None:
    entry = re.search(
        r"^- `--deep`.*?(?=\n\n|\Z)", _invocation_section(), re.MULTILINE | re.DOTALL
    )
    assert entry is not None
    assert "--background" in entry.group(0)


# contract-pin: command: --deep in the /code-review row of the skills registry
def test_process_doc_registry_row_names_deep() -> None:
    rows = [
        line
        for line in REGISTRY_DOC.read_text(encoding="utf-8").splitlines()
        if line.startswith("| `/code-review` |")
    ]
    assert len(rows) == 1
    assert "--deep" in rows[0]


# ---------------------------------------------------------------- no change without --deep


# contract-pin: command: Step 5d says it is skipped without --deep
def test_without_deep_step_5d_is_skipped(skill_text: str) -> None:
    body = _body(_skill_step(skill_text, r"5d\."))
    assert body.strip().startswith("Skipped without `--deep`")


# contract-pin: schema-field: the opening text of the reference, which names --deep and the three keys it alone writes
@pytest.mark.parametrize("key", [*DEEP_FIELDS, "--deep"])
def test_without_deep_reference_opening_names_the_gate_and_keys(
    reference_text: str, key: str
) -> None:
    opening = reference_text.split("\n## ", 1)[0]
    assert f"`{key}`" in opening


# contract-pin: path: the Step 5d pointer is the only place SKILL.md names refute-pass.md
def test_without_deep_skill_names_the_reference_once(skill_text: str) -> None:
    assert skill_text.count("refute-pass.md") == 1
