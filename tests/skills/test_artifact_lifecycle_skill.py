"""Tests for the /artifact-lifecycle skill and harness-audit integration.

Ported from tests/skills/artifact_lifecycle_skill_tests.bats (issue #674).
"""

from __future__ import annotations

import re

from skill_doc_helpers import PLUGIN_ROOT, frontmatter_fields, grep

SKILL = PLUGIN_ROOT / "skills" / "artifact-lifecycle" / "SKILL.md"
HARNESS_AUDIT = PLUGIN_ROOT / "skills" / "harness-audit" / "SKILL.md"
REGISTRY = PLUGIN_ROOT / "knowledge" / "agent-registry.md"
TELEMETRY_HOOK = PLUGIN_ROOT / "hooks" / "telemetry.py"


# ---------------------------------------------------------------------------
# Structural checks for artifact-lifecycle/SKILL.md
# ---------------------------------------------------------------------------


def test_artifact_lifecycle_skill_md_exists():
    assert SKILL.is_file()


def test_artifact_lifecycle_frontmatter_parses_user_invocable_true():
    assert frontmatter_fields(SKILL.read_text())["user-invocable"] == "true"


def test_artifact_lifecycle_skill_reads_the_file_the_telemetry_hook_writes():
    assert "artifact-usage.json" in TELEMETRY_HOOK.read_text()
    assert "artifact-usage.json" in SKILL.read_text()


def test_artifact_lifecycle_constrains_writes_to_project_claude_md_only_not_plugins_dev_team():
    assert grep(r"plugins/dev-team", SKILL.read_text(), ignore_case=True)


def test_artifact_lifecycle_describes_no_data_exit_message():
    assert grep(r"no usage data", SKILL.read_text(), ignore_case=True)


def test_artifact_lifecycle_describes_all_active_message():
    assert grep(
        r"all tracked artifacts are active", SKILL.read_text(), ignore_case=True
    )


# ---------------------------------------------------------------------------
# harness-audit integration
# ---------------------------------------------------------------------------


def test_harness_audit_reads_the_file_the_telemetry_hook_writes():
    assert "artifact-usage.json" in TELEMETRY_HOOK.read_text()
    assert "artifact-usage.json" in HARNESS_AUDIT.read_text()


# ---------------------------------------------------------------------------
# Registry sync
# ---------------------------------------------------------------------------


def test_registry_artifact_lifecycle_skill_path_resolves_to_a_file():
    rows = [
        line
        for line in REGISTRY.read_text().splitlines()
        if "artifact-lifecycle" in line
    ]
    paths = [p for row in rows for p in re.findall(r"`(skills/[^`]+/SKILL\.md)`", row)]
    assert paths, "no skills/.../SKILL.md path in an artifact-lifecycle registry row"
    assert all((PLUGIN_ROOT / p).is_file() for p in paths), paths


# contract-pin: anchor: ## Pinned Skills section of the user project's CLAUDE.md that the skill reads
def test_artifact_lifecycle_references_pinned_skills_exemption():
    assert "Pinned Skills" in SKILL.read_text()
