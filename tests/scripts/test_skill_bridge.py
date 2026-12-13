"""tests/scripts/test_skill_bridge.py — the bridge to the skill-owned scripts.

These tests fail when a skill script the tier signals rely on renames or
reshapes what the bridge reads, so the break shows here and not as a
silently-skipped signal.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

from _repo_root import REPO_ROOT

LIB = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "lib"
sys.path.insert(0, str(LIB))

import skill_bridge


def _stryker_report(killed: int, survived: int) -> dict:
    mutants = [{"status": "Killed"}] * killed + [{"status": "Survived"}] * survived
    return {"files": {"src/a.py": {"mutants": mutants}}}


def test_mutation_score_counts_scored_mutants_and_reports_the_score() -> None:
    score = skill_bridge.mutation_score(_stryker_report(killed=3, survived=1))
    assert (score.scored_mutants, score.reported_score) == (4, 75.0)


def test_a_report_with_no_mutants_has_no_scored_mutants() -> None:
    assert skill_bridge.mutation_score({}).scored_mutants == 0


def test_load_mutation_report_reads_a_report_file(tmp_path: Path) -> None:
    path = tmp_path / "mutation.json"
    path.write_text(json.dumps(_stryker_report(1, 1)), encoding="utf-8")
    assert skill_bridge.load_mutation_report(path) == _stryker_report(1, 1)


def test_load_mutation_report_gives_an_empty_report_for_a_missing_file(
    tmp_path: Path,
) -> None:
    assert skill_bridge.load_mutation_report(tmp_path / "absent.json") == {}


def test_the_score_summary_still_has_the_fields_the_bridge_reads() -> None:
    import mutation_report

    fields = {f.name for f in dataclasses.fields(mutation_report.ScoreSummary)}
    assert {"killed", "survived", "timeout", "no_coverage", "reported_score"} <= fields


def test_finding_signature_ignores_the_line_and_separates_agents() -> None:
    finding = {"agent": "a", "file": "x.py", "category": "c", "message": "m", "line": 1}
    moved = {**finding, "line": 99}
    other_agent = {**finding, "agent": "b"}
    signature = skill_bridge.finding_signature(finding)
    assert skill_bridge.finding_signature(moved) == signature
    assert skill_bridge.finding_signature(other_agent) != signature


def test_the_refuted_verdict_is_the_string_the_verifier_writes() -> None:
    assert skill_bridge.VERDICT_REFUTED == "REFUTED"
