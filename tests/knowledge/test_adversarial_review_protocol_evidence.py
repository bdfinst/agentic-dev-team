"""Content contract for knowledge/adversarial-review-protocol.md's Evidence
challenge (item 2 of The Loop), strengthened for #1342.

Three review agents (doc-review x2, token-efficiency-review x1), across one
build session, each made a confident, specific, checkable claim that was
false under direct verification:

  1. doc-review flagged a scope-mismatched agent count (an ADR's fleet-wide,
     3-plugin count vs. agent-registry.md tables that have only ever covered
     plugins/dev-team/agents/) as an inconsistency — no inconsistency existed
     once scope was accounted for.
  2. token-efficiency-review fabricated a file-content claim (quoted exact
     line numbers/content from orchestrator.md that didn't match) — the
     claim conflated orchestrator.md with a different file in the same
     review batch (qa-engineer.md).

(A third instance — an MCP wildcard tool-grant claim — is tracked and fixed
separately as #1340, which touches doc-review.md, not this file.)

Both surviving instances share one root cause: the shared Evidence challenge
only required a finding to quote content, not that the quote was freshly
re-verified against the *exact* named file/source immediately before citing.
The strengthened wording is guidance; whether an agent follows it is verified
by eval fixtures and real usage, not by grep. The one wording check kept here
pins that the Output section's High confidence bar names the
freshly-verified-citation standard.
"""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT

DOC = (
    REPO_ROOT / "plugins" / "dev-team" / "knowledge" / "adversarial-review-protocol.md"
)


@pytest.fixture(scope="module")
def text() -> str:
    return DOC.read_text(encoding="utf-8")


def test_adversarial_review_protocol_md_exists() -> None:
    assert DOC.is_file()


def test_confidence_rubric_high_bar_matches_strengthened_evidence_item(
    text: str,
) -> None:
    # The Output section's confidence rubric must name the same
    # freshly-verified-citation standard as the Evidence item, so the two
    # don't drift out of sync.
    high_bullet = re.search(r"\*\*High\*\*:.*", text)
    assert high_bullet is not None
    assert re.search(r"freshly verified", high_bullet.group(0), re.IGNORECASE)
