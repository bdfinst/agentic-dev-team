"""Skills that name `metrics/` and `memory/` artifact paths name them under
the `.claude/` directory that `hooks/lib/artifact_paths.py` resolves. Each
skill's references are parsed out of the document and compared as values.

The bare `plans/` references belonging to /plan's own operator-facing
implementation-plan-file convention are not part of this check.
"""

from __future__ import annotations

import pytest
from skill_doc_helpers import (
    PLUGIN_ROOT,
    artifact_refs,
    bare_artifact_refs,
    canonical_artifact_prefixes,
)

AGENT_EVAL = (PLUGIN_ROOT / "skills" / "agent-eval" / "SKILL.md").read_text(
    encoding="utf-8"
)
CODE_REVIEW = (PLUGIN_ROOT / "skills" / "code-review" / "SKILL.md").read_text(
    encoding="utf-8"
)
OUTPUT_FORMAT = (PLUGIN_ROOT / "skills" / "code-review" / "output-format.md").read_text(
    encoding="utf-8"
)
CONTEXT_LOADING = (
    PLUGIN_ROOT / "skills" / "context-loading-protocol" / "SKILL.md"
).read_text(encoding="utf-8")
CONTINUE_SKILL = (PLUGIN_ROOT / "skills" / "continue" / "SKILL.md").read_text(
    encoding="utf-8"
)

_CANONICAL_PREFIXES = canonical_artifact_prefixes()
EVAL_ABLATION_SCRIPT = (PLUGIN_ROOT / "scripts" / "eval_ablation.py").read_text(
    encoding="utf-8"
)


def test_agent_eval_names_artifacts_under_claude_except_the_bare_path_its_script_writes() -> (
    None
):
    refs = artifact_refs(AGENT_EVAL)
    assert _CANONICAL_PREFIXES == (".claude/metrics/", ".claude/memory/")
    assert set(bare_artifact_refs(refs)) == {"metrics/eval-ablation.jsonl"}
    assert 'default="metrics/eval-ablation.jsonl"' in EVAL_ABLATION_SCRIPT
    assert {
        ".claude/metrics/eval-variance.jsonl",
        ".claude/memory/eval-variance.json",
    } <= set(refs)


@pytest.mark.parametrize(
    "doc", [CODE_REVIEW, OUTPUT_FORMAT], ids=["code-review", "output-format"]
)
def test_override_audit_is_named_only_under_claude_metrics(doc: str) -> None:
    named = [r for r in artifact_refs(doc) if "override-audit" in r]
    assert named
    assert set(named) == {".claude/metrics/override-audit.jsonl"}


@pytest.mark.parametrize(
    "doc", [CONTEXT_LOADING, CONTINUE_SKILL], ids=["context-loading", "continue"]
)
def test_skill_names_no_bare_memory_or_metrics_path(doc: str) -> None:
    refs = artifact_refs(doc)
    assert refs
    assert bare_artifact_refs(refs) == []
