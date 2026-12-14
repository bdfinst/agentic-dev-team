"""Executable contract of the wave-aware concurrent build docs: the /build
skill names the shipped wave and jobs scripts, its environment variable is the
one `build_jobs.py` reads, per-slice worktree isolation stays, and the
orchestrator keeps the Wave-Aware Build Dispatch anchor and reconcile script.

Ported from tests/commands/build_parallel_doc_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT
from tests.commands._doc_refs import missing_refs

BUILD = REPO_ROOT / "plugins" / "dev-team" / "skills" / "build" / "SKILL.md"
ORCH = REPO_ROOT / "plugins" / "dev-team" / "agents" / "orchestrator.md"
CLAUDEMD = REPO_ROOT / "plugins" / "dev-team" / "CLAUDE.md"
BUILD_JOBS = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "build_jobs.py"
ENV_VAR = "DEV_TEAM_MAX_PARALLEL_BUILDS"
REQFLOW = (
    REPO_ROOT / "plugins" / "dev-team" / "knowledge" / "request-processing-flow.md"
)


@pytest.fixture(scope="module")
def build_text() -> str:
    return BUILD.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def orch_text() -> str:
    return ORCH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def claude_md_text() -> str:
    return CLAUDEMD.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def req_flow_text() -> str:
    return REQFLOW.read_text(encoding="utf-8")


def test_build_skill_drives_wave_schedule_and_jobs_scripts() -> None:
    scripts = {"build_wave.py", "build_jobs.py", "build_wave_reconcile.py"}
    assert not missing_refs(BUILD, scripts, "scripts")


def test_build_skill_env_var_matches_the_one_build_jobs_reads(
    build_text: str,
) -> None:
    assert set(re.findall(r"DEV_TEAM_MAX_[A-Z_]+", build_text)) == {ENV_VAR}
    assert ENV_VAR in BUILD_JOBS.read_text(encoding="utf-8")


# contract-pin: schema-field: Agent tool isolation parameter set to worktree
def test_build_skill_keeps_per_slice_worktree_isolation(build_text: str) -> None:
    assert 'isolation: "worktree"' in build_text


def test_build_inline_checkpoints_gate_lenses_via_resolver(build_text: str) -> None:
    """#1516 — the inline checkpoints (sub-steps 4 and 6) select quality lenses
    via select_lenses.py, dispatch cheap-first, and no longer dispatch the full
    quality suite unconditionally; the #1461 gate and #348 recording survive."""
    # Referenced at both checkpoints (per-step complex + slice batch).
    assert build_text.count("select_lenses.py") >= 2
    # The unconditional-dispatch phrasing is gone from sub-step 4.
    assert "full quality agent suite" not in build_text
    # Cheap-first ordering is stated.
    assert "cheap-first" in build_text.lower()
    # Preserved mechanisms (guard against an over-eager rewrite dropping them).
    assert "issue #1461" in build_text
    assert "review-value.jsonl" in build_text


# contract-pin: anchor: orchestrator.md Wave-Aware Build Dispatch heading cited by software-engineer.md and quality-reviewer.md
def test_orchestrator_keeps_wave_dispatch_anchor_and_reconcile_script(
    orch_text: str,
) -> None:
    assert "wave-aware build dispatch" in orch_text.lower()
    assert "build_wave_reconcile.py" in orch_text


def test_claude_md_documents_max_parallel_builds_env_var(
    claude_md_text: str,
) -> None:
    assert set(re.findall(r"DEV_TEAM_MAX_[A-Z_]+", claude_md_text)) == {ENV_VAR}
    assert ENV_VAR in BUILD_JOBS.read_text(encoding="utf-8")


def test_docs_document_sequential_default(
    build_text: str, claude_md_text: str, req_flow_text: str
) -> None:
    """#1515 — the default when neither --jobs nor DEV_TEAM_MAX_PARALLEL_BUILDS
    is set is now sequential (1), not a per-host ceiling. Each doc must drop the
    obsolete `min(16, cores-2)` formula and describe the sequential default, so
    the shipped resolver and the docs cannot drift."""
    for name, text in (
        ("build/SKILL.md", build_text),
        ("CLAUDE.md", claude_md_text),
        ("request-processing-flow.md", req_flow_text),
    ):
        assert "min(16, cores-2)" not in text, (
            f"{name} still states the obsolete cores-derived default; #1515 "
            f"makes the unset default sequential (1)"
        )
    # Anchor to each doc's actual default-describing phrase, not a bare
    # "sequential" substring that any unrelated mention would satisfy.
    assert "default is sequential" in build_text
    assert "unset → `1` (sequential)" in claude_md_text
    assert "the default is sequential (effective 1)" in req_flow_text
