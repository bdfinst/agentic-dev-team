"""Provenance and labels of the three plan-review-acceptance eval entries.

Each entry records where its bounds came from and which contract section names
each expected finding. The clean-username fixture is labelled with what the real
critic returns on it: needs-revision with three blockers.

"Passed" in this module means a trial's verdict equals the expected verdict
(`metrics.verdict_correct`), not that the artifact recorded `outcome == pass`. The
measured maximum is pooled across all three arms of the run. It counts only the
trials whose finding count the grader reported, which is every trial over the
old cap: the count is read from the cap-violation message.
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
NOTE_PATTERN = re.compile(
    r"^Contract: (?P<path>\S+\.md) § (?P<section>[^.]+)\. Flagged: (?P<flagged>[^.]+)\."
)
CLEAN_STEM = "pra-clean-username-rules"
FINDING_IDS = {
    CLEAN_STEM: [
        "length-charset-precedence",
        "taken-vs-invalid-precedence",
        "malformed-username-no-criterion",
    ],
    "pra-weasel-criteria": [
        "weasel-large-history-criterion",
        "date-range-criterion-no-scenario",
        "vague-filter-step-test",
    ],
    "pra-falsifier-gaps": [
        "exhausted-scenario-missing-falsifier",
        "uncapped-scenario-tautological-then",
        "orphan-cache-step",
    ],
}
CLEAN_FINDING_IDS = FINDING_IDS[CLEAN_STEM]
EXHAUSTED_ID = "exhausted-scenario-missing-falsifier"
AGENT_PATH = REPO_ROOT / "plugins" / "dev-team" / "agents" / f"{AGENT}.md"
POOLED_WORDING = "pooled across all three arms"
OVER_CAP_WORDING = "only trials over the old cap"
RUN_ID = "20261205T202401Z-plan-review-acceptance-sonnet-high-aa06"
RUN_PATH = REPO_ROOT / "evals" / "model-effort" / "runs" / f"{RUN_ID}.json"
CAP_HEADROOM = 1.2
FINDING_COUNT = re.compile(r"maxFindings: expected at most \d+, got (\d+)")
CRITIC_PHRASINGS = {
    "length-charset-precedence": "The two criteria overlap and nothing sets precedence",
    "taken-vs-invalid-precedence": "'Matches' is undefined: an invalid name held by a legacy account has no rule",
    "malformed-username-no-criterion": "no error-path criterion for a missing, null, or non-string username",
    "weasel-large-history-criterion": "AC2 says 'appropriately' with no measurable threshold",
    "date-range-criterion-no-scenario": "AC4 date range has no scenario covering from/to",
    "vague-filter-step-test": "Step 2.1 test 'filter works' is a vague assertion",
    EXHAUSTED_ID: "The 'Exhausted coupon' scenario has no falsifier",
    "uncapped-scenario-tautological-then": "The 'Uncapped' scenario Then 'response is not empty' is tautological",
    "orphan-cache-step": "Step 1.2 adds caching that traces to no criterion",
}


def _entry(stem: str) -> dict:
    path = REPO_ROOT / "evals" / "expected" / f"{stem}.json"
    return json.loads(path.read_text())["agents"][AGENT]


def _run() -> dict:
    return json.loads(RUN_PATH.read_text())


def _verdict_correct(trial: dict) -> bool:
    """True when the trial's verdict equals the expected verdict.

    This is `metrics.verdict_correct`, the plan's definition of a pass; it is not
    the artifact's `outcome == pass`, which also demands every other check.
    """
    return bool((trial.get("metrics") or {}).get("verdict_correct"))


def _finding_count(trial: dict) -> int | None:
    for message in trial.get("grader_messages") or []:
        match = FINDING_COUNT.search(message)
        if match:
            return int(match[1])
    return None


def _arm_verdict_correct_rates(run: dict) -> dict[str, float]:
    """Share of each arm's trials with the expected verdict; 0.0 for an arm with none."""
    rates = {}
    for arm in run["arms"]:
        trials = [t for f in arm["fixtures"] for t in f["trials"]]
        rates[arm["label"]] = (
            sum(_verdict_correct(t) for t in trials) / len(trials) if trials else 0.0
        )
    return rates


def _measured_max(run: dict, stem: str) -> int | None:
    """Largest finding count over every arm's expected-verdict trials of `stem`.

    Pooled across all arms. Only a trial whose grader message carries a finding
    count contributes, which means only a trial over the old cap.
    """
    counts = [
        count
        for arm in run["arms"]
        for fixture in arm["fixtures"]
        if fixture["stem"] == stem
        for trial in fixture["trials"]
        if _verdict_correct(trial) and (count := _finding_count(trial)) is not None
    ]
    return max(counts, default=None)


def _measured_branch_holds(run: dict) -> bool:
    return any(rate > 0 for rate in _arm_verdict_correct_rates(run).values())


def _actual(finding_ids: list[str], severity: str = "blocker") -> dict:
    return {
        "verdict": "needs-revision",
        "criteria_issues": [
            {"severity": severity, "issue": CRITIC_PHRASINGS[fid]}
            for fid in finding_ids
        ],
        "scenario_issues": [],
        "missing_scenarios": [],
        "step_issues": [],
    }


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
    headings = {
        line[4:].strip()
        for line in AGENT_PATH.read_text().splitlines()
        if line.startswith("### ")
    }
    sections = [
        re.sub(r"\s*\(.*\)\s*$", "", part.strip())
        for part in match["section"].split(";")
    ]
    assert sections
    assert set(sections) <= headings, sections


def test_clean_username_fixture_is_labelled_needs_revision():
    entry = _entry(CLEAN_STEM)
    assert entry["expectedStatus"] == "needs-revision"
    assert "clean" not in entry
    assert entry.get("maxBySeverity", {}).get("blocker") != 0
    assert [
        expected["id"] for expected in entry["expectedFindingIds"]
    ] == CLEAN_FINDING_IDS


@pytest.mark.parametrize("stem", STEMS)
def test_label_ids_are_the_three_planted_defects(stem):
    ids = [expected["id"] for expected in _entry(stem)["expectedFindingIds"]]
    assert ids == FINDING_IDS[stem]


@pytest.mark.parametrize("stem", STEMS)
def test_label_passes_the_critic_output_naming_all_three_defects(stem):
    assert grade_finding_ids(_entry(stem), _actual(FINDING_IDS[stem])) == []


@pytest.mark.parametrize(
    ("stem", "missing"),
    [(stem, fid) for stem in STEMS for fid in FINDING_IDS[stem]],
)
def test_label_fails_when_one_flagged_finding_is_absent(stem, missing):
    present = [fid for fid in FINDING_IDS[stem] if fid != missing]
    fails = grade_finding_ids(_entry(stem), _actual(present))
    assert len(fails) == 1
    assert missing in fails[0]


@pytest.mark.parametrize("severity", ["warning", "suggestion"])
def test_exhausted_scenario_label_requires_blocker_severity(severity):
    stem = "pra-falsifier-gaps"
    fails = grade_finding_ids(_entry(stem), _actual(FINDING_IDS[stem], severity))
    assert len(fails) == 1
    assert EXHAUSTED_ID in fails[0]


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


def test_arm_with_no_trials_has_a_zero_rate():
    run = {"arms": [{"label": "empty", "fixtures": [{"stem": "s", "trials": []}]}]}
    assert _arm_verdict_correct_rates(run) == {"empty": 0.0}


def test_measured_max_is_none_when_no_trial_has_the_expected_verdict():
    run = {
        "arms": [
            {"label": "a", "fixtures": [{"stem": "s", "trials": [_trial(False, 5)]}]}
        ]
    }
    assert _measured_max(run, "s") is None


def test_measured_run_artifact_is_complete():
    assert _run()["status"] == "complete"


def test_committed_run_selects_the_measured_branch():
    assert _measured_branch_holds(_run())


def test_calibration_data_matches_the_branch_the_measured_run_selects():
    run = _run()
    measured = _measured_branch_holds(run)
    calibrations = [_entry(stem)["_calibration"] for stem in STEMS]
    if measured:
        assert [c["source"] for c in calibrations] == ["measured"] * len(STEMS)
    else:
        assert [c["source"] for c in calibrations] == ["estimated-by-analogy"] * len(
            STEMS
        )
        assert all(c.get("agent_fault", {}).get("reason") for c in calibrations)


@pytest.mark.parametrize("stem", STEMS)
def test_max_findings_cap_brackets_the_measured_maximum(stem):
    run = _run()
    if not _measured_branch_holds(run):
        pytest.skip("no arm passed: caps are estimated, not measured")
    measured_max = _measured_max(run, stem)
    assert measured_max is not None, (
        f"no finding count read for {stem}: the grader message wording or the run schema drifted"
    )
    cap = _entry(stem)["maxFindings"]
    assert measured_max <= cap <= math.ceil(CAP_HEADROOM * measured_max)


@pytest.mark.parametrize("stem", STEMS)
def test_measured_note_names_the_run_and_the_measured_maximum(stem):
    run = _run()
    if not _measured_branch_holds(run):
        pytest.skip("no arm passed: caps are estimated, not measured")
    measured_max = _measured_max(run, stem)
    assert measured_max is not None
    note = _entry(stem)["_calibration"]["note"]
    assert RUN_ID in note
    assert f"measured_max {measured_max}" in note
    assert POOLED_WORDING in note
    assert OVER_CAP_WORDING in note
    assert "seed-derived" not in note
    assert "maxBySeverity omitted" in note


def test_eval_corpus_passes_structural_check():
    problems, _warnings = check_corpus(
        REPO_ROOT / "evals" / "expected", REPO_ROOT / "evals" / "fixtures"
    )
    assert problems == []
