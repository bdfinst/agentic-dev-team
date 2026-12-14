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

import json
import re
import subprocess
import sys

from skill_doc_helpers import PLUGIN_ROOT, canonical_artifact_prefixes

sys.path.insert(0, str(PLUGIN_ROOT / "hooks" / "lib"))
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


_METRICS_PREFIX, _MEMORY_PREFIX = canonical_artifact_prefixes()

#: The `lesson_validate.py` call in harness-e2e-check Item 5: the fixture-relative
#: changelog, digest and `-o` output paths it passes.
_LESSON_VALIDATE_CALL = re.compile(
    r'lesson_validate\.py"\s*\\\s*'
    r"--changelog <scratch>/lesson-fixture/(\S+)\s*\\\s*"
    r"--digest <scratch>/lesson-fixture/(\S+)\s*\\\s*"
    r"--apply -o <scratch>/lesson-fixture/(\S+)"
)


def _assert_memory_references_use_the_resolved_dir(text: str) -> None:
    references = re.findall(r"[^\s`\"(]*memory/", text)
    assert references, "the doc names no memory directory"
    assert {ref for ref in references} == {_MEMORY_PREFIX}


def test_handoff_skill_memory_references_use_the_resolved_memory_dir() -> None:
    _assert_memory_references_use_the_resolved_dir(HANDOFF)


def test_summary_templates_memory_references_use_the_resolved_memory_dir() -> None:
    _assert_memory_references_use_the_resolved_dir(SUMMARY_TEMPLATES)


def test_harness_e2e_check_boundary_events_path_is_where_the_writer_logs() -> None:
    expected = _METRICS_PREFIX + boundary_events.LOG_NAME
    references = re.findall(r"[^\s`\"(]*boundary-events\.jsonl", HARNESS_E2E)
    assert references, "the skill names no boundary-events log"
    assert set(references) == {expected}


_MAKE_LESSON_FIXTURES = (
    PLUGIN_ROOT / "skills" / "harness-e2e-check" / "scripts" / "make_lesson_fixtures.py"
)
_LESSON_VALIDATE = (
    PLUGIN_ROOT / "skills" / "harness-audit" / "scripts" / "lesson_validate.py"
)


def _make_lesson_fixtures(target) -> None:
    subprocess.run(
        [
            sys.executable,
            str(_MAKE_LESSON_FIXTURES),
            *("--target", str(target), "--mode", "validated"),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )


def test_harness_e2e_check_metrics_fixture_paths_are_the_ones_make_lesson_fixtures_writes(
    tmp_path,
) -> None:
    _make_lesson_fixtures(tmp_path)
    named = set(re.findall(r"<scratch>/lesson-fixture/([\w./-]+)", HARNESS_E2E))
    fixtures = {relative for relative in named if relative.startswith("metrics/")}
    assert fixtures
    for relative in fixtures:
        assert (tmp_path / relative).is_file(), relative


def test_harness_e2e_check_validation_output_is_the_target_lesson_validate_writes(
    tmp_path,
) -> None:
    call = _LESSON_VALIDATE_CALL.search(HARNESS_E2E)
    assert call, "the skill documents no lesson_validate.py call"
    changelog, digest, output = call.groups()
    _make_lesson_fixtures(tmp_path)
    subprocess.run(
        [
            sys.executable,
            str(_LESSON_VALIDATE),
            *("--changelog", str(tmp_path / changelog)),
            *("--digest", str(tmp_path / digest)),
            *("--apply", "-o", str(tmp_path / output)),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    assert output.startswith(_MEMORY_PREFIX.removeprefix(".claude/")), output
    assert "verdicts" in json.loads((tmp_path / output).read_text(encoding="utf-8"))


def test_headless_run_memory_references_use_the_resolved_memory_dir() -> None:
    _assert_memory_references_use_the_resolved_dir(HEADLESS_RUN)


def test_human_oversight_protocol_memory_and_plan_examples_use_the_resolved_dirs() -> (
    None
):
    _assert_memory_references_use_the_resolved_dir(HUMAN_OVERSIGHT)
    default = re.search(r"Default: `([\w.-]+)/<slugified-task>\.md`", PLAN)
    assert default
    plan_examples = re.findall(r'"([\w.-]+)/issue-867[\w.-]*\.md"', HUMAN_OVERSIGHT)
    assert plan_examples
    assert set(plan_examples) == {default.group(1)}


def test_issues_from_plan_search_locations_are_the_memory_dir_and_the_plan_default() -> (
    None
):
    locations = re.findall(
        r"^- `([\w./-]+/)` directory", ISSUES_FROM_PLAN, re.MULTILINE
    )
    default = re.search(r"Default: `([\w.-]+)/<slugified-task>\.md`", PLAN)
    assert default
    assert locations == [_MEMORY_PREFIX, default.group(1) + "/"]
