"""Content-guard: handoff, harness-e2e-check, headless-run,
human-oversight-protocol, issues-from-assessment, and issues-from-plan no
longer describe bare project-scoped memory/plans writer targets (Slice 7,
plan opt-in-metrics-and-claude-scoped-artifacts.md).

harness-e2e-check/SKILL.md's `<scratch>/lesson-fixture/metrics/...` and
`<scratch>/toy-repo/plans/calc-ops.md` paths are deliberately excluded — they
are literal outputs of make_lesson_fixtures.py's own hardcoded scratch-fixture
layout (test data, not a real project artifact-resolution path) and the
/plan-domain toy-repo fixture file, respectively.

`plans/` references describing the operator-facing implementation-plan-file
convention (issues-from-plan/SKILL.md's fallback search, human-oversight-
protocol's evidence_shown examples) are deliberately left bare — the same
distinct concept as /plan's own shipped default.
"""

from __future__ import annotations

import re
import subprocess
import sys

from skill_doc_helpers import PLUGIN_ROOT

sys.path.insert(0, str(PLUGIN_ROOT / "hooks" / "lib"))
import artifact_paths
import boundary_events

HANDOFF = (PLUGIN_ROOT / "skills" / "handoff" / "SKILL.md").read_text(encoding="utf-8")
SUMMARY_TEMPLATES = (
    PLUGIN_ROOT / "skills" / "handoff" / "references" / "summary-templates.md"
).read_text(encoding="utf-8")
HARNESS_E2E = (PLUGIN_ROOT / "skills" / "harness-e2e-check" / "SKILL.md").read_text(
    encoding="utf-8"
)
HEADLESS_RUN = (PLUGIN_ROOT / "skills" / "headless-run" / "SKILL.md").read_text(
    encoding="utf-8"
)
HUMAN_OVERSIGHT = (
    PLUGIN_ROOT / "skills" / "human-oversight-protocol" / "SKILL.md"
).read_text(encoding="utf-8")
ISSUES_FROM_PLAN = (PLUGIN_ROOT / "skills" / "issues-from-plan" / "SKILL.md").read_text(
    encoding="utf-8"
)

PLAN = (PLUGIN_ROOT / "skills" / "plan" / "SKILL.md").read_text(encoding="utf-8")


def _resolved(category_dir, tmp_path) -> str:
    """The project-relative form (`.claude/memory/`) the writers resolve."""
    return "/".join(category_dir(tmp_path).parts[-2:]) + "/"


def _assert_memory_references_use_the_resolved_dir(text: str, tmp_path) -> None:
    references = re.findall(r"[^\s`\"(]*memory/", text)
    assert references, "the doc names no memory directory"
    expected = _resolved(artifact_paths.memory_dir, tmp_path)
    assert {ref for ref in references} == {expected}


def test_handoff_skill_memory_references_use_the_resolved_memory_dir(tmp_path) -> None:
    _assert_memory_references_use_the_resolved_dir(HANDOFF, tmp_path)


def test_summary_templates_memory_references_use_the_resolved_memory_dir(
    tmp_path,
) -> None:
    _assert_memory_references_use_the_resolved_dir(SUMMARY_TEMPLATES, tmp_path)


def test_harness_e2e_check_boundary_events_path_is_where_the_writer_logs(
    tmp_path,
) -> None:
    expected = (
        _resolved(artifact_paths.metrics_dir, tmp_path) + boundary_events.LOG_NAME
    )
    references = re.findall(r"[^\s`\"(]*boundary-events\.jsonl", HARNESS_E2E)
    assert references, "the skill names no boundary-events log"
    assert set(references) == {expected}


def test_harness_e2e_check_fixture_paths_are_the_ones_make_lesson_fixtures_writes(
    tmp_path,
) -> None:
    script = (
        PLUGIN_ROOT
        / "skills"
        / "harness-e2e-check"
        / "scripts"
        / "make_lesson_fixtures.py"
    )
    subprocess.run(
        [sys.executable, str(script), "--target", str(tmp_path), "--mode", "validated"],
        capture_output=True,
        text=True,
        check=True,
    )
    named = set(re.findall(r"<scratch>/lesson-fixture/([\w./-]+)", HARNESS_E2E))
    assert named
    for relative in named:
        if relative.startswith("metrics/"):
            assert (tmp_path / relative).is_file(), relative
        else:
            assert (tmp_path / relative).parent.is_dir(), relative


def test_headless_run_memory_references_use_the_resolved_memory_dir(tmp_path) -> None:
    _assert_memory_references_use_the_resolved_dir(HEADLESS_RUN, tmp_path)


def test_human_oversight_protocol_memory_and_plan_examples_use_the_resolved_dirs(
    tmp_path,
) -> None:
    _assert_memory_references_use_the_resolved_dir(HUMAN_OVERSIGHT, tmp_path)
    default = re.search(r"Default: `([\w.-]+)/<slugified-task>\.md`", PLAN)
    assert default
    plan_examples = re.findall(r'"([\w.-]+)/issue-867[\w.-]*\.md"', HUMAN_OVERSIGHT)
    assert plan_examples
    assert set(plan_examples) == {default.group(1)}


def test_issues_from_plan_search_locations_are_the_memory_dir_and_the_plan_default(
    tmp_path,
) -> None:
    locations = re.findall(
        r"^- `([\w./-]+/)` directory", ISSUES_FROM_PLAN, re.MULTILINE
    )
    default = re.search(r"Default: `([\w.-]+)/<slugified-task>\.md`", PLAN)
    assert default
    assert locations == [
        _resolved(artifact_paths.memory_dir, tmp_path),
        default.group(1) + "/",
    ]
