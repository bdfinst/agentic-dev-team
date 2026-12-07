"""Existence check for knowledge/agent-review-methodology.md — the shared
3-phase Enumerate -> Classify -> Group review methodology extracted from
correctness-review.md's and naming-review.md's duplicated Protocol prose
(issue #1696).

Semantic correctness (whether a citing agent actually follows the
methodology) is verified by eval fixtures and real usage, not by grep.
"""

from __future__ import annotations

from _repo_root import REPO_ROOT

DOC = REPO_ROOT / "plugins" / "dev-team" / "knowledge" / "agent-review-methodology.md"


def test_agent_review_methodology_md_exists() -> None:
    assert DOC.is_file()
