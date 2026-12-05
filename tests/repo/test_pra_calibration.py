"""Provenance and labels of the three plan-review-acceptance eval entries.

Each entry records where its bounds came from and which contract section names
each expected finding. The clean-username fixture is labelled with what the real
critic returns on it: needs-revision with three blockers.
"""

from __future__ import annotations

import json
import math
import re
import sys

import pytest

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_grade import check_corpus
from eval_graders.finding_ids import grade_finding_ids

AGENT = "plan-review-acceptance"
STEMS = [
    "pra-clean-username-rules",
    "pra-weasel-criteria",
    "pra-falsifier-gaps",
]
CALIBRATION_SOURCES = {"measured", "estimated-by-analogy"}
NOTE_PATTERN = re.compile(
    r"^Contract: (?P<path>\S+\.md) § (?P<section>[^.]+)\. Flagged: (?P<flagged>[^.]+)\."
)
CLEAN_STEM = "pra-clean-username-rules"
CLEAN_FINDING_IDS = [
    "length-charset-precedence",
    "taken-vs-invalid-precedence",
    "malformed-username-no-criterion",
]
RUN_ID = "20261205T202401Z-plan-review-acceptance-sonnet-high-aa06"
RUN_PATH = REPO_ROOT / "evals" / "model-effort" / "runs" / f"{RUN_ID}.json"
CAP_HEADROOM = 1.2
FINDING_COUNT = re.compile(r"maxFindings: expected at most \d+, got (\d+)")
CRITIC_PHRASINGS = {
    "length-charset-precedence": "The two criteria overlap and nothing sets precedence",
    "taken-vs-invalid-precedence": "'Matches' is undefined: an invalid name held by a legacy account has no rule",
    "malformed-username-no-criterion": "no error-path criterion for a missing, null, or non-string username",
}


def _entry(stem: str) -> dict:
    path = REPO_ROOT / "evals" / "expected" / f"{stem}.json"
    return json.loads(path.read_text())["agents"][AGENT]


def _run() -> dict:
    return json.loads(RUN_PATH.read_text())


def _is_pass(trial: dict) -> bool:
    return bool((trial.get("metrics") or {}).get("verdict_correct"))


def _finding_count(trial: dict) -> int | None:
    for message in trial.get("grader_messages") or []:
        match = FINDING_COUNT.search(message)
        if match:
            return int(match[1])
    return None


def _arm_pass_rates(run: dict) -> dict[str, float]:
    rates = {}
    for arm in run["arms"]:
        trials = [t for f in arm["fixtures"] for t in f["trials"]]
        rates[arm["label"]] = sum(_is_pass(t) for t in trials) / len(trials)
    return rates


def _measured_max(run: dict, stem: str) -> int | None:
    counts = [
        count
        for arm in run["arms"]
        for fixture in arm["fixtures"]
        if fixture["stem"] == stem
        for trial in fixture["trials"]
        if _is_pass(trial) and (count := _finding_count(trial)) is not None
    ]
    return max(counts, default=None)


def _measured_branch_holds(run: dict) -> bool:
    return any(rate > 0 for rate in _arm_pass_rates(run).values())


def _actual(finding_ids: list[str]) -> dict:
    return {
        "verdict": "needs-revision",
        "criteria_issues": [
            {"severity": "blocker", "issue": CRITIC_PHRASINGS[fid]}
            for fid in finding_ids
        ],
        "scenario_issues": [],
        "missing_scenarios": [],
        "step_issues": [],
    }


@pytest.mark.parametrize("stem", STEMS)
def test_calibration_source_is_a_recognised_provenance(stem):
    assert _entry(stem)["_calibration"]["source"] in CALIBRATION_SOURCES


@pytest.mark.parametrize("stem", STEMS)
def test_calibration_note_cites_contract_section_and_flagged_ids(stem):
    entry = _entry(stem)
    match = NOTE_PATTERN.match(entry["_calibration"]["note"])
    assert match, entry["_calibration"]["note"]
    flagged = [part.strip() for part in match["flagged"].split(";")]
    assert flagged
    assert flagged == [expected["id"] for expected in entry["expectedFindingIds"]]


@pytest.mark.parametrize("stem", STEMS)
def test_calibration_note_names_an_existing_contract(stem):
    match = NOTE_PATTERN.match(_entry(stem)["_calibration"]["note"])
    assert match
    assert (REPO_ROOT / match["path"]).is_file()


def test_clean_username_fixture_is_labelled_needs_revision():
    entry = _entry(CLEAN_STEM)
    assert entry["expectedStatus"] == "needs-revision"
    assert "clean" not in entry
    assert entry.get("maxBySeverity", {}).get("blocker") != 0
    assert [
        expected["id"] for expected in entry["expectedFindingIds"]
    ] == CLEAN_FINDING_IDS


def test_clean_username_label_passes_the_critic_output_it_was_derived_from():
    assert grade_finding_ids(_entry(CLEAN_STEM), _actual(CLEAN_FINDING_IDS)) == []


@pytest.mark.parametrize("missing", CLEAN_FINDING_IDS)
def test_clean_username_label_fails_when_one_flagged_finding_is_absent(missing):
    present = [fid for fid in CLEAN_FINDING_IDS if fid != missing]
    fails = grade_finding_ids(_entry(CLEAN_STEM), _actual(present))
    assert len(fails) == 1
    assert missing in fails[0]


def _trial(verdict_correct, count, *, metrics=True):
    return {
        "metrics": {"verdict_correct": verdict_correct} if metrics else None,
        "grader_messages": [f"maxFindings: expected at most 10, got {count}"],
    }


def test_measured_max_counts_only_trials_with_the_expected_verdict():
    run = {
        "arms": [
            {
                "label": "baseline",
                "fixtures": [
                    {
                        "stem": "s",
                        "trials": [
                            _trial(True, 10),
                            _trial(False, 99),
                            _trial(None, 98, metrics=False),
                        ],
                    },
                    {"stem": "other", "trials": [_trial(True, 97)]},
                ],
            }
        ]
    }
    assert _measured_max(run, "s") == 10


def test_measured_max_is_none_when_no_trial_has_the_expected_verdict():
    run = {"arms": [{"label": "a", "fixtures": [{"stem": "s", "trials": [_trial(False, 5)]}]}]}
    assert _measured_max(run, "s") is None


def test_measured_run_artifact_is_complete():
    assert _run()["status"] == "complete"


def test_calibration_data_matches_the_branch_the_measured_run_selects():
    run = _run()
    measured = _measured_branch_holds(run)
    all_zero = all(rate == 0 for rate in _arm_pass_rates(run).values())
    assert measured != all_zero
    calibrations = [_entry(stem)["_calibration"] for stem in STEMS]
    if measured:
        assert [c["source"] for c in calibrations] == ["measured"] * len(STEMS)
    else:
        assert [c["source"] for c in calibrations] == ["estimated-by-analogy"] * len(STEMS)
        assert all(c.get("agent_fault", {}).get("reason") for c in calibrations)


@pytest.mark.parametrize("stem", STEMS)
def test_max_findings_cap_brackets_the_measured_maximum(stem):
    run = _run()
    if not _measured_branch_holds(run):
        pytest.skip("no arm passed: caps are estimated, not measured")
    measured_max = _measured_max(run, stem)
    if measured_max is None:
        pytest.skip(f"no trial of {stem} returned the expected verdict")
    cap = _entry(stem)["maxFindings"]
    assert measured_max <= cap <= math.ceil(CAP_HEADROOM * measured_max)


@pytest.mark.parametrize("stem", STEMS)
def test_measured_note_names_the_run_and_the_measured_maximum(stem):
    run = _run()
    if not _measured_branch_holds(run):
        pytest.skip("no arm passed: caps are estimated, not measured")
    note = _entry(stem)["_calibration"]["note"]
    assert RUN_ID in note
    assert f"measured_max {_measured_max(run, stem)}" in note
    assert "seed-derived" not in note
    assert "maxBySeverity omitted" in note


def test_eval_corpus_passes_structural_check():
    problems, _warnings = check_corpus(
        REPO_ROOT / "evals" / "expected", REPO_ROOT / "evals" / "fixtures"
    )
    assert problems == []
