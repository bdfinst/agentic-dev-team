"""Provenance and labels of the three plan-review-acceptance eval entries.

Each entry records where its bounds came from and which contract section names
each expected finding. The username fixture (named `clean` before its labels were
re-derived) is labelled needs-revision; only the missing error-path criterion is
expected at severity blocker, as the contract rates it.

By default the grader joins every string in a finding, echo fields (`criterion`,
`step`, `scenario`) included; an id scoped with `textFields` reads only the named
keys. The weasel and username ids are scoped, so the cross-match tests prove a
generic finding that echoes a planted criterion or step cannot satisfy its id. The
falsifier ids are unscoped: they match any finding on their planted scenario or step.
The phrasings below carry the echo field the real critic adds.

"Passed" in this module means a trial's verdict equals the expected verdict
(`metrics.verdict_correct`), not that the artifact recorded `outcome == pass`. The
measured maximum is pooled across all three arms of the run. It counts only the
expected-verdict trials whose finding count the grader reported, which is every
such trial over the old cap: the count is read from the cap-violation message.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_graders.finding_ids import grade_finding_ids

AGENT = "plan-review-acceptance"
USERNAME_STEM = "pra-clean-username-rules"
WEASEL_STEM = "pra-weasel-criteria"
FALSIFIER_STEM = "pra-falsifier-gaps"
STEMS = [USERNAME_STEM, WEASEL_STEM, FALSIFIER_STEM]
NOTE_PATTERN = re.compile(
    r"^Contract: (?P<path>\S+\.md) § (?P<section>[^.]+)\. Flagged: (?P<flagged>[^.]+)\."
)
FINDING_IDS = {
    USERNAME_STEM: [
        "length-charset-precedence",
        "taken-vs-invalid-precedence",
        "malformed-username-no-criterion",
    ],
    WEASEL_STEM: [
        "weasel-large-history-criterion",
        "date-range-criterion-no-scenario",
        "vague-filter-step-test",
    ],
    FALSIFIER_STEM: [
        "exhausted-scenario-missing-falsifier",
        "uncapped-scenario-tautological-then",
        "orphan-cache-step",
    ],
}
USERNAME_FINDING_IDS = FINDING_IDS[USERNAME_STEM]
EXHAUSTED_ID = "exhausted-scenario-missing-falsifier"
HEADING_PREFIX = "### "
POOLED_WORDING = "pooled across all three arms"
SEVERITY_OMITTED_WORDING = "maxBySeverity omitted"
STALE_SOURCE_WORDING = "seed-derived"
OVER_CAP_WORDING = "only expected-verdict trials over the old cap"
RUN_ID = "20261205T202401Z-plan-review-acceptance-sonnet-high-aa06"
RUN_PATH = REPO_ROOT / "evals" / "model-effort" / "runs" / f"{RUN_ID}.json"
CAP_HEADROOM = 1.2
MEASURED_MAX_PATTERN = re.compile(r"\bmeasured_max (\d+)\b")
CAP_PATTERN = re.compile(r"= (\d+)\b")
FINDING_COUNT_PATTERN = re.compile(r"maxFindings: expected at most \d+, got (\d+)")
AC_TEXT = {
    USERNAME_STEM: {
        "AC1": "AC1: A username of 3 to 20 characters drawn only from `a-z`, `0-9`, and `_` is accepted and the account is created (HTTP 201).",
        "AC2": "AC2: A username shorter than 3 characters (including the empty string) or longer than 20 characters is rejected with HTTP 422 and error code `USERNAME_LENGTH`; no account is created.",
        "AC4": "AC4: A username that matches an existing username is rejected with HTTP 409 and error code `USERNAME_TAKEN`; the existing account is unchanged.",
    },
    WEASEL_STEM: {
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
            "criterion": AC_TEXT[WEASEL_STEM]["AC2"],
            "issue": "AC2 says 'appropriately' with no measurable threshold",
        },
    ),
    "date-range-criterion-no-scenario": (
        "missing_scenarios",
        {
            "description": "No scenario covers the date range filter",
            "criterion": AC_TEXT[WEASEL_STEM]["AC4"],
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
    WEASEL_STEM: (
        {
            "criteria_issues": [
                {
                    "criterion": AC_TEXT[WEASEL_STEM]["AC3"],
                    "issue": "The 403 body is not specified",
                    "severity": "warning",
                },
                {
                    "criterion": AC_TEXT[WEASEL_STEM]["AC4"],
                    "issue": "The time zone of the ISO dates is not stated",
                    "severity": "warning",
                },
                {
                    "criterion": AC_TEXT[WEASEL_STEM]["AC4"],
                    "issue": "The behavior when from is after to is unspecified",
                    "severity": "warning",
                },
                {
                    "criterion": AC_TEXT[WEASEL_STEM]["AC2"],
                    "issue": "AC2 names no status code",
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
                    "issue": "The refactor note covers AC4 but is vague about the helper",
                },
            ],
            "missing_scenarios": [
                {
                    "description": "A request by an unauthenticated visitor",
                    "criterion": AC_TEXT[WEASEL_STEM]["AC3"],
                }
            ],
        },
        FINDING_IDS[WEASEL_STEM],
    ),
    FALSIFIER_STEM: (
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
        FINDING_IDS[FALSIFIER_STEM],
    ),
}


def _load_expected_entry(stem: str) -> dict:
    path = REPO_ROOT / "evals" / "expected" / f"{stem}.json"
    return json.loads(path.read_text())["agents"][AGENT]


def _load_run_artifact() -> dict:
    return json.loads(RUN_PATH.read_text())


def _verdict_correct(trial: dict) -> bool:
    """True when the trial's verdict equals the expected verdict.

    This is `metrics.verdict_correct`, the plan's definition of a pass; it is not
    the artifact's `outcome == pass`, which also demands every other check.
    """
    return bool((trial.get("metrics") or {}).get("verdict_correct"))


def _finding_count(trial: dict) -> int | None:
    for message in trial.get("grader_messages") or []:
        match = FINDING_COUNT_PATTERN.search(message)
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


def _run_has_verdict_correct_arm(run: dict) -> bool:
    return any(rate > 0 for rate in _arm_verdict_correct_rates(run).values())


def _build_critic_output(finding_ids: list[str], severity: str = "blocker") -> dict:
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
    entry = _load_expected_entry(stem)
    match = NOTE_PATTERN.match(entry["_calibration"]["note"])
    assert match, entry["_calibration"]["note"]
    flagged = [part.strip() for part in match["flagged"].split(";")]
    assert flagged
    assert flagged == [expected["id"] for expected in entry["expectedFindingIds"]]


@pytest.mark.parametrize("stem", STEMS)
def test_calibration_note_names_an_existing_contract(stem):
    match = NOTE_PATTERN.match(_load_expected_entry(stem)["_calibration"]["note"])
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


@pytest.mark.parametrize("stem", STEMS)
def test_every_pra_fixture_is_labelled_needs_revision(stem):
    assert _load_expected_entry(stem)["expectedStatus"] == "needs-revision"


@pytest.mark.parametrize("stem", STEMS)
def test_label_ids_are_the_three_planted_defects(stem):
    ids = [
        expected["id"] for expected in _load_expected_entry(stem)["expectedFindingIds"]
    ]
    assert ids == FINDING_IDS[stem]


@pytest.mark.parametrize("stem", STEMS)
def test_label_passes_the_critic_output_naming_all_three_defects(stem):
    assert (
        grade_finding_ids(
            _load_expected_entry(stem), _build_critic_output(FINDING_IDS[stem])
        )
        == []
    )


@pytest.mark.parametrize(
    ("stem", "missing"),
    [(stem, fid) for stem in STEMS for fid in FINDING_IDS[stem]],
)
def test_label_fails_when_one_flagged_finding_is_absent(stem, missing):
    present = [fid for fid in FINDING_IDS[stem] if fid != missing]
    fails = grade_finding_ids(_load_expected_entry(stem), _build_critic_output(present))
    assert len(fails) == 1
    assert missing in fails[0]


@pytest.mark.parametrize("severity", ["warning", "suggestion"])
@pytest.mark.parametrize(
    ("stem", "blocker_id"),
    [
        (FALSIFIER_STEM, EXHAUSTED_ID),
        (USERNAME_STEM, "malformed-username-no-criterion"),
    ],
)
def test_label_requires_blocker_severity_where_the_contract_rates_a_blocker(
    stem, blocker_id, severity
):
    fails = grade_finding_ids(
        _load_expected_entry(stem), _build_critic_output(FINDING_IDS[stem], severity)
    )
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
    fails = grade_finding_ids(_load_expected_entry(stem), actual)
    assert any(finding_id in fail for fail in fails), finding_id


@pytest.mark.parametrize("stem", [USERNAME_STEM, WEASEL_STEM])
def test_echoed_criterion_text_matches_the_fixture_plan(stem):
    plan = (REPO_ROOT / "evals" / "fixtures" / stem / "plan.md").read_text()
    section = plan.split("\n## Acceptance Criteria\n", 1)[1].split("\n## ", 1)[0]
    criteria = {line.removeprefix("- [ ] ") for line in section.splitlines()}
    assert AC_TEXT[stem]
    for text in AC_TEXT[stem].values():
        assert text in criteria, text


def _make_trial(verdict_correct, count, *, has_metrics=True):
    return {
        "metrics": {"verdict_correct": verdict_correct} if has_metrics else None,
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
                            _make_trial(True, 10),
                            _make_trial(False, 99),
                            _make_trial(None, 98, has_metrics=False),
                        ],
                    },
                    {"stem": "other", "trials": [_make_trial(True, 97)]},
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
                    {"stem": "s", "trials": [under_cap, _make_trial(True, 7)]}
                ],
            }
        ]
    }
    assert _measured_max(run, "s") == 7


def test_measured_max_is_none_when_no_trial_has_the_expected_verdict():
    assert _measured_max(_RUN_WITHOUT_VERDICT_CORRECT_ARM, "s") is None


def test_measured_run_artifact_is_complete():
    assert _load_run_artifact()["status"] == "complete"


def test_committed_run_has_a_verdict_correct_arm():
    assert _run_has_verdict_correct_arm(_load_run_artifact())


def _calibration_matches_run(run: dict, calibration: dict) -> bool:
    """The re-run ends in exactly one branch: measured caps, or a recorded agent fault."""
    if _run_has_verdict_correct_arm(run):
        return calibration.get("source") == "measured"
    return calibration.get("source") == "estimated-by-analogy" and bool(
        (calibration.get("agent_fault") or {}).get("reason")
    )


@pytest.mark.parametrize("stem", STEMS)
def test_calibration_matches_the_branch_the_committed_run_selects(stem):
    calibration = _load_expected_entry(stem)["_calibration"]
    assert _calibration_matches_run(_load_run_artifact(), calibration)


def _run_of(*trials, label="a", stem="s"):
    return {
        "arms": [{"label": label, "fixtures": [{"stem": stem, "trials": list(trials)}]}]
    }


_RUN_WITH_VERDICT_CORRECT_ARM = _run_of(_make_trial(True, 5))
_RUN_WITHOUT_VERDICT_CORRECT_ARM = _run_of(_make_trial(False, 5))


@pytest.mark.parametrize(
    ("run", "calibration", "holds"),
    [
        (_RUN_WITH_VERDICT_CORRECT_ARM, {"source": "measured"}, True),
        (_RUN_WITH_VERDICT_CORRECT_ARM, {"source": "estimated-by-analogy"}, False),
        (
            _RUN_WITHOUT_VERDICT_CORRECT_ARM,
            {"source": "estimated-by-analogy", "agent_fault": {"reason": "all arms 0"}},
            True,
        ),
        (_RUN_WITHOUT_VERDICT_CORRECT_ARM, {"source": "estimated-by-analogy"}, False),
        (_RUN_WITHOUT_VERDICT_CORRECT_ARM, {"source": "measured"}, False),
    ],
)
def test_the_calibration_branch_rule_accepts_exactly_one_branch(
    run, calibration, holds
):
    assert _calibration_matches_run(run, calibration) is holds


def _measured_max_or_skip(stem):
    """The pooled measured max for `stem`; skips when no arm reached the verdict, fails on a drifted run."""
    run = _load_run_artifact()
    if not _run_has_verdict_correct_arm(run):
        pytest.skip("no arm reached the expected verdict: the caps stay seed-derived")
    measured_max = _measured_max(run, stem)
    assert measured_max is not None, (
        f"no finding count read for {stem}: the grader message wording or the run schema drifted"
    )
    return measured_max


@pytest.mark.parametrize("stem", STEMS)
def test_max_findings_cap_is_between_the_measured_maximum_and_its_headroom(stem):
    measured_max = _measured_max_or_skip(stem)
    cap = _load_expected_entry(stem)["maxFindings"]
    upper = math.ceil(CAP_HEADROOM * measured_max)
    assert cap >= measured_max, (
        f"{stem}: cap {cap} is below measured_max {measured_max}"
    )
    assert cap <= upper, (
        f"{stem}: cap {cap} exceeds {CAP_HEADROOM}x measured_max ({upper})"
    )


@pytest.mark.parametrize("stem", STEMS)
def test_note_states_the_measured_maximum_and_the_cap_it_set(stem):
    measured_max = _measured_max_or_skip(stem)
    entry = _load_expected_entry(stem)
    note = entry["_calibration"]["note"]
    assert [int(n) for n in MEASURED_MAX_PATTERN.findall(note)] == [measured_max], note
    assert [int(n) for n in CAP_PATTERN.findall(note)] == [entry["maxFindings"]], note


@pytest.mark.parametrize("stem", STEMS)
@pytest.mark.parametrize(
    "fragment",
    [RUN_ID, POOLED_WORDING, OVER_CAP_WORDING, SEVERITY_OMITTED_WORDING],
)
def test_note_records_the_provenance_fragment(stem, fragment):
    assert fragment in _load_expected_entry(stem)["_calibration"]["note"]


@pytest.mark.parametrize("stem", STEMS)
def test_note_does_not_claim_seed_derived_caps(stem):
    assert (
        STALE_SOURCE_WORDING not in _load_expected_entry(stem)["_calibration"]["note"]
    )


def test_the_corpus_validator_accepts_the_committed_expected_entries():
    result = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "eval_grade.py"),
            "--check-corpus",
        ],
        capture_output=True,
        text=True,
        check=False,
        cwd=REPO_ROOT,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_finding_on_the_sibling_precedence_defect_does_not_satisfy_the_length_charset_id():
    sibling = {
        "verdict": "needs-revision",
        "criteria_issues": [
            {
                "criterion": AC_TEXT[USERNAME_STEM]["AC4"],
                "issue": "Which rule wins when a legacy invalid name is also taken: uniqueness against charset is undefined",
                "severity": "blocker",
            }
        ],
    }
    fails = grade_finding_ids(_load_expected_entry(USERNAME_STEM), sibling)
    assert any("length-charset-precedence" in fail for fail in fails)
    assert not any("taken-vs-invalid-precedence" in fail for fail in fails)


def _echo_values(stem):
    """Every scenario or step name a critic output for `stem` echoes from its plan."""
    outputs = [GENERIC_OUTPUTS[stem][0]]
    outputs += [_build_critic_output([fid]) for fid in FINDING_IDS[stem]]
    for output in outputs:
        for field in ("scenario_issues", "step_issues"):
            for finding in output.get(field, []):
                name = finding.get("scenario") or finding.get("step")
                assert name, f"{field} finding names no scenario or step: {finding}"
                yield name


@pytest.mark.parametrize("stem", STEMS)
def test_echoed_scenario_and_step_names_match_the_fixture_plan(stem):
    plan = (REPO_ROOT / "evals" / "fixtures" / stem / "plan.md").read_text()
    for name in _echo_values(stem):
        assert name in plan, name


def test_cap_bound_checks_skip_when_every_arm_stays_at_zero(monkeypatch):
    monkeypatch.setattr(
        sys.modules[__name__],
        "_load_run_artifact",
        lambda: _RUN_WITHOUT_VERDICT_CORRECT_ARM,
    )
    with pytest.raises(pytest.skip.Exception):
        _measured_max_or_skip(STEMS[0])


def _entry_of(stem: str, finding_id: str) -> dict:
    entries = _load_expected_entry(stem)["expectedFindingIds"]
    return next(entry for entry in entries if entry["id"] == finding_id)


def _grade_single_finding(
    stem: str, finding_id: str, field: str, finding: dict
) -> list[str]:
    """Grade an output holding only `finding` against only the `finding_id` entry."""
    spec = {
        **_load_expected_entry(stem),
        "expectedFindingIds": [_entry_of(stem, finding_id)],
    }
    # Always blocker, so a severityAnyOf constraint can never cause a miss on its own.
    actual = {"verdict": "needs-revision", field: [{**finding, "severity": "blocker"}]}
    return grade_finding_ids(spec, actual)


def _misses(fails: list[str], finding_id: str) -> bool:
    """Whether `fails` holds the grader's own miss for `finding_id`."""
    return any(f"no finding matches {finding_id!r}" in fail for fail in fails)


# Pinned here, not read from the label files: a parametrization built from the
# labels would drop the case the moment its scoping key were deleted.
SCOPED_IDS = [
    (stem, finding_id)
    for stem in (USERNAME_STEM, WEASEL_STEM)
    for finding_id in FINDING_IDS[stem]
]


@pytest.mark.parametrize(("stem", "finding_id"), SCOPED_IDS)
def test_each_text_scoped_id_ignores_its_keywords_outside_the_named_text_keys(
    stem, finding_id
):
    field, finding = CRITIC_FINDINGS[finding_id]
    assert _grade_single_finding(stem, finding_id, field, finding) == []
    text_keys = _entry_of(stem, finding_id).get("textFields")
    assert text_keys, f"{finding_id} must scope its keywords with textFields"
    # The keyword text moves to a key no id names in textFields, so only the
    # scoping can make the entry ignore it.
    echoed = {k: v for k, v in finding.items() if k not in text_keys}
    echoed["echo"] = " ".join(str(finding[k]) for k in text_keys if k in finding)
    echoed.update({k: "unrelated" for k in text_keys})
    assert _misses(_grade_single_finding(stem, finding_id, field, echoed), finding_id)


@pytest.mark.parametrize(("stem", "finding_id"), SCOPED_IDS)
def test_each_field_scoped_id_ignores_a_finding_under_another_output_key(
    stem, finding_id
):
    _field, finding = CRITIC_FINDINGS[finding_id]
    scoped_to = _entry_of(stem, finding_id).get("fields")
    assert scoped_to, f"{finding_id} must scope its match with fields"
    other = next(
        f for f in _load_expected_entry(stem)["findingFields"] if f not in scoped_to
    )
    assert _grade_single_finding(stem, finding_id, scoped_to[0], finding) == []
    assert _misses(_grade_single_finding(stem, finding_id, other, finding), finding_id)


def test_a_missing_scenario_for_another_criterion_does_not_satisfy_the_date_range_id():
    finding = {
        "description": "No scenario covers the order status column",
        "criterion": AC_TEXT[WEASEL_STEM]["AC1"],
    }
    fails = _grade_single_finding(
        WEASEL_STEM, "date-range-criterion-no-scenario", "missing_scenarios", finding
    )
    assert _misses(fails, "date-range-criterion-no-scenario")


def test_a_contract_shaped_missing_scenario_without_a_gap_word_satisfies_the_date_range_id():
    finding = {
        "description": "Date range filter limits rows to orders placed between inclusive from/to dates",
        "criterion": "other",
    }
    fails = _grade_single_finding(
        WEASEL_STEM, "date-range-criterion-no-scenario", "missing_scenarios", finding
    )
    assert not _misses(fails, "date-range-criterion-no-scenario")
