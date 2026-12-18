"""Finishing an interrupted lens run from its artifact."""

from __future__ import annotations

import dataclasses
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from lens_costs import measured_world
from lens_run import (
    ARMS,
    CORRECTNESS,
    GENERALIST,
    PER_TRIAL_USD,
    TRIALS,
    TRIALS_ON_ONE_CASE,
    interrupted_after,
    reply_by_case,
    run_lens,
    stubbed,
    timing_out,
    with_negligible_estimates,
)
from lens_validation.artifact_lock import LOCK_SUFFIX, artifact_lock
from lens_world import (
    CLEAN_CASE,
    FINDING_CASES,
    LENS,
    OTHER_LENS,
    OUTSIDE_CASE,
    LensWorld,
    finding_block,
    write_case,
)
from model_effort.artifact_read import read_artifact
from model_effort.fixtures import expected_entries
from model_effort.outcome import TrialKind
from model_effort.paths import AGENTS_DIR

OWN_CASES = (*FINDING_CASES, CLEAN_CASE)
# A measured per-trial cost that is none of the arms' size-model estimates.
MEASURED_PER_TRIAL_USD = 0.5
# Above the negligible estimate, below what the interrupted session already spent.
TINY_APPROVAL_USD = 0.001
TOTAL_TRIALS = len(ARMS) * len(OWN_CASES) * TRIALS
# Runs go case by case in sorted order, the clean case first: the first case in
# full, two rounds of every arm on the second, then the first arm's third trial.
SECOND_CASE_ROUNDS_DONE = 2
INTERRUPTED_AFTER = TRIALS_ON_ONE_CASE + SECOND_CASE_ROUNDS_DONE * len(ARMS) + 1
FIRST_FINDING_CASE = FINDING_CASES[0]
# The second trial of the generalist on the second case: the one the first run times out.
TIMED_OUT_TRIAL = (GENERALIST, FIRST_FINDING_CASE, 2)
EARLY_INTERRUPT = 2
# The trial that starts when the process is killed: every arm has run once on the first case.
KILLED_ON_TRIAL = len(ARMS) + 1
KILLED_EXIT_CODE = 137
ESTIMATE_TOTAL = re.compile(r"^Estimate .*total \$(\d+\.\d+)$", re.MULTILINE)


def interrupted_run(world: LensWorld, *args: str, reply=reply_by_case) -> Path:
    """Run the lens until SIGTERM ends it after `INTERRUPTED_AFTER` trials; return its artifact."""
    first, _calls = stubbed(world, interrupted_after(INTERRUPTED_AFTER, reply))
    assert run_lens(world, first, "--lens", LENS, *args) == 1
    [artifact_path] = world.artifacts
    return artifact_path


def resume(world: LensWorld, artifact: Path, *args: str, lens: str = LENS):
    """Resume `artifact` over fresh stubs: the exit code, and the trials the stubs ran."""
    resumed, calls = stubbed(world)
    code = run_lens(world, resumed, "--lens", lens, "--resume", str(artifact), *args)
    return code, calls


def estimated_total(stderr: str) -> float:
    return float(ESTIMATE_TOTAL.search(stderr).group(1))


def test_a_resumed_run_repeats_no_finished_trial_and_reruns_harness_errors(
    lens_world, harmless_termination_signals
):
    artifact_path = interrupted_run(lens_world, reply=timing_out(TIMED_OUT_TRIAL))
    assert read_artifact(lens_world.written()).incomplete
    second, second_calls = stubbed(lens_world)

    code = run_lens(lens_world, second, "--lens", LENS, "--resume", str(artifact_path))

    assert code == 0
    assert lens_world.artifacts == [artifact_path]
    assert Counter(second_calls) == {
        (GENERALIST, FIRST_FINDING_CASE): 1,
        (CORRECTNESS, FIRST_FINDING_CASE): 1,
        (LENS, FIRST_FINDING_CASE): 1,
        **{(arm, FINDING_CASES[1]): TRIALS for arm in ARMS},
    }
    finished = read_artifact(lens_world.written())
    assert not finished.incomplete
    live = [trial for trial in finished.trials if not trial.superseded]
    assert Counter((t.arm, t.case_id, t.trial_index) for t in live) == dict.fromkeys(
        [
            (arm, stem, number)
            for arm in ARMS
            for stem in OWN_CASES
            for number in range(1, TRIALS + 1)
        ],
        1,
    )
    assert {t.kind for t in live} == {TrialKind.MATCH}
    [replaced] = [trial for trial in finished.trials if trial.superseded]
    assert (replaced.arm, replaced.case_id, replaced.trial_index) == TIMED_OUT_TRIAL
    assert replaced.kind is TrialKind.HARNESS_ERROR


def test_a_resumed_runs_progress_counts_what_the_earlier_run_spent(
    lens_world, harmless_termination_signals, capsys
):
    first, first_calls = stubbed(lens_world, interrupted_after(EARLY_INTERRUPT))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    capsys.readouterr()

    _code, _calls = resume(lens_world, artifact_path)

    stderr = capsys.readouterr().err
    [first_line, *_rest] = [line for line in stderr.splitlines() if " spent " in line]
    already_spent = len(first_calls) * PER_TRIAL_USD
    assert f" spent ${already_spent + PER_TRIAL_USD:.4f} of " in first_line
    assert first_line.endswith(f" of ${estimated_total(stderr) + already_spent:.4f}")


def test_a_resumed_run_prices_its_remaining_trials_at_the_cost_the_approval_names(
    lens_world, harmless_termination_signals, capsys
):
    measured_world(lens_world, MEASURED_PER_TRIAL_USD)
    artifact_path = interrupted_run(lens_world)
    capsys.readouterr()

    resume(lens_world, artifact_path)

    stderr = capsys.readouterr().err
    remaining = TOTAL_TRIALS - INTERRUPTED_AFTER
    assert estimated_total(stderr) == remaining * MEASURED_PER_TRIAL_USD


def test_the_spend_limit_bounds_the_whole_run_not_just_the_resumed_part(
    lens_world, harmless_termination_signals
):
    artifact_path = interrupted_run(lens_world)
    already_spent = INTERRUPTED_AFTER * PER_TRIAL_USD
    allowed_more_trials = 1
    limit = already_spent + (allowed_more_trials + 0.5) * PER_TRIAL_USD
    cheap, calls = stubbed(lens_world)

    code = run_lens(
        lens_world,
        with_negligible_estimates(cheap),
        "--lens",
        LENS,
        "--resume",
        str(artifact_path),
        "--max-cost",
        str(limit),
    )

    assert code == 1
    assert len(calls) == allowed_more_trials + 1
    assert lens_world.written()["abort_reason"] == "max-cost"


def test_a_resume_whose_earlier_spend_already_reaches_the_ceiling_names_the_ceiling(
    lens_world, harmless_termination_signals, capsys
):
    artifact_path = interrupted_run(lens_world)
    capsys.readouterr()
    resumed, calls = stubbed(lens_world)

    code = run_lens(
        lens_world,
        with_negligible_estimates(resumed),
        "--lens",
        LENS,
        "--resume",
        str(artifact_path),
        approved_usd=TINY_APPROVAL_USD,
    )

    assert (code, calls) == (1, [])
    assert "spend-ceiling" in capsys.readouterr().err
    assert read_artifact(lens_world.written()).incomplete


def test_the_estimate_a_resume_is_refused_on_prices_only_the_trials_still_to_run(
    lens_world, harmless_termination_signals, capsys
):
    artifact_path = interrupted_run(lens_world)
    full_estimate = estimated_total(capsys.readouterr().err)
    limit = 0.75 * full_estimate
    refused, refused_calls = stubbed(lens_world)
    fresh_code = run_lens(lens_world, refused, "--lens", LENS, "--max-cost", str(limit))
    assert fresh_code == 2
    assert refused_calls == []

    code, calls = resume(lens_world, artifact_path, "--max-cost", str(limit))

    assert code == 0
    assert len(calls) == TOTAL_TRIALS - INTERRUPTED_AFTER


def test_a_repeat_timeout_on_a_rerun_does_not_end_the_resume(
    lens_world, harmless_termination_signals
):
    artifact_path = interrupted_run(lens_world, reply=timing_out(TIMED_OUT_TRIAL))
    first_rerun = (GENERALIST, FIRST_FINDING_CASE, 1)
    second, calls = stubbed(lens_world, timing_out(first_rerun))
    finished_before = INTERRUPTED_AFTER - 1

    code = run_lens(lens_world, second, "--lens", LENS, "--resume", str(artifact_path))

    assert code == 0
    assert len(calls) == TOTAL_TRIALS - finished_before
    written = lens_world.written()
    assert written["status"] == "complete"


def test_tier_change_eligibility_counts_only_the_pairs_the_plan_runs(lens_world):
    deps, _calls = stubbed(lens_world)

    code = run_lens(lens_world, deps, "--lens", LENS, "--cases", OUTSIDE_CASE)

    assert code == 0
    assert lens_world.written()["tier_change_eligible"] is True


def test_a_resumed_run_recomputes_tier_change_eligibility_over_both_sessions(
    lens_world, harmless_termination_signals
):
    artifact_path = interrupted_run(lens_world, "--cases", OUTSIDE_CASE)
    assert lens_world.written()["tier_change_eligible"] is False

    code, _calls = resume(lens_world, artifact_path)

    assert code == 0
    assert lens_world.written()["tier_change_eligible"] is True


def test_a_narrowed_run_resumes_with_the_same_only_cases(
    lens_world, harmless_termination_signals
):
    artifact_path = interrupted_run(lens_world, "--only-cases", *FINDING_CASES)

    code, calls = resume(lens_world, artifact_path, "--only-cases", *FINDING_CASES)

    assert code == 0
    assert {stem for _label, stem in calls} <= set(FINDING_CASES)
    assert lens_world.written()["status"] == "complete"


def test_a_narrowed_run_does_not_resume_without_its_only_cases(
    lens_world, harmless_termination_signals, capsys
):
    artifact_path = interrupted_run(lens_world, "--only-cases", *FINDING_CASES)

    code, calls = resume(lens_world, artifact_path)

    assert code == 2
    assert calls == []
    assert "cases changed" in capsys.readouterr().err


def test_resume_is_refused_for_another_lens(
    lens_world, harmless_termination_signals, capsys
):
    first, _calls = stubbed(lens_world, interrupted_after(EARLY_INTERRUPT))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts

    code, calls = resume(lens_world, artifact_path, lens=OTHER_LENS)

    assert code == 2
    assert calls == []
    assert f"validates lens {LENS!r}" in capsys.readouterr().err


@pytest.mark.parametrize("option", [("--trials", "2"), ("--cases", OUTSIDE_CASE)])
def test_resume_takes_trials_and_cases_from_the_artifact(
    lens_world, harmless_termination_signals, capsys, option
):
    first, _calls = stubbed(lens_world, interrupted_after(EARLY_INTERRUPT))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts

    code, calls = resume(lens_world, artifact_path, *option)

    assert code == 2
    assert calls == []
    assert "drop --trials and --cases" in capsys.readouterr().err


def test_resume_is_refused_when_the_lens_corpus_has_grown(
    lens_world, harmless_termination_signals, capsys
):
    first, _calls = stubbed(lens_world, interrupted_after(EARLY_INTERRUPT))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    write_case(lens_world.root, "lost-update-c", LENS, finding_block("race"))

    code, calls = resume(lens_world, artifact_path)

    assert code == 2
    assert calls == []
    assert "the cases changed" in capsys.readouterr().err


def test_resume_is_refused_when_an_extra_case_became_one_of_the_lenss_own(
    lens_world, harmless_termination_signals, capsys
):
    first, _calls = stubbed(lens_world, interrupted_after(EARLY_INTERRUPT))
    run_lens(lens_world, first, "--lens", LENS, "--cases", OUTSIDE_CASE)
    [artifact_path] = lens_world.artifacts
    write_case(lens_world.root, OUTSIDE_CASE, LENS, finding_block("assert"))

    code, calls = resume(lens_world, artifact_path)

    assert code == 2
    assert calls == []
    assert "the lens's own cases changed" in capsys.readouterr().err


def test_resume_is_refused_when_another_lens_now_grades_an_extra_case(
    lens_world, harmless_termination_signals, capsys
):
    first, _calls = stubbed(lens_world, interrupted_after(EARLY_INTERRUPT))
    run_lens(lens_world, first, "--lens", LENS, "--cases", OUTSIDE_CASE)
    [artifact_path] = lens_world.artifacts
    entry_path = lens_world.root / "expected" / f"{OUTSIDE_CASE}.json"
    entry = json.loads(entry_path.read_text(encoding="utf-8"))
    earlier_lens = "arch-review"
    assert earlier_lens < OTHER_LENS
    entry["agents"][earlier_lens] = entry["agents"][OTHER_LENS]
    entry_path.write_text(json.dumps(entry), encoding="utf-8")
    assert OUTSIDE_CASE in expected_entries(earlier_lens, lens_world.root / "expected")

    code, calls = resume(lens_world, artifact_path)

    assert code == 2
    assert calls == []
    assert f"the lens that grades a case changed ({OUTSIDE_CASE})" in (
        capsys.readouterr().err
    )


def with_agents_dir(deps, agents: Path):
    return dataclasses.replace(
        deps, eval_paths=dataclasses.replace(deps.eval_paths, agents_dir=agents)
    )


@pytest.mark.parametrize(
    ("field", "recorded"),
    [
        ("model", "a-model-the-agent-no-longer-has"),
        ("effort", "an-effort-the-agent-no-longer-has"),
        ("prompt_source", "an/earlier/prompt/file.md"),
    ],
)
def test_resume_is_refused_when_an_arms_model_effort_or_prompt_source_changed(
    lens_world, harmless_termination_signals, capsys, field, recorded
):
    first, _calls = stubbed(lens_world, interrupted_after(EARLY_INTERRUPT))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    data = lens_world.written()
    [lens_arm] = [arm for arm in data["arms"] if arm["label"] == LENS]
    lens_arm[field] = recorded
    artifact_path.write_text(json.dumps(data), encoding="utf-8")

    code, calls = resume(lens_world, artifact_path)

    assert code == 2
    assert calls == []
    assert "model, effort or prompt source changed" in capsys.readouterr().err


def test_resume_is_refused_when_an_arms_prompt_text_was_edited_between_sessions(
    lens_world, harmless_termination_signals, tmp_path, capsys
):
    agents = tmp_path / "agents-copy"
    shutil.copytree(AGENTS_DIR, agents)
    first, _calls = stubbed(lens_world, interrupted_after(EARLY_INTERRUPT))
    run_lens(lens_world, with_agents_dir(first, agents), "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    lens_file = agents / f"{LENS}.md"
    lens_file.write_text(
        lens_file.read_text(encoding="utf-8") + "\nAlso flag every TODO.\n",
        encoding="utf-8",
    )
    second, calls = stubbed(lens_world)

    code = run_lens(
        lens_world,
        with_agents_dir(second, agents),
        "--lens",
        LENS,
        "--resume",
        str(artifact_path),
    )

    assert code == 2
    assert calls == []
    err = capsys.readouterr().err
    assert f"prompt text changed ({LENS})" in err
    assert "model, effort or prompt source changed" not in err


def test_an_artifact_that_recorded_no_prompt_hash_resumes_without_comparing_one(
    lens_world, harmless_termination_signals
):
    first, _calls = stubbed(lens_world, interrupted_after(EARLY_INTERRUPT))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    data = lens_world.written()
    for arm in data["arms"]:
        del arm["prompt_sha256"]
    artifact_path.write_text(json.dumps(data), encoding="utf-8")

    code, _calls = resume(lens_world, artifact_path)

    assert code == 0


def test_resuming_a_finished_run_has_nothing_to_run(lens_world, capsys):
    deps, _calls = stubbed(lens_world)
    run_lens(lens_world, deps, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    before = artifact_path.read_text(encoding="utf-8")

    code, calls = resume(lens_world, artifact_path)

    assert code == 2
    assert calls == []
    assert artifact_path.read_text(encoding="utf-8") == before
    assert "nothing to resume" in capsys.readouterr().err


def test_a_run_killed_between_trials_leaves_every_paid_trial_in_a_resumable_artifact(
    lens_world,
):
    midrun: list[dict] = []
    started: list[None] = []

    def killed_when_the_next_trial_starts(arm, stem, number):
        started.append(None)
        if len(started) == KILLED_ON_TRIAL:
            midrun.append(lens_world.written())
            raise SystemExit(KILLED_EXIT_CODE)
        return reply_by_case(arm, stem, number)

    first, _first_calls = stubbed(lens_world, killed_when_the_next_trial_starts)

    with pytest.raises(SystemExit):
        run_lens(lens_world, first, "--lens", LENS)

    paid = KILLED_ON_TRIAL - 1
    [snapshot] = midrun
    assert snapshot["status"] == "incomplete"
    assert len(read_artifact(snapshot).trials) == paid
    [artifact_path] = lens_world.artifacts
    assert lens_world.written() == snapshot

    code, calls = resume(lens_world, artifact_path)

    assert code == 0
    assert len(calls) == TOTAL_TRIALS - paid
    assert not read_artifact(lens_world.written()).incomplete


def test_a_placeholder_with_no_trial_in_it_resumes_as_a_run_with_none_completed(
    lens_world,
):
    placeholder = lens_world.runs_dir / "killed-before-the-first-trial.json"
    placeholder.write_text("", encoding="utf-8")

    code, calls = resume(lens_world, placeholder)

    assert code == 0
    assert len(calls) == TOTAL_TRIALS
    written = lens_world.written()
    assert written["run_id"] == placeholder.stem
    assert written["status"] == "complete"


def test_a_lock_held_by_a_running_run_refuses_the_resume(
    lens_world, harmless_termination_signals, capsys
):
    first, _calls = stubbed(lens_world, interrupted_after(EARLY_INTERRUPT))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    before = artifact_path.read_text(encoding="utf-8")
    lock = artifact_path.with_name(artifact_path.name + LOCK_SUFFIX)

    with artifact_lock(artifact_path):
        code, calls = resume(lens_world, artifact_path)

        assert code == 2
        assert calls == []
        assert artifact_path.read_text(encoding="utf-8") == before
        assert "another run" in capsys.readouterr().err
        assert lock.exists(), "a lock this run did not take stays"


def test_a_lock_left_by_a_killed_run_does_not_block_the_resume(
    lens_world, harmless_termination_signals
):
    first, _calls = stubbed(lens_world, interrupted_after(EARLY_INTERRUPT))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    lock = artifact_path.with_name(artifact_path.name + LOCK_SUFFIX)
    lock.write_text(str(gone.pid), encoding="utf-8")

    code, _calls = resume(lens_world, artifact_path)

    assert code == 0
    assert lens_world.artifacts == [artifact_path], "the lock is released"


def test_the_lock_is_released_when_a_resume_is_refused(
    lens_world, harmless_termination_signals
):
    first, _calls = stubbed(lens_world, interrupted_after(EARLY_INTERRUPT))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts

    code, _calls = resume(lens_world, artifact_path, lens=OTHER_LENS)

    assert code == 2
    assert lens_world.artifacts == [artifact_path]


def test_a_resume_of_a_path_that_does_not_exist_is_refused(lens_world, capsys):
    missing = lens_world.runs_dir / "never-written.json"

    code, calls = resume(lens_world, missing)

    assert code == 2
    assert calls == []
    assert "cannot resume" in capsys.readouterr().err
    assert lens_world.artifacts == []


def test_a_resume_of_a_file_that_is_not_json_is_refused(lens_world, capsys):
    not_json = lens_world.runs_dir / "notes.json"
    not_json.write_text("not json at all", encoding="utf-8")

    code, calls = resume(lens_world, not_json)

    assert code == 2
    assert calls == []
    assert "not a readable lens-validation artifact" in capsys.readouterr().err


def without_meta_key(data: dict) -> None:
    del data["lens_validation"]["lens_cases"]


def without_meta(data: dict) -> None:
    del data["lens_validation"]


def meta_with_bad_trial_count(data: dict) -> None:
    data["lens_validation"]["trials_per_case"] = "three"


def arm_without_totals(data: dict) -> None:
    del data["arms"][0]["totals"]


def arm_without_prompt_source(data: dict) -> None:
    del data["arms"][0]["prompt_source"]


def arms_not_a_list(data: dict) -> None:
    data["arms"] = "none"


@pytest.mark.parametrize(
    "damage",
    [
        without_meta_key,
        without_meta,
        meta_with_bad_trial_count,
        arm_without_totals,
        arm_without_prompt_source,
        arms_not_a_list,
    ],
)
def test_a_malformed_artifact_is_refused_as_not_readable_not_with_a_traceback(
    lens_world, harmless_termination_signals, capsys, damage
):
    first, _calls = stubbed(lens_world, interrupted_after(EARLY_INTERRUPT))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    data = lens_world.written()
    damage(data)
    artifact_path.write_text(json.dumps(data), encoding="utf-8")

    code, calls = resume(lens_world, artifact_path)

    assert code == 2
    assert calls == []
    err = capsys.readouterr().err
    assert "not a readable lens-validation artifact" in err
    assert "Traceback" not in err
