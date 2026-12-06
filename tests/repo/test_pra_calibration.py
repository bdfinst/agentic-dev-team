"""Provenance and labels of the three plan-review-acceptance eval entries.

Each entry records where its bounds came from and which contract section names
each expected finding. The username fixture (named `clean` before its labels were
re-derived) is labelled needs-revision; only the missing error-path criterion is
expected at severity blocker, as the contract rates it.

The grader joins every string in a finding, echo fields (`criterion`, `step`,
`scenario`) included. The phrasings below carry the echo field the real critic
adds, and the cross-match tests prove a generic finding on an unplanted step or
criterion cannot satisfy a planted defect's id through that echo.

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
USERNAME_STEM = "pra-clean-username-rules"
FINDING_IDS = {
    USERNAME_STEM: [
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
USERNAME_FINDING_IDS = FINDING_IDS[USERNAME_STEM]
EXHAUSTED_ID = "exhausted-scenario-missing-falsifier"
HEADING_PREFIX = "### "
POOLED_WORDING = "pooled across all three arms"
OVER_CAP_WORDING = "only trials over the old cap"
RUN_ID = "20261205T202401Z-plan-review-acceptance-sonnet-high-aa06"
RUN_PATH = REPO_ROOT / "evals" / "model-effort" / "runs" / f"{RUN_ID}.json"
CAP_HEADROOM = 1.2
MEASURED_MAX_IN_NOTE = re.compile(r"\bmeasured_max (\d+)\b")
CAP_IN_NOTE = re.compile(r"= (\d+)\b")
FINDING_COUNT = re.compile(r"maxFindings: expected at most \d+, got (\d+)")
AC_TEXT = {
    USERNAME_STEM: {
        "AC1": "AC1: A username of 3 to 20 characters drawn only from `a-z`, `0-9`, and `_` is accepted and the account is created (HTTP 201).",
        "AC2": "AC2: A username shorter than 3 characters (including the empty string) or longer than 20 characters is rejected with HTTP 422 and error code `USERNAME_LENGTH`; no account is created.",
        "AC4": "AC4: A username that matches an existing username is rejected with HTTP 409 and error code `USERNAME_TAKEN`; the existing account is unchanged.",
    },
    "pra-weasel-criteria": {
        "AC1": "AC1: `GET /stores/{id}/orders.csv` returns `text/csv` with one header row and one row per order, columns `order_id,placed_at,total,status`.",
        "AC2": "AC2: The export handles large order histories appropriately.",
        "AC3": "AC3: A user who does not own the store receives HTTP 403 and no CSV body.",
        "AC4": "AC4: A date range filter (`from`, `to`, ISO dates, inclusive) limits the rows to orders placed in that range.",
    },
}
# Each planted defect as the critic reports it: (output field, finding with its echo field).
CRITIC_FINDINGS = {
    "length-charset-precedence": (
        "criteria_issues",
        {
            "criterion": AC_TEXT[USERNAME_STEM]["AC2"],
            "issue": "Nothing says which wins between the length rule and the charset rule",
        },
    ),
    "taken-vs-invalid-precedence": (
        "criteria_issues",
        {
            "criterion": AC_TEXT[USERNAME_STEM]["AC4"],
            "issue": "An invalid name held by a legacy account has no precedence rule: uniqueness against charset is undefined",
        },
    ),
    "malformed-username-no-criterion": (
        "criteria_issues",
        {
            "criterion": AC_TEXT[USERNAME_STEM]["AC1"],
            "issue": "no error-path criterion for a malformed username: null or not a string",
        },
    ),
    "weasel-large-history-criterion": (
        "criteria_issues",
        {
            "criterion": AC_TEXT["pra-weasel-criteria"]["AC2"],
            "issue": "AC2 says 'appropriately' with no measurable threshold",
        },
    ),
    "date-range-criterion-no-scenario": (
        "missing_scenarios",
        {
            "description": "No scenario covers the date range filter",
            "criterion": AC_TEXT["pra-weasel-criteria"]["AC4"],
        },
    ),
    "vague-filter-step-test": (
        "step_issues",
        {
            "step": "Step 2.1: Filter by from/to",
            "issue": "Step 2.1 test 'Test that the filter works' is a vague assertion",
        },
    ),
    EXHAUSTED_ID: (
        "scenario_issues",
        {
            "scenario": "Exhausted coupon is rejected",
            "issue": "Falsifier: slice 1: the 'Exhausted coupon' scenario has no falsifier",
        },
    ),
    "uncapped-scenario-tautological-then": (
        "scenario_issues",
        {
            "scenario": "Uncapped coupon",
            "issue": "The 'Uncapped' scenario Then 'response is not empty' is tautological",
        },
    ),
    "orphan-cache-step": (
        "step_issues",
        {
            "step": "Step 1.2: Cache coupon lookups",
            "issue": "Step 1.2 adds caching that traces to no criterion",
        },
    ),
}
# A critic output holding only findings on parts of the plan that are not the
# planted defects, with the ids it must not satisfy.
GENERIC_OUTPUTS = {
    USERNAME_STEM: (
        {
            "criteria_issues": [
                {
                    "criterion": AC_TEXT[USERNAME_STEM]["AC4"],
                    "issue": "Case-insensitive comparison of names is not stated",
                    "severity": "blocker",
                }
            ],
            "step_issues": [
                {
                    "step": "Step 1.1: Length and charset rules",
                    "issue": "The refactor note names no concrete change",
                },
                {
                    "step": "Step 1.2: Wire validation and uniqueness into the handler",
                    "issue": "The commit message does not name the endpoint",
                },
            ],
            "missing_scenarios": [
                {
                    "description": "A sign-up request with no email field",
                    "criterion": AC_TEXT[USERNAME_STEM]["AC1"],
                }
            ],
        },
        USERNAME_FINDING_IDS,
    ),
    "pra-weasel-criteria": (
        {
            "criteria_issues": [
                {
                    "criterion": AC_TEXT["pra-weasel-criteria"]["AC3"],
                    "issue": "The 403 body is not specified",
                    "severity": "warning",
                },
                {
                    "criterion": AC_TEXT["pra-weasel-criteria"]["AC4"],
                    "issue": "The time zone of the ISO dates is not stated",
                    "severity": "warning",
                },
            ],
            "step_issues": [
                {
                    "step": "Step 1.2: Route with ownership check",
                    "issue": "The commit message does not name the endpoint",
                },
                {
                    "step": "Step 2.1: Filter by from/to",
                    "issue": "The refactor note covers AC4 but names no concrete change",
                },
            ],
            "missing_scenarios": [
                {
                    "description": "A request by an unauthenticated visitor",
                    "criterion": AC_TEXT["pra-weasel-criteria"]["AC3"],
                }
            ],
        },
        FINDING_IDS["pra-weasel-criteria"],
    ),
    "pra-falsifier-gaps": (
        {
            "scenario_issues": [
                {
                    "scenario": "Last available use is accepted",
                    "issue": "Falsifier: slice 1: the falsifier restates the Then clause",
                    "severity": "warning",
                }
            ],
            "step_issues": [
                {
                    "step": "Step 2.1: Reject repeat redemptions",
                    "issue": "The refactor names no concrete change",
                }
            ],
        },
        FINDING_IDS["pra-falsifier-gaps"],
    ),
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
    """A critic output reporting `finding_ids`; severity goes on findings that carry one."""
    actual = {
        "verdict": "needs-revision",
        "criteria_issues": [],
        "scenario_issues": [],
        "missing_scenarios": [],
        "step_issues": [],
    }
    for fid in finding_ids:
        field, finding = CRITIC_FINDINGS[fid]
        if field in ("criteria_issues", "scenario_issues"):
            finding = {**finding, "severity": severity}
        actual[field].append(finding)
    return actual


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
        line.removeprefix(HEADING_PREFIX).strip()
        for line in (REPO_ROOT / match["path"]).read_text().splitlines()
        if line.startswith(HEADING_PREFIX)
    }
    sections = [
        re.sub(r"\s*\(.*\)\s*$", "", part.strip())
        for part in match["section"].split(";")
    ]
    assert sections
    assert set(sections) <= headings, sections


def test_username_fixture_is_labelled_needs_revision():
    entry = _entry(USERNAME_STEM)
    assert entry["expectedStatus"] == "needs-revision"
    assert "clean" not in entry
    assert entry.get("maxBySeverity", {}).get("blocker") != 0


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
@pytest.mark.parametrize(
    ("stem", "blocker_id"),
    [("pra-falsifier-gaps", EXHAUSTED_ID), (USERNAME_STEM, "malformed-username-no-criterion")],
)
def test_label_requires_blocker_severity_where_the_contract_rates_a_blocker(
    stem, blocker_id, severity
):
    fails = grade_finding_ids(_entry(stem), _actual(FINDING_IDS[stem], severity))
    assert len(fails) == 1
    assert blocker_id in fails[0]


@pytest.mark.parametrize(
    ("stem", "finding_id"),
    [(stem, fid) for stem in STEMS for fid in GENERIC_OUTPUTS[stem][1]],
)
def test_generic_findings_on_unplanted_parts_do_not_satisfy_the_planted_ids(
    stem, finding_id
):
    actual = {"verdict": "needs-revision", **GENERIC_OUTPUTS[stem][0]}
    fails = grade_finding_ids(_entry(stem), actual)
    assert any(finding_id in fail for fail in fails), finding_id


@pytest.mark.parametrize("stem", ["pra-clean-username-rules", "pra-weasel-criteria"])
def test_echoed_criterion_text_matches_the_fixture_plan(stem):
    plan = (REPO_ROOT / "evals" / "fixtures" / stem / "plan.md").read_text()
    for text in AC_TEXT[stem].values():
        assert f"- [ ] {text}" in plan, text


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


def test_measured_max_ignores_a_trial_with_no_finding_count():
    under_cap = {"metrics": {"verdict_correct": True}, "grader_messages": []}
    run = {
        "arms": [
            {
                "label": "a",
                "fixtures": [
                    {"stem": "s", "trials": [under_cap, _trial(True, 7)]}
                ],
            }
        ]
    }
    assert _measured_max(run, "s") == 7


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


@pytest.mark.parametrize("stem", STEMS)
def test_calibration_source_is_measured(stem):
    assert _entry(stem)["_calibration"]["source"] == "measured"


@pytest.mark.parametrize("stem", STEMS)
def test_measured_note_names_the_run_and_the_measured_maximum(stem):
    measured_max = _measured_max(_run(), stem)
    assert measured_max is not None, (
        f"no finding count read for {stem}: the grader message wording or the run schema drifted"
    )
    note = _entry(stem)["_calibration"]["note"]
    assert RUN_ID in note
    cap = math.ceil(CAP_HEADROOM * measured_max)
    assert [int(n) for n in MEASURED_MAX_IN_NOTE.findall(note)] == [measured_max]
    assert [int(n) for n in CAP_IN_NOTE.findall(note)] == [cap]
    assert _entry(stem)["maxFindings"] == cap
    assert POOLED_WORDING in note
    assert OVER_CAP_WORDING in note
    assert "seed-derived" not in note
    assert "maxBySeverity omitted" in note


def test_a_finding_on_the_sibling_precedence_defect_does_not_satisfy_the_length_charset_id():
    sibling = {
        "verdict": "needs-revision",
        "criteria_issues": [
            {
                "criterion": AC_TEXT[USERNAME_STEM]["AC4"],
                "issue": "Which rule wins when a legacy invalid name is also taken, both rules apply",
                "severity": "blocker",
            }
        ],
    }
    fails = grade_finding_ids(_entry(USERNAME_STEM), sibling)
    assert any("length-charset-precedence" in fail for fail in fails)
    assert not any("taken-vs-invalid-precedence" in fail for fail in fails)
