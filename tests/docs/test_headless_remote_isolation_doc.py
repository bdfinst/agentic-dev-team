"""docs/using-plugin-skills-in-the-web-environment.md must document the
headless-in-Remote isolation caveat from issue #842.

The core bug — a headless `claude -p` launched inside a Claude Code Remote
session inherits the parent's session_id and Remote-injected tool surface —
is an UPSTREAM Claude Code / Remote-runtime behavior, not fixable in this
repo. The only shippable in-repo deliverable is documenting the workaround:
run the headless benchmark harness from a plain LOCAL CLI checkout, not
nested inside a live Remote session. The remaining checks guard the doc's
command and script-path references.
"""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT

DOC = REPO_ROOT / "docs" / "using-plugin-skills-in-the-web-environment.md"


@pytest.fixture(scope="module")
def text() -> str:
    return DOC.read_text(encoding="utf-8")


def test_doc_file_exists() -> None:
    assert DOC.is_file()


# contract-pin: command: `claude -p`, the headless invocation the documented workaround applies to
def test_mentions_headless_claude_p(text: str) -> None:
    """References the headless `claude -p` harness the caveat applies to."""
    assert "claude -p" in text


# contract-pin: schema-field: session_id, the hook stdin JSON field the headless child wrongly inherits
def test_names_both_inheritance_symptoms(text: str) -> None:
    """Names the two tell-tale symptoms: shared session_id and the
    Remote-injected tool surface."""
    assert "session_id" in text
    assert "tool surface" in text.lower()


def test_references_isolation_recipe_precedent(text: str) -> None:
    """Points at scripts/run_tdd_experiment.py as the existing isolation
    precedent (fresh HOME/CLAUDE_CONFIG_DIR, --output-format json, no
    --resume)."""
    scripts = re.findall(r"`(scripts/[\w./-]+\.py)`", text)
    assert [s for s in scripts if not (REPO_ROOT / s).is_file()] == []
    assert (REPO_ROOT / "scripts" / "run_tdd_experiment.py").is_file()
    assert "scripts/run_tdd_experiment.py" in scripts
