"""The lens-validation arms: two baselines and a lens, all graded by the lens case's finding constraints."""

from __future__ import annotations

import json
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from lens_validation import arms
from model_effort import external
from model_effort.agent_file import load_agent_file
from model_effort.errors import UsageError
from model_effort.paths import AGENTS_DIR

LENS = "concurrency-review"
CASE_STEM = "lost-update-counter"
ERROR_FINDING = {
    "severity": "error",
    "file": "counter.py",
    "line": 12,
    "message": "Two threads bump the total without a lock, so increments are lost.",
}
LENS_CASE_ENTRY = {
    "fixture": CASE_STEM,
    "applicableAgents": [LENS],
    "agents": {
        LENS: {
            "grader": "finding_ids",
            "requiredFields": ["issues"],
            "findingFields": ["issues"],
            "expectedFindingIds": [
                {
                    "id": "lost-update",
                    "fields": ["issues"],
                    "anyOf": ["without a lock", "race"],
                    "severityAnyOf": ["error"],
                }
            ],
        }
    },
}


def frontmatter_of(agent: str) -> dict:
    return load_agent_file(agent, AGENTS_DIR).frontmatter


def grade(tmp_path: Path, issues: list[dict]) -> tuple[bool, list[str]]:
    """Grade `issues` the way any arm's trial is graded: under the lens's own entry."""
    expected_dir = tmp_path / "expected"
    expected_dir.mkdir()
    (expected_dir / f"{CASE_STEM}.json").write_text(
        json.dumps(LENS_CASE_ENTRY), encoding="utf-8"
    )
    spec = arms.grading_spec(LENS, LENS_CASE_ENTRY)
    assert spec is LENS_CASE_ENTRY["agents"][LENS]
    [(_pair, passed, fails)] = external.grade_against_expected(
        expected_dir, CASE_STEM, LENS, {"status": "fail", "issues": issues}
    )
    return passed, fails


def test_both_baselines_use_correctness_reviews_model_and_effort():
    generalist, correctness, lens = arms.build_arms(LENS)

    correctness_frontmatter = frontmatter_of(arms.BASELINE_AGENT)
    for baseline in (generalist, correctness):
        assert (baseline.model, baseline.effort) == (
            correctness_frontmatter["model"],
            correctness_frontmatter["effort"],
        )
    lens_frontmatter = frontmatter_of(LENS)
    assert (lens.model, lens.effort) == (
        lens_frontmatter["model"],
        lens_frontmatter["effort"],
    )
    assert (lens.model, lens.effort) != (generalist.model, generalist.effort)


def test_arms_are_labelled_generalist_correctness_then_the_lens():
    assert [arm.label for arm in arms.build_arms(LENS)] == [
        "B-generalist",
        "B-correctness",
        LENS,
    ]


def test_generalist_prompt_carries_the_shared_output_contract():
    generalist, correctness, lens = arms.build_arms(LENS)

    contract = arms.OUTPUT_CONTRACT_PATH.read_text(encoding="utf-8")
    assert contract in generalist.require_prompt().text
    assert (
        generalist.require_prompt().source
        == "evals/lens-validation/baseline-generalist.md"
    )
    assert (
        correctness.require_prompt().source
        == f"plugins/dev-team/agents/{arms.BASELINE_AGENT}.md"
    )
    assert lens.require_prompt().source == f"plugins/dev-team/agents/{LENS}.md"


def test_generalist_finding_in_its_own_words_matches_the_lens_case(tmp_path):
    passed, fails = grade(tmp_path, [ERROR_FINDING])

    assert passed, fails


def test_right_keywords_with_an_excluded_severity_is_a_miss(tmp_path):
    passed, fails = grade(tmp_path, [{**ERROR_FINDING, "severity": "suggestion"}])

    assert not passed
    assert any("lost-update" in fail for fail in fails)


def test_case_without_a_finding_ids_block_for_the_lens_is_refused():
    verdict_entry = {"agents": {LENS: {"expectedStatus": "fail"}}}

    with pytest.raises(UsageError, match="finding_ids"):
        arms.grading_spec(LENS, verdict_entry)


def test_unknown_lens_is_rejected_with_the_nearest_match_first():
    with pytest.raises(arms.UnknownLensError) as raised:
        arms.build_arms("concurency-review")

    assert raised.value.valid_names[0] == LENS
    assert set(raised.value.valid_names) == {name for name, _tag in arms.lens_roster()}
    assert raised.value.valid_names[0] in str(raised.value)
