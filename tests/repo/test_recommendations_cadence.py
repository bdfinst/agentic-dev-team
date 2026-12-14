"""Code-First Small Batches is the sole build cadence (ADR 0017).

Checks the parts of that decision something reads: `/build` and `/plan` cite a
`docs/experiments/` file that exists; `/build` documents no `--tdd` flag and
no `**Cadence**` field; `/build` names the phase-state file and field that the
test-freeze guards read; `/build` dispatches `software-engineer` and no
retired `implementer` agent; and the plan template defines the
IMPLEMENT/TEST/REFACTOR step fields, no RED/GREEN labels, and no Cadence
field.
"""

from __future__ import annotations

import re
from pathlib import Path

from _repo_root import REPO_ROOT

PLUGIN_ROOT = REPO_ROOT / "plugins" / "dev-team"

BUILD = (PLUGIN_ROOT / "skills" / "build" / "SKILL.md").read_text()
PLAN = (PLUGIN_ROOT / "skills" / "plan" / "SKILL.md").read_text()
PLAN_TEMPLATE = (
    PLUGIN_ROOT / "skills" / "plan" / "references" / "plan-template.md"
).read_text()


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _cited_docs(text: str) -> set[Path]:
    """Repo files under docs/experiments/ that `text` cites by path."""
    return {REPO_ROOT / m for m in re.findall(r"docs/experiments/[\w.-]+\.md", text)}


class TestBuildDefaultCadence:
    def test_build_cites_an_existing_recommendations_doc(self) -> None:
        recommendations = REPO_ROOT / "docs" / "experiments" / "RECOMMENDATIONS.md"
        assert recommendations.is_file()
        assert recommendations in _cited_docs(BUILD)

    # contract-pin: command: --tdd, the removed /build flag that users type and that must not be documented again
    def test_build_does_not_document_the_tdd_flag(self) -> None:
        assert "--tdd" not in BUILD

    def test_build_has_no_cadence_field_label(self) -> None:
        """ADR 0017 removed the per-plan cadence choice, so /build carries no
        **Cadence** field label."""
        labels = set(re.findall(r"\*\*([\w ]+)\*\*", BUILD))
        assert labels
        assert "Cadence" not in labels


class TestTestsFrozenDuringRefactor:
    # contract-pin: path: .claude/memory/build-phase.json phase-state file and test_files_staged field that plugins/dev-team/hooks/lib/build_state.py and the refactor test-freeze guards read, which /build tells the agent to write
    def test_build_owns_the_phase_state_writes(self) -> None:
        # .claude/-nested per #1405/#1406 Slice 5 Step 5.6 — no bare
        # (non-.claude-prefixed) memory/build-phase.json reference remains.
        assert ".claude/memory/build-phase.json" in BUILD
        assert re.search(r"(?<!\.claude/)memory/build-phase\.json", BUILD) is None
        assert "test_files_staged" in BUILD


class TestBuildDispatchesSoftwareEngineer:
    def test_build_dispatches_software_engineer_not_a_retired_implementer_agent(
        self,
    ) -> None:
        """Issue #1387: the standalone `implementer` agent was retired and
        folded into `software-engineer` — /build must dispatch it by name."""
        assert "`software-engineer`" in BUILD
        assert "`implementer`" not in BUILD
        assert not (PLUGIN_ROOT / "agents" / "implementer.md").exists()


class TestPlanCarriesTheCadence:
    def test_plan_cites_an_existing_recommendations_doc(self) -> None:
        recommendations = REPO_ROOT / "docs" / "experiments" / "RECOMMENDATIONS.md"
        assert recommendations.is_file()
        assert recommendations in _cited_docs(PLAN)

    def test_template_has_no_cadence_metadata_line(self) -> None:
        """ADR 0017 removed the per-plan cadence choice, so the template
        carries no **Cadence** metadata field."""
        fields = _template_fields()
        assert fields
        assert "Cadence" not in fields
        assert not re.search(r"\*\*Cadence\*\*:", PLAN_TEMPLATE)

    def test_template_step_labels_use_the_single_cadence(self) -> None:
        assert {"IMPLEMENT", "TEST", "REFACTOR"} <= _template_fields()
        flat = _flat(PLAN_TEMPLATE)
        assert not re.search(r"RED.{0,200}GREEN", flat), (
            "template should not carry classic-TDD RED/GREEN labeling"
        )


def _template_fields() -> set[str]:
    """The `**Label**:` field names the plan template defines."""
    return set(re.findall(r"^\W*\*\*([\w ]+)\*\*:", PLAN_TEMPLATE, re.MULTILINE))
