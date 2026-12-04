"""The stress-matrix verdict (model_effort.verdict): downgrade, upgrade or keep, with a reason."""

from __future__ import annotations

import dataclasses

import _model_effort_gate as gate
import ab_harness_path  # noqa: F401  (puts the harness on sys.path first)
import pytest
from ab_results import trial_result
from model_effort import fixtures as fixture_resolution
from model_effort import run_types
from model_effort.arm import BASELINE_LABEL, Arm
from model_effort.grader_config import DEFAULT_GRADING, AgentGrading, GraderKind
from model_effort.outcome import Outcome
from model_effort.run_status import AbortReason
from model_effort.stress_arms import STEP_DOWN_LABEL, STEP_UP_LABEL
from model_effort.verdict import (
    DECISION_DOWNGRADE,
    DECISION_KEEP,
    DECISION_UPGRADE,
    RECALL_GAP_EXCLUDED_AGENTS,
    ArmTally,
    FixtureTally,
    decide,
    stress_verdict,
    tally,
    verdict_dict,
)

TRIALS = 4
FINDING = "planted-defect"
CLEAN = "clean-file"


def fixture_tally(
    stem,
    expected_clean,
    trials,
    recall_hits,
    *,
    passes=None,
    verdict_hits=None,
    cap_violations=0,
):
    """A FixtureTally. A trial over a cap is not a whole-trial pass, so `passes` defaults to
    `recall_hits` less the cap violations, not below 0; `verdict_hits` defaults to `recall_hits`."""
    return FixtureTally(
        stem,
        expected_clean,
        trials,
        max(0, recall_hits - cap_violations) if passes is None else passes,
        recall_hits=recall_hits,
        verdict_hits=recall_hits if verdict_hits is None else verdict_hits,
        cap_violations=cap_violations,
    )


def _tally(
    label: str,
    finding_passes: int,
    *,
    false_positives: int = 0,
    ungraded: dict[str, int] | None = None,
    extra_findings: dict[str, int] | None = None,
    model: str = "sonnet",
    effort: str = "high",
) -> ArmTally:
    findings = {FINDING: finding_passes, **(extra_findings or {})}
    return ArmTally(
        label=label,
        model=model,
        effort=effort,
        fixtures=(
            *(
                fixture_tally(stem, False, TRIALS, passes)
                for stem, passes in findings.items()
            ),
            fixture_tally(CLEAN, True, TRIALS, TRIALS - false_positives),
        ),
        clean_false_positives=false_positives,
        ungraded=ungraded or {},
    )


def _current(passes: int = 2, **kwargs) -> ArmTally:
    return _tally(BASELINE_LABEL, passes, **kwargs)


def _down(passes: int = 2, **kwargs) -> ArmTally:
    return _tally(STEP_DOWN_LABEL, passes, model="haiku", **kwargs)


def _up(passes: int = 0, **kwargs) -> ArmTally:
    return _tally(STEP_UP_LABEL, passes, model="opus", **kwargs)


# --- downgrade (recall, clean-fixture false positives, parse) -------------------


def test_equal_recall_no_extra_false_positive_and_full_parse_downgrades():
    verdict = decide(_current(2), _down(2), _up(0))

    assert verdict.decision == DECISION_DOWNGRADE
    assert verdict.arm_label == STEP_DOWN_LABEL
    assert (verdict.model, verdict.effort) == ("haiku", "high")


def test_one_trial_less_recall_keeps():
    verdict = decide(_current(3), _down(2), _up(0))

    assert verdict.decision == DECISION_KEEP
    assert "recall 2/4 below the current tier's 3/4" in verdict.reason


def test_one_extra_clean_fixture_false_positive_keeps():
    verdict = decide(
        _current(2, false_positives=1), _down(2, false_positives=2), _up(0)
    )

    assert verdict.decision == DECISION_KEEP
    assert (
        "2 clean-fixture false positives, above the current tier's 1" in verdict.reason
    )


def test_equal_false_positives_still_downgrade():
    verdict = decide(
        _current(2, false_positives=1), _down(2, false_positives=1), _up(0)
    )

    assert verdict.decision == DECISION_DOWNGRADE


def test_one_unparsed_output_keeps_even_with_better_recall():
    verdict = decide(
        _current(2), _down(4, ungraded={Outcome.PARSE_FAILURE.value: 1}), _up(0)
    )

    assert verdict.decision == DECISION_KEEP
    assert "1 trial(s) with no gradeable output (parse_failure 1)" in verdict.reason


def test_a_timeout_in_the_lower_arm_also_blocks_the_downgrade():
    verdict = decide(_current(2), _down(2, ungraded={Outcome.TIMEOUT.value: 1}), None)

    assert verdict.decision == DECISION_KEEP
    assert "timeout 1" in verdict.reason


def test_no_step_down_arm_keeps_with_that_reason():
    verdict = decide(_current(2), None, _up(0))

    assert verdict.decision == DECISION_KEEP
    assert (
        "no step-down arm: sonnet/high has no lower rung on the model or effort ladder"
        in verdict.reason
    )


def test_no_arm_either_way_keeps_and_names_both_missing_arms():
    verdict = decide(_current(2), None, None)

    assert verdict.decision == DECISION_KEEP
    assert verdict.downgrade_passes is False
    assert verdict.downgrade_reason == (
        "no step-down arm: sonnet/high has no lower rung on the model or effort ladder"
    )
    assert verdict.upgrade_reason == (
        "no step-up arm: sonnet/high has no higher rung on the model or effort ladder"
    )
    assert verdict.reason == (
        f"downgrade: {verdict.downgrade_reason}. upgrade: {verdict.upgrade_reason}"
    )


def _single_fixture(label: str, model: str, passes: int, trials: int) -> ArmTally:
    return ArmTally(
        label, model, "high", (fixture_tally(FINDING, False, trials, passes),), 0, {}
    )


@pytest.mark.parametrize(
    ("lower", "current", "decision"),
    [
        # 1/2 is a higher rate than 2/5 although it is fewer passes.
        ((1, 2), (2, 5), DECISION_DOWNGRADE),
        # 2/5 is a lower rate than 1/2 although it is more passes.
        ((2, 5), (1, 2), DECISION_KEEP),
        ((1, 2), (2, 4), DECISION_DOWNGRADE),
    ],
)
def test_recall_compares_rates_not_counts(lower, current, decision):
    verdict = decide(
        _single_fixture(BASELINE_LABEL, "sonnet", *current),
        _single_fixture(STEP_DOWN_LABEL, "haiku", *lower),
        None,
    )

    assert verdict.decision == decision


# --- upgrade (higher tier catches what the current tier always misses) ----------


def test_higher_tier_passing_exactly_half_its_trials_on_a_finding_current_always_misses_upgrades():
    verdict = decide(_current(0), _down(0), _up(TRIALS // 2))

    assert verdict.decision == DECISION_UPGRADE
    assert verdict.arm_label == STEP_UP_LABEL
    assert verdict.upgrade_findings == (FINDING,)
    assert (verdict.model, verdict.effort) == ("opus", "high")


def test_higher_tier_passing_just_under_half_does_not_upgrade():
    verdict = decide(_current(0), None, _up(TRIALS // 2 - 1))

    assert verdict.decision == DECISION_KEEP
    assert verdict.upgrade_findings == ()


def test_current_tier_catching_the_finding_once_blocks_the_upgrade():
    verdict = decide(_current(1), None, _up(TRIALS))

    assert verdict.decision == DECISION_KEEP


def test_odd_trial_count_needs_more_than_the_lower_half():
    odd = 5
    current = ArmTally(
        BASELINE_LABEL,
        "sonnet",
        "high",
        (fixture_tally(FINDING, False, odd, 0),),
        0,
        {},
    )
    up_two = ArmTally(
        STEP_UP_LABEL, "opus", "high", (fixture_tally(FINDING, False, odd, 2),), 0, {}
    )
    up_three = ArmTally(
        STEP_UP_LABEL, "opus", "high", (fixture_tally(FINDING, False, odd, 3),), 0, {}
    )

    assert decide(current, None, up_two).decision == DECISION_KEEP
    assert decide(current, None, up_three).decision == DECISION_UPGRADE


def test_a_clean_fixture_is_never_an_upgrade_finding():
    current = ArmTally(
        BASELINE_LABEL, "sonnet", "high", (fixture_tally(CLEAN, True, 4, 0),), 4, {}
    )
    up = ArmTally(
        STEP_UP_LABEL, "opus", "high", (fixture_tally(CLEAN, True, 4, 4),), 0, {}
    )

    assert decide(current, None, up).decision == DECISION_KEEP


@pytest.mark.parametrize(
    "current_fixtures",
    [
        # The current arm never ran the fixture.
        (),
        # The current arm has the fixture with no trial on it.
        (fixture_tally(FINDING, False, 0, 0),),
    ],
)
def test_a_finding_the_current_tier_has_no_trial_on_is_never_an_upgrade(
    current_fixtures,
):
    current = ArmTally(BASELINE_LABEL, "sonnet", "high", current_fixtures, 0, {})

    verdict = decide(current, None, _up(TRIALS))

    assert verdict.decision == DECISION_KEEP
    assert verdict.upgrade_findings == ()


def test_upgrade_wins_over_a_passing_downgrade():
    verdict = decide(
        _current(2, extra_findings={"subtle": 0}),
        _down(2, extra_findings={"subtle": 0}),
        _up(2, extra_findings={"subtle": 3}),
    )

    assert verdict.decision == DECISION_UPGRADE
    assert verdict.upgrade_findings == ("subtle",)
    assert verdict.downgrade_passes is True


def test_an_ungraded_step_up_trial_blocks_the_upgrade_and_says_why():
    verdict = decide(
        _current(0), None, _up(TRIALS, ungraded={Outcome.PARSE_FAILURE.value: 1})
    )

    assert verdict.decision == DECISION_KEEP
    assert (
        "step-up has 1 trial(s) with no gradeable output (parse_failure 1)"
        in verdict.upgrade_reason
    )
    assert verdict.upgrade_reason in verdict.reason


def test_more_step_up_clean_fixture_false_positives_block_the_upgrade():
    verdict = decide(_current(0), None, _up(TRIALS, false_positives=1))

    assert verdict.decision == DECISION_KEEP
    assert (
        "step-up has 1 clean-fixture false positives, above the current tier's 0"
        in verdict.upgrade_reason
    )


def test_equal_step_up_false_positives_still_upgrade():
    verdict = decide(
        _current(0, false_positives=1), None, _up(TRIALS, false_positives=1)
    )

    assert verdict.decision == DECISION_UPGRADE


def test_a_blocked_upgrade_falls_back_to_a_passing_downgrade():
    verdict = decide(
        _current(0), _down(0), _up(TRIALS, ungraded={Outcome.TIMEOUT.value: 2})
    )

    assert verdict.decision == DECISION_DOWNGRADE
    assert "timeout 2" in verdict.upgrade_reason


def test_upgrade_lists_every_finding_it_adds_in_fixture_order():
    verdict = decide(
        _current(0, extra_findings={"second": 0}),
        None,
        _up(2, extra_findings={"second": 4}),
    )

    assert verdict.upgrade_findings == (FINDING, "second")


def test_keep_reason_names_both_directions():
    verdict = decide(_current(3), _down(2), _up(0))

    assert "downgrade:" in verdict.reason
    assert "upgrade:" in verdict.reason


# --- the artifact's verdict, from the run's arms --------------------------------


def _arm_run(label, model, outcomes_by_stem, clean_stems=()):
    return run_types.ArmRun(
        arm=Arm(label, model, "high"),
        trials_per_fixture=max(len(o) for o in outcomes_by_stem.values()),
        fixture_trials=[
            run_types.FixtureTrials(
                stem=stem,
                kind=fixture_resolution.FixtureKind.FILE,
                expected_clean=stem in clean_stems,
                results=[trial_result(outcome) for outcome in outcomes],
            )
            for stem, outcomes in outcomes_by_stem.items()
        ],
    )


def _runs(trials: int, down_pass: bool = True):
    finding = [Outcome.PASS] * trials
    lower = [Outcome.PASS if down_pass else Outcome.GRADED_FAIL] * trials
    return [
        _arm_run(BASELINE_LABEL, "sonnet", {FINDING: finding}),
        _arm_run(STEP_DOWN_LABEL, "haiku", {FINDING: lower}),
    ]


RUBRIC = AgentGrading(GraderKind.RUBRIC)


def test_stress_verdict_tallies_the_run_and_downgrades():
    verdict = stress_verdict("scout", _runs(3), DEFAULT_GRADING, [FINDING], None)

    assert verdict.decision == DECISION_DOWNGRADE


def test_stress_verdict_counts_a_graded_fail_on_a_clean_fixture_as_a_false_positive():
    current = _arm_run(BASELINE_LABEL, "sonnet", {CLEAN: [Outcome.PASS]}, (CLEAN,))
    lower = _arm_run(STEP_DOWN_LABEL, "haiku", {CLEAN: [Outcome.GRADED_FAIL]}, (CLEAN,))

    verdict = stress_verdict("scout", [current, lower], DEFAULT_GRADING, [CLEAN], None)

    assert verdict.decision == DECISION_KEEP
    assert "false positive" in verdict.reason


@pytest.mark.parametrize(
    ("trials", "decision"), [(9, DECISION_KEEP), (10, DECISION_DOWNGRADE)]
)
def test_rubric_evidence_moves_a_tier_only_at_ten_trials_per_arm(trials, decision):
    verdict = stress_verdict("scout", _runs(trials), RUBRIC, [FINDING], None)

    assert verdict.decision == decision


def test_rubric_keep_below_ten_trials_says_why():
    verdict = stress_verdict("scout", _runs(9), RUBRIC, [FINDING], None)

    assert "rubric-judged evidence needs 10 graded trials" in verdict.reason


def test_an_incomplete_run_keeps():
    verdict = stress_verdict(
        "scout", _runs(3), DEFAULT_GRADING, [FINDING], AbortReason.MAX_COST
    )

    assert verdict.decision == DECISION_KEEP
    assert "run incomplete (max-cost)" in verdict.reason


def test_correctness_review_results_never_move_a_tier():
    assert "correctness-review" in RECALL_GAP_EXCLUDED_AGENTS

    verdict = stress_verdict(
        "correctness-review", _runs(10), DEFAULT_GRADING, [FINDING], None
    )

    assert verdict.decision == DECISION_KEEP
    assert "recall gap" in verdict.reason


def test_tally_counts_passes_false_positives_and_every_ungraded_outcome():
    arm_run = _arm_run(
        STEP_DOWN_LABEL,
        "haiku",
        {
            FINDING: [Outcome.PASS, Outcome.PARSE_FAILURE, Outcome.GRADED_FAIL],
            CLEAN: [Outcome.PASS, Outcome.GRADED_FAIL, Outcome.JUDGE_ERROR],
        },
        (CLEAN,),
    )

    assert tally(arm_run) == ArmTally(
        label=STEP_DOWN_LABEL,
        model="haiku",
        effort="high",
        fixtures=(
            # Trials are out of 3 although one ended unparsed: an ungraded trial adds
            # to the denominator and to no hit. The graded failure carries no message,
            # so it cannot be shown to have met recall or verdict.
            FixtureTally(
                FINDING,
                False,
                3,
                passes=1,
                recall_hits=1,
                verdict_hits=1,
                cap_violations=0,
            ),
            FixtureTally(
                CLEAN,
                True,
                3,
                passes=1,
                recall_hits=1,
                verdict_hits=1,
                cap_violations=0,
            ),
        ),
        clean_false_positives=1,
        ungraded={Outcome.PARSE_FAILURE.value: 1, Outcome.JUDGE_ERROR.value: 1},
    )


def test_a_parse_failure_in_the_lower_arm_keeps_through_the_full_run():
    current = _arm_run(BASELINE_LABEL, "sonnet", {FINDING: [Outcome.PASS] * 3})
    lower = _arm_run(
        STEP_DOWN_LABEL,
        "haiku",
        {FINDING: [Outcome.PASS, Outcome.PASS, Outcome.PARSE_FAILURE]},
    )

    verdict = stress_verdict(
        "scout", [current, lower], DEFAULT_GRADING, [FINDING], None
    )

    assert verdict.decision == DECISION_KEEP
    assert "1 trial(s) with no gradeable output (parse_failure 1)" in verdict.reason


def test_a_fixture_whose_every_trial_failed_to_parse_blocks_the_run():
    current = _arm_run(BASELINE_LABEL, "sonnet", {FINDING: [Outcome.PASS] * 3})
    lower = _arm_run(STEP_DOWN_LABEL, "haiku", {FINDING: [Outcome.PARSE_FAILURE] * 3})

    verdict = stress_verdict(
        "scout", [current, lower], DEFAULT_GRADING, [FINDING], None
    )

    assert verdict.decision == DECISION_KEEP
    assert verdict.reason == "some arm has no graded trial on some fixture"
    assert verdict.downgrade_passes is None


def test_a_judge_error_in_a_ten_trial_rubric_run_leaves_too_few_graded_trials():
    runs = _runs(10)
    runs[1].fixture_trials[0].results[0] = trial_result(Outcome.JUDGE_ERROR)

    verdict = stress_verdict("scout", runs, RUBRIC, [FINDING], None)

    assert verdict.decision == DECISION_KEEP
    assert "rubric-judged evidence needs 10 graded trials" in verdict.reason


def test_one_rubric_arm_at_nine_trials_keeps_though_the_other_has_ten():
    runs = [
        _arm_run(BASELINE_LABEL, "sonnet", {FINDING: [Outcome.PASS] * 10}),
        _arm_run(STEP_DOWN_LABEL, "haiku", {FINDING: [Outcome.PASS] * 9}),
    ]

    verdict = stress_verdict("scout", runs, RUBRIC, [FINDING], None)

    assert verdict.decision == DECISION_KEEP
    assert "rubric-judged evidence needs 10 graded trials" in verdict.reason


def test_a_run_with_no_current_tier_arm_keeps():
    runs = [
        _arm_run(STEP_DOWN_LABEL, "haiku", {FINDING: [Outcome.PASS] * 3}),
        _arm_run(STEP_UP_LABEL, "opus", {FINDING: [Outcome.PASS] * 3}),
    ]

    verdict = stress_verdict("scout", runs, DEFAULT_GRADING, [FINDING], None)

    assert verdict.decision == DECISION_KEEP
    assert verdict.reason == "the run has no current-tier arm to compare against"


def test_verdict_dict_records_the_decision_the_arm_and_both_directions():
    data = verdict_dict(decide(_current(0), _down(0), _up(TRIALS)))

    reasons = (data.pop("reason"), data["downgrade"].pop("reason"))
    upgrade_reason = data["upgrade"].pop("reason")
    assert data == {
        "decision": DECISION_UPGRADE,
        "arm": STEP_UP_LABEL,
        "model": "opus",
        "effort": "high",
        "downgrade": {"passes": True},
        "upgrade": {"findings": [FINDING]},
        "recall": {
            BASELINE_LABEL: {"passes": 0, "trials": TRIALS},
            STEP_DOWN_LABEL: {"passes": 0, "trials": TRIALS},
            STEP_UP_LABEL: {"passes": TRIALS, "trials": TRIALS},
        },
        "verdict_accuracy": {
            BASELINE_LABEL: {"correct": TRIALS, "trials": 2 * TRIALS},
            STEP_DOWN_LABEL: {"correct": TRIALS, "trials": 2 * TRIALS},
            STEP_UP_LABEL: {"correct": 2 * TRIALS, "trials": 2 * TRIALS},
        },
        "noise": {
            label: {
                "cap_violations": 0,
                "clean_false_positives": 0,
                "trials": 2 * TRIALS,
            }
            for label in (BASELINE_LABEL, STEP_DOWN_LABEL, STEP_UP_LABEL)
        },
    }
    assert f"step-up catches {FINDING} in at least half its trials" in reasons[0]
    assert reasons[0] == upgrade_reason
    assert reasons[1] == "recall, verdict accuracy, noise and parse all hold"


def test_verdict_dict_for_a_blocked_keep_has_no_arm():
    verdict = stress_verdict(
        "scout", _runs(3), DEFAULT_GRADING, [FINDING], AbortReason.INTERRUPT
    )

    data = verdict_dict(verdict)

    assert (data["decision"], data["arm"], data["model"], data["effort"]) == (
        DECISION_KEEP,
        None,
        None,
        None,
    )


def test_the_decision_log_gate_excludes_the_same_agents():
    assert gate.RECALL_GAP_AGENTS == set(RECALL_GAP_EXCLUDED_AGENTS)


def test_the_decision_log_states_the_same_recall_gap_reason():
    (reason,) = RECALL_GAP_EXCLUDED_AGENTS.values()

    assert gate.RECALL_GAP_SENTENCE == f"{reason}."


def test_the_gate_names_decisions_as_the_verdict_does():
    assert (gate.DECISION_KEEP, gate.DECISION_DOWNGRADE, gate.DECISION_UPGRADE) == (
        DECISION_KEEP,
        DECISION_DOWNGRADE,
        DECISION_UPGRADE,
    )


def _gate_check(verdict, final_model, final_effort, direction, delta):
    row = {"Final model": final_model, "Final effort": final_effort}
    match = gate.EVIDENCE_RE.match(
        f"eval:run-1; model:claude-{final_model}-5-5; effort:{final_effort}; "
        f"fixtures:3; trials:{TRIALS}; delta:{delta}; cost:0.40->0.02"
    )
    assert match is not None
    return gate.check_verdict(
        "scout", row, match, direction, {"verdict": verdict_dict(verdict)}
    )


def test_the_gate_accepts_the_downgrade_verdict_the_harness_writes():
    verdict = decide(_current(2), _down(2), _up(0))

    assert _gate_check(verdict, "haiku", "high", DECISION_DOWNGRADE, "0") == []


def test_the_gate_accepts_the_upgrade_verdict_the_harness_writes():
    verdict = decide(_current(0), _down(0), _up(TRIALS))

    assert _gate_check(verdict, "opus", "high", DECISION_UPGRADE, "+1") == []


def test_the_gate_rejects_a_row_the_harness_verdict_keeps():
    verdict = decide(_current(3), _down(2), _up(0))

    (problem,) = _gate_check(verdict, "haiku", "high", DECISION_DOWNGRADE, "0")
    assert "verdict is 'keep', not 'downgrade'" in problem
    assert "recall 2/4 below the current tier's 3/4" in problem


# --- recall, verdict accuracy and noise are weighed apart ---------------------


def _arm(label, model, *, recall_hits, cap_violations=0, trials=TRIALS):
    """One arm with a finding fixture: `recall_hits` trials matched every expected finding."""
    return ArmTally(
        label,
        model,
        "high",
        (
            fixture_tally(
                FINDING,
                False,
                trials,
                recall_hits,
                verdict_hits=trials,
                cap_violations=cap_violations,
            ),
        ),
        0,
        {},
    )


def test_a_cap_violation_alone_does_not_lower_recall():
    arm = _arm(BASELINE_LABEL, "sonnet", recall_hits=TRIALS, cap_violations=1)

    assert arm.recall == (TRIALS, TRIALS)
    assert arm.cap_violations == 1


def test_a_downgrade_is_not_blocked_by_the_current_tiers_cap_violations():
    current = _arm(BASELINE_LABEL, "sonnet", recall_hits=TRIALS, cap_violations=1)
    lower = _arm(STEP_DOWN_LABEL, "haiku", recall_hits=TRIALS)

    assert decide(current, lower, None).decision == DECISION_DOWNGRADE


def test_a_lower_tier_that_exceeds_a_cap_more_often_is_blocked_as_noise_not_as_recall():
    current = _arm(BASELINE_LABEL, "sonnet", recall_hits=TRIALS)
    lower = _arm(STEP_DOWN_LABEL, "haiku", recall_hits=TRIALS, cap_violations=2)

    verdict = decide(current, lower, None)

    assert verdict.decision == DECISION_KEEP
    assert verdict.downgrade_reason == (
        "2 trial(s) over a finding-count cap, above the current tier's 0"
    )


def test_the_verdict_accuracy_rule_blocks_a_downgrade_on_its_own_in_a_synthetic_tally():
    # Synthetic tally (verdict accuracy below recall can't occur): it isolates the verdict-accuracy rule.
    current = _arm(BASELINE_LABEL, "sonnet", recall_hits=TRIALS)
    lower = ArmTally(
        STEP_DOWN_LABEL,
        "haiku",
        "high",
        (fixture_tally(FINDING, False, TRIALS, TRIALS, passes=0, verdict_hits=1),),
        0,
        {},
    )

    verdict = decide(current, lower, None)

    assert verdict.decision == DECISION_KEEP
    assert verdict.downgrade_reason == (
        f"verdict accuracy 1/{TRIALS} below the current tier's {TRIALS}/{TRIALS}"
    )


def test_the_upgrade_rule_reads_recall_so_a_capped_current_tier_is_not_a_miss():
    # Current finds every defect but exceeds the cap in every trial: no passes, full recall.
    current = ArmTally(
        BASELINE_LABEL,
        "sonnet",
        "high",
        (fixture_tally(FINDING, False, TRIALS, TRIALS, cap_violations=TRIALS),),
        0,
        {},
    )
    higher = _arm(STEP_UP_LABEL, "opus", recall_hits=TRIALS)

    assert decide(current, None, higher).upgrade_findings == ()


def test_tally_sorts_a_failed_trial_by_the_checks_that_failed():
    arm_run = _arm_run(STEP_DOWN_LABEL, "haiku", {FINDING: [Outcome.GRADED_FAIL] * 3})
    messages = [
        ("maxFindings: expected at most 7, got 8",),
        ("expectedFindingIds: no finding matches 'a' (keywords ['x'])",),
        ("status: expected 'pass', got 'fail'",),
    ]
    results = [
        dataclasses.replace(r, grader_messages=m)
        for r, m in zip(arm_run.fixture_trials[0].results, messages, strict=True)
    ]
    fixture = dataclasses.replace(arm_run.fixture_trials[0], results=results)

    fixture_tallied = tally(
        dataclasses.replace(arm_run, fixture_trials=[fixture])
    ).fixtures[0]

    assert (fixture_tallied.recall_hits, fixture_tallied.verdict_hits) == (1, 2)
    assert fixture_tallied.cap_violations == 1
    assert fixture_tallied.passes == 0


def _capped_current_and_step_up(*, step_up_caps: int, current_caps: int):
    """The current tier recalls nothing; step-up recalls every trial, `step_up_caps` of them over a cap."""
    current = ArmTally(
        BASELINE_LABEL,
        "sonnet",
        "high",
        (fixture_tally(FINDING, False, TRIALS, 0, cap_violations=current_caps),),
        0,
        {},
    )
    higher = ArmTally(
        STEP_UP_LABEL,
        "opus",
        "high",
        (fixture_tally(FINDING, False, TRIALS, TRIALS, cap_violations=step_up_caps),),
        0,
        {},
    )
    return current, higher


def test_a_step_up_that_finds_every_defect_but_over_reports_still_upgrades_at_equal_noise():
    current, higher = _capped_current_and_step_up(
        step_up_caps=TRIALS, current_caps=TRIALS
    )

    verdict = decide(current, None, higher)

    assert verdict.decision == DECISION_UPGRADE
    assert verdict.upgrade_findings == (FINDING,)


def test_a_step_up_with_more_cap_violations_than_the_current_tier_is_blocked_as_noise():
    current, higher = _capped_current_and_step_up(step_up_caps=TRIALS, current_caps=0)

    verdict = decide(current, None, higher)

    assert verdict.decision == DECISION_KEEP
    assert verdict.upgrade_findings == (FINDING,)
    assert verdict.upgrade_reason.endswith(
        f"but step-up has {TRIALS} trial(s) over a finding-count cap, above the current tier's 0"
    )


def test_verdict_dict_records_each_metric_with_its_trial_count():
    current = ArmTally(
        BASELINE_LABEL,
        "sonnet",
        "high",
        (
            fixture_tally(FINDING, False, 5, 4, verdict_hits=3, cap_violations=2),
            fixture_tally(CLEAN, True, 3, 2),
        ),
        1,
        {},
    )

    data = verdict_dict(decide(current, None, None))

    assert data["recall"] == {BASELINE_LABEL: {"passes": 4, "trials": 5}}
    assert data["verdict_accuracy"] == {BASELINE_LABEL: {"correct": 5, "trials": 8}}
    assert data["noise"] == {
        BASELINE_LABEL: {"cap_violations": 2, "clean_false_positives": 1, "trials": 8}
    }


def test_a_blocked_run_still_records_each_metric_per_arm():
    runs = _runs(3)

    data = verdict_dict(
        stress_verdict("scout", runs, DEFAULT_GRADING, [FINDING], AbortReason.INTERRUPT)
    )

    for label in (BASELINE_LABEL, STEP_DOWN_LABEL):
        assert data["recall"][label] == {"passes": 3, "trials": 3}
        assert data["verdict_accuracy"][label] == {"correct": 3, "trials": 3}
        assert data["noise"][label] == {
            "cap_violations": 0,
            "clean_false_positives": 0,
            "trials": 3,
        }


def test_a_cap_message_on_a_clean_fixture_is_one_false_positive_not_also_a_cap_violation():
    arm_run = _arm_run(
        STEP_DOWN_LABEL, "haiku", {CLEAN: [Outcome.GRADED_FAIL]}, (CLEAN,)
    )
    trial = dataclasses.replace(
        arm_run.fixture_trials[0].results[0],
        grader_messages=("maxFindings: expected at most 1, got 5",),
    )
    fixture = dataclasses.replace(arm_run.fixture_trials[0], results=[trial])

    arm = tally(dataclasses.replace(arm_run, fixture_trials=[fixture]))

    assert (arm.cap_violations, arm.clean_false_positives, arm.noise) == (0, 1, 1)


def test_an_ungraded_trial_adds_to_the_denominators_and_to_no_hit():
    arm = tally(
        _arm_run(
            STEP_DOWN_LABEL,
            "haiku",
            {FINDING: [Outcome.PASS, Outcome.PARSE_FAILURE]},
        )
    )

    assert arm.recall == (1, 2)
    assert arm.verdict_accuracy == (1, 2)


def test_a_run_with_only_clean_fixtures_has_vacuous_recall_and_decides_on_the_rest():
    clean_only = ArmTally(
        BASELINE_LABEL,
        "sonnet",
        "high",
        (fixture_tally(CLEAN, True, TRIALS, TRIALS),),
        0,
        {},
    )
    lower = ArmTally(
        STEP_DOWN_LABEL,
        "haiku",
        "high",
        (fixture_tally(CLEAN, True, TRIALS, TRIALS),),
        0,
        {},
    )

    assert clean_only.recall == (0, 0)
    assert decide(clean_only, lower, None).decision == DECISION_DOWNGRADE


def test_a_missed_finding_with_the_right_verdict_blocks_a_downgrade_as_recall_alone():
    current = _arm(BASELINE_LABEL, "sonnet", recall_hits=TRIALS)
    lower = ArmTally(
        STEP_DOWN_LABEL,
        "haiku",
        "high",
        (fixture_tally(FINDING, False, TRIALS, TRIALS - 1, verdict_hits=TRIALS),),
        0,
        {},
    )

    verdict = decide(current, lower, None)

    assert verdict.decision == DECISION_KEEP
    assert verdict.downgrade_reason == (
        f"recall {TRIALS - 1}/{TRIALS} below the current tier's {TRIALS}/{TRIALS}"
    )
