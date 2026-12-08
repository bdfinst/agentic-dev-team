"""Content-guard for triage/SKILL.md: the `confidence` field in the record
template, the pre-write verification checkpoint step, and the Step 1 evidence
categories.
"""

from __future__ import annotations

from skill_doc_helpers import PLUGIN_ROOT, grep, section

SKILL_MD = PLUGIN_ROOT / "skills" / "triage" / "SKILL.md"


def _text() -> str:
    return SKILL_MD.read_text(encoding="utf-8")


def _step(text: str, heading_pattern: str) -> str:
    return section(text, heading_pattern, boundary_pattern=r"^### ")


# ---------------------------------------------------------------------------
# confidence field
# ---------------------------------------------------------------------------


def test_confidence_field_present_in_record_template() -> None:
    text = _text()
    assert grep(r"^confidence: confirmed$", text)
    assert grep(r"omitted/absent defaults to `confirmed`", text)


# ---------------------------------------------------------------------------
# pre-write verification checkpoint
# ---------------------------------------------------------------------------


def test_verification_checkpoint_step_present_between_step_3_and_5() -> None:
    text = _text()
    assert grep(r"^### 3\. Design TDD Fix Plan$", text)
    assert grep(r"^### 4\. Verification Checkpoint$", text)
    assert grep(r"^### 5\. Write the Triage Record$", text)


# ---------------------------------------------------------------------------
# Step 1 evidence question for cross-service/intermittent bugs
# ---------------------------------------------------------------------------


def test_step_1_asks_single_targeted_evidence_question() -> None:
    step1 = _step(_text(), r"^### 1\. Capture the Problem$")
    for category in (
        "logs",
        "sample request/response",
        "trace/audit IDs",
        "config/pipeline export",
    ):
        assert category in step1


# ---------------------------------------------------------------------------
# boundary dead-end routing
# ---------------------------------------------------------------------------


# contract-pin: anchor: Verification Checkpoint (Step 4) cross-reference to the "### 4. Verification Checkpoint" heading
def test_step_2_dead_end_routes_to_verification_checkpoint() -> None:
    step2 = _step(_text(), r"^### 2\. Investigate$")
    assert "Verification Checkpoint (Step 4)" in step2
    assert "`unconfirmed` outcome" in step2


# contract-pin: schema-field: confirmed and unconfirmed outcome values of the triage record's confidence field
def test_three_outcomes_documented_as_confirmed_unconfirmed_not_determined() -> None:
    text = _text()
    assert "**`confirmed`**" in text
    assert "**`unconfirmed`**" in text
    assert "**not determined**" in text
