"""Wiring of `/code-review --deep` (the refute pass) into the skill, its
reference, the output format, and the docs.

The scripts behind the pass (`refute_pass.py`, `validate_verdict.py`) have
their own tests under `plugins/dev-team/tests/scripts/`. This file pins only
the strings that other files or the model read as a contract: the flag, the
error and notice text, the script names in call order, the field names, and
the section headings. It does not pin sentence wording.
"""

from __future__ import annotations

import re
import sys

import pytest
from skill_doc_helpers import PLUGIN_ROOT, REPO_ROOT, frontmatter_fields, section

sys.path.insert(0, str(PLUGIN_ROOT / "scripts" / "lib"))
import review_roster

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


def _skill_step(skill_text: str, heading: str) -> str:
    """The text of one step, from its heading to the next heading."""
    return section(skill_text, rf"^#{{3,4}} {heading}", boundary_pattern=r"^#{3,4} ")


def _collapsed(text: str) -> str:
    return " ".join(text.split())


# ---------------------------------------------------------------- verifier agent


# contract-pin: frontmatter: model and effort fields the harness reads (ADR 0026)
def test_verifier_agent_declares_model_and_effort(verifier_text: str) -> None:
    fields = frontmatter_fields(verifier_text)
    assert fields.get("model")
    assert fields.get("effort")


# contract-pin: allowed-tools: the verifier is read-only, so it must hold no write or run tool
def test_verifier_agent_tools_exclude_write_edit_and_bash(verifier_text: str) -> None:
    tools = {t.strip() for t in frontmatter_fields(verifier_text)["tools"].split(",")}
    assert tools
    assert not tools & {"Write", "Edit", "Bash"}


# contract-pin: schema-field: verdict names and JSON keys that validate_verdict.py parses from the verifier's reply
def test_verifier_agent_body_names_verdicts_and_keys(verifier_text: str) -> None:
    for word in (
        "CONFIRMED",
        "PLAUSIBLE",
        "REFUTED",
        "verdict",
        "evidence",
        "failureScenario",
    ):
        assert word in verifier_text, word


# contract-pin: command: PLAUSIBLE default and the quoted-line rule that validate_verdict.py enforces
def test_verifier_agent_body_states_default_and_quote_rule(verifier_text: str) -> None:
    text = _collapsed(verifier_text)
    assert re.search(r"Default to `PLAUSIBLE`", text)
    assert re.search(r"quote, verbatim, one line of source text", text)


def test_verifier_agent_is_not_a_dispatchable_lens() -> None:
    assert "finding-verifier" in review_roster.NON_REVIEW_AGENTS


# contract-pin: path: finding-verifier rows that the registry sync and lens classification gates read
@pytest.mark.parametrize(
    "doc", [LENS_CLASSIFICATION, AGENT_REGISTRY], ids=lambda p: p.name
)
def test_verifier_agent_is_listed_in(doc) -> None:
    assert re.search(
        r"^\| finding-verifier \|", doc.read_text(encoding="utf-8"), re.MULTILINE
    )


# contract-pin: schema-field: the keep row in the model/effort decisions table that the agent contract gate reads
def test_verifier_agent_has_a_keep_row_in_model_effort_decisions() -> None:
    rows = [
        line
        for line in DECISIONS.read_text(encoding="utf-8").splitlines()
        if line.startswith("| finding-verifier |")
    ]
    assert len(rows) == 1
    cells = [c.strip() for c in rows[0].strip("|").split("|")]
    assert "keep" in cells


# ---------------------------------------------------------------- skill wiring


# contract-pin: command: the --deep flag in the argument table and argument-hint
def test_skill_wiring_declares_deep_flag(skill_text: str) -> None:
    assert "--deep" in frontmatter_fields(skill_text)["argument-hint"]
    assert re.search(r"^\| `--deep` \|", skill_text, re.MULTILINE)


# contract-pin: command: the exact error a user sees for --deep with --background
def test_skill_wiring_has_exact_background_error(skill_text: str) -> None:
    assert BACKGROUND_ERROR in skill_text


# contract-pin: command: the exact notice printed when --deep meets a sliced review
def test_skill_wiring_has_exact_sliced_notice(skill_text: str) -> None:
    assert SLICED_NOTICE in skill_text


# contract-pin: anchor: Step 5d heading that loads the reference only under --deep
def test_skill_wiring_step_5d_points_at_the_reference_under_deep(
    skill_text: str,
) -> None:
    step = _skill_step(skill_text, r"5d\.")
    assert "references/refute-pass.md" in step
    assert "--deep" in step


# contract-pin: command: Step 6 actionability predicate that excludes REFUTED issues
def test_skill_wiring_step_6_names_is_actionable_and_refuted(skill_text: str) -> None:
    step = _skill_step(skill_text, r"6\. Present findings")
    assert "is_actionable" in step
    assert "REFUTED" in step


# contract-pin: command: the --prior-refuted flag that Step 6a passes to the refute pass
def test_skill_wiring_step_6a_names_prior_refuted(skill_text: str) -> None:
    step = _skill_step(skill_text, r"6a\. Review-fix loop")
    assert "--prior-refuted" in step


# contract-pin: anchor: the ## Refuted section heading that Step 7 renders
def test_skill_wiring_step_7_names_the_refuted_section(skill_text: str) -> None:
    step = _skill_step(skill_text, r"7\. Generate report")
    assert "## Refuted" in step


# contract-pin: command: the reference's script names, in the order the procedure runs them
def test_skill_wiring_reference_runs_scripts_in_order(reference_text: str) -> None:
    procedure = reference_text[reference_text.index("## Procedure") :]
    positions = [
        procedure.index(name)
        for name in (
            "refute_pass.py select",
            "finding-verifier",
            "validate_verdict.py",
            "refute_pass.py apply",
        )
    ]
    assert positions == sorted(positions)


# contract-pin: command: the start and per-wave progress lines the procedure prints
def test_skill_wiring_reference_holds_progress_lines(reference_text: str) -> None:
    assert "Refute pass: verifying" in reference_text
    assert re.search(r"Refute pass: wave <i> of <w> done", reference_text)


# contract-pin: command: the retry-once rule for an invalid or missing verifier output
def test_skill_wiring_reference_retries_invalid_output_once(
    reference_text: str,
) -> None:
    assert "invalid or missing output is retried once" in _collapsed(reference_text)


# contract-pin: command: /pr must not pass --deep, so its review stays the single-pass gate
def test_skill_wiring_pr_skill_never_passes_deep() -> None:
    assert "--deep" not in PR_SKILL.read_text(encoding="utf-8")


# ---------------------------------------------------------------- output format


# contract-pin: schema-field: verdict, refuted, and deep fields that exist only under --deep
@pytest.mark.parametrize("field", ["verdict", "refuted", "deep"])
def test_output_format_documents_field_as_deep_only(
    output_format_text: str, field: str
) -> None:
    pattern = rf"^- `{field}` \(only under `--deep`\)"
    assert re.search(pattern, output_format_text, re.MULTILINE)


# contract-pin: schema-field: the --json object carries the --deep fields
def test_output_format_says_deep_fields_appear_in_the_json_object(
    output_format_text: str,
) -> None:
    text = _collapsed(output_format_text)
    assert re.search(r"Each appears in the `--json` object", text)


# contract-pin: schema-field: totals excludes REFUTED issues under --deep
def test_output_format_totals_description_mentions_refuted(
    output_format_text: str,
) -> None:
    text = _collapsed(output_format_text)
    assert re.search(r"`totals` excludes REFUTED issues", text)


# contract-pin: anchor: ## Refuted heading and its closing sentence in the prose template
def test_output_format_template_has_refuted_section_and_closing(
    output_format_text: str,
) -> None:
    assert re.search(r"^## Refuted$", output_format_text, re.MULTILINE)
    assert REFUTED_CLOSING in output_format_text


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


# contract-pin: anchor: the consequence sections that name the limits of the quote check
def test_adr_states_the_limits_of_the_quote_check() -> None:
    text = _collapsed(ADR.read_text(encoding="utf-8"))
    assert "bounds fabrication, not misattribution" in text
    assert "not capped" in text


# ---------------------------------------------------------------- process doc


def _invocation_section() -> str:
    text = PROCESS_DOC.read_text(encoding="utf-8")
    return section(text, r"^## Invocation", boundary_pattern=r"^## ")


# contract-pin: command: --deep and --background in the process doc's Invocation section
def test_process_doc_invocation_covers_deep_and_background() -> None:
    invocation = _invocation_section()
    assert "--deep" in invocation
    assert "--background" in invocation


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
    step = _collapsed(_skill_step(skill_text, r"5d\."))
    assert re.search(r"Skipped without `--deep`", step)


# contract-pin: schema-field: no verdict, refuted, or deep key is written without --deep
def test_without_deep_reference_writes_no_deep_keys(reference_text: str) -> None:
    text = _collapsed(reference_text)
    assert re.search(
        r"Without `--deep`, nothing in this file runs, and no `verdict`, `refuted`, or `deep` key is written",
        text,
    )


# contract-pin: path: the Step 5d pointer is the only place SKILL.md names refute-pass.md
def test_without_deep_skill_names_the_reference_once(skill_text: str) -> None:
    assert skill_text.count("refute-pass.md") == 1
