"""The multi-workflow worker skills (coverage-baseline, coverage-delta,
gherkin-derive, gherkin-public) and governance-compliance and
feedback-learning name `metrics/`, `memory/` and `<workflow>`-templated plans
paths under the `.claude/` directory that `hooks/lib/artifact_paths.py`
resolves. Each skill's references are parsed out of the document and compared
as values.

`metrics/session-digest.jsonl` (feedback-learning/SKILL.md) stays bare: it is
written by the /session-review workflow, which has no confirmed migration.
"""

from __future__ import annotations

import re

import pytest
from skill_doc_helpers import (
    PLUGIN_ROOT,
    artifact_refs,
    assert_flags_listed,
    bare_artifact_refs,
)

COVERAGE_BASELINE = (
    PLUGIN_ROOT / "skills" / "coverage-baseline" / "SKILL.md"
).read_text(encoding="utf-8")
COVERAGE_DELTA = (PLUGIN_ROOT / "skills" / "coverage-delta" / "SKILL.md").read_text(
    encoding="utf-8"
)
GHERKIN_DERIVE = (PLUGIN_ROOT / "skills" / "gherkin-derive" / "SKILL.md").read_text(
    encoding="utf-8"
)
GHERKIN_PUBLIC = (PLUGIN_ROOT / "skills" / "gherkin-public" / "SKILL.md").read_text(
    encoding="utf-8"
)
GOVERNANCE = (PLUGIN_ROOT / "skills" / "governance-compliance" / "SKILL.md").read_text(
    encoding="utf-8"
)
FEEDBACK_LEARNING = (
    PLUGIN_ROOT / "skills" / "feedback-learning" / "SKILL.md"
).read_text(encoding="utf-8")

_PLANS_WORKFLOW_REF_RE = re.compile(r"(?<![\w/.-])((?:\.claude/)?plans/<workflow>)")
SESSION_REVIEW = (PLUGIN_ROOT / "skills" / "session-review" / "SKILL.md").read_text(
    encoding="utf-8"
)
_BARE_BY_DESIGN = {"metrics/session-digest.jsonl"}


def _bare_artifact_refs(text: str) -> list[str]:
    refs = artifact_refs(text)
    assert refs
    return bare_artifact_refs(refs, _BARE_BY_DESIGN)


@pytest.mark.parametrize(
    "doc",
    [
        COVERAGE_BASELINE,
        COVERAGE_DELTA,
        GHERKIN_DERIVE,
        GHERKIN_PUBLIC,
        GOVERNANCE,
    ],
    ids=[
        "coverage-baseline",
        "coverage-delta",
        "gherkin-derive",
        "gherkin-public",
        "governance-compliance",
    ],
)
def test_skill_names_no_bare_memory_or_metrics_path(doc: str) -> None:
    assert _bare_artifact_refs(doc) == []


@pytest.mark.parametrize(
    "doc",
    [COVERAGE_BASELINE, COVERAGE_DELTA],
    ids=["coverage-baseline", "coverage-delta"],
)
def test_coverage_skill_templates_its_plans_path_under_claude(doc: str) -> None:
    refs = _PLANS_WORKFLOW_REF_RE.findall(doc)
    assert refs
    assert set(refs) == {".claude/plans/<workflow>"}


def test_feedback_learning_names_pending_review_under_claude_metrics() -> None:
    named = [r for r in artifact_refs(FEEDBACK_LEARNING) if "pending-review" in r]
    assert named
    assert set(named) == {".claude/metrics/pending-review.jsonl"}


def test_feedback_learning_names_no_bare_memory_path() -> None:
    refs = artifact_refs(FEEDBACK_LEARNING)
    assert refs
    assert [r for r in refs if r.startswith("memory/")] == []


def test_session_digest_stays_bare_in_feedback_learning_as_session_review_appends_it() -> (
    None
):
    bare = "metrics/session-digest.jsonl"
    appended = re.findall(r"--append (\S+)", SESSION_REVIEW)
    assert bare in artifact_refs(FEEDBACK_LEARNING)
    assert bare in appended
    assert_flags_listed("scripts/session_report.py", "", ["--append"])
