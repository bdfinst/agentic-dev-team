"""The lens-validation run: its arms and the cascade CLI over a stub model."""

from __future__ import annotations

import dataclasses
import io
import json
import os
import re
import shutil
from pathlib import Path
from types import SimpleNamespace

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from ab_constants import SONNET_MODEL_ID
from ab_results import TIMED_OUT_RECORD
from ab_stub_claude import StubClaude, verdict_call
from lens_run import (
    ARMS,
    CLEAN_VERDICT,
    CORRECTNESS,
    GENERALIST,
    PER_TRIAL_USD,
    RACE_VERDICT,
    TRIALS,
    arm_blocks,
    reply_by_case,
    run_lens,
    stdout_of,
    stubbed,
    trials_by_case,
)
from lens_validation import arms, labels, stats
from lens_world import (
    CLEAN_CASE,
    FINDING_CASES,
    LENS,
    OTHER_LENS,
    OUTSIDE_CASE,
    finding_block,
    write_case,
)
from model_effort import process_record
from model_effort.artifact_read import read_artifact
from model_effort.errors import UsageError
from model_effort.fixtures import staged_name
from model_effort.outcome import TrialKind
from model_effort.paths import AGENTS_DIR, EvalPaths

OWN_CASES = (*FINDING_CASES, CLEAN_CASE)
PASS_OUTCOME = "pass"
FEWEST_TRIALS = stats.MIN_GRADEABLE_TRIALS
# The generalist's second trial and the correctness baseline's third, on the first finding case.
NO_OUTPUT_TRIAL = 2
TIMED_OUT_TRIAL = 3
# Trials that finish before the runs directory turns read-only: the first checkpoint lands.
READ_ONLY_AFTER_TRIALS = 1
READ_ONLY_MODE = 0o500
WRITABLE_MODE = 0o700


def test_both_baselines_use_correctness_reviews_model_and_effort_and_the_lens_its_own(
    tmp_path,
):
    agents = agents_copy(tmp_path)
    set_model_and_effort(agents, labels.BASELINE_AGENT, "haiku", "low")
    set_model_and_effort(agents, LENS, "opus", "high")

    generalist, correctness, lens = arms.build_arms(
        LENS, paths_with_agents(agents)
    ).arms

    assert [(arm.model, arm.effort) for arm in (generalist, correctness)] == [
        ("haiku", "low")
    ] * 2
    assert (lens.model, lens.effort) == ("opus", "high")


def test_arms_are_labelled_generalist_correctness_then_the_lens():
    assert [arm.label for arm in arms.build_arms(LENS).arms] == [
        "B-generalist",
        "B-correctness",
        LENS,
    ]


def test_generalist_prompt_carries_the_shared_output_contract():
    generalist, correctness, lens = arms.build_arms(LENS).arms

    contract = arms.OUTPUT_CONTRACT_PATH.read_text(encoding="utf-8")
    assert contract in generalist.require_prompt().text
    assert (
        generalist.require_prompt().source
        == "evals/lens-validation/baseline-generalist.md"
    )
    assert (
        correctness.require_prompt().source
        == f"plugins/dev-team/agents/{labels.BASELINE_AGENT}.md"
    )
    assert lens.require_prompt().source == f"plugins/dev-team/agents/{LENS}.md"


def agents_copy(tmp_path: Path) -> Path:
    agents = tmp_path / "agents-copy"
    shutil.copytree(AGENTS_DIR, agents)
    return agents


def paths_with_agents(agents: Path) -> EvalPaths:
    return dataclasses.replace(EvalPaths.default(), agents_dir=agents)


def set_model_and_effort(agents: Path, agent: str, model: str, effort: str) -> None:
    """Rewrite `agent`'s `model:` and `effort:` frontmatter lines in the agents copy."""
    path = agents / f"{agent}.md"
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"^model:.*$", f"model: {model}", text, count=1, flags=re.MULTILINE)
    text = re.sub(
        r"^effort:.*$", f"effort: {effort}", text, count=1, flags=re.MULTILINE
    )
    path.write_text(text, encoding="utf-8")


def break_frontmatter(agents: Path, agent: str) -> None:
    (agents / f"{agent}.md").write_text("no frontmatter here\n", encoding="utf-8")


def remove_agent(agents: Path, agent: str) -> None:
    (agents / f"{agent}.md").unlink()


@pytest.mark.parametrize(
    ("damage", "broken_agent"),
    [
        (break_frontmatter, LENS),
        (break_frontmatter, labels.BASELINE_AGENT),
        (remove_agent, labels.BASELINE_AGENT),
    ],
    ids=["lens-frontmatter", "baseline-frontmatter", "baseline-file-missing"],
)
def test_an_unusable_agent_file_is_a_usage_error_naming_the_agent(
    tmp_path, damage, broken_agent
):
    agents = agents_copy(tmp_path)
    damage(agents, broken_agent)

    with pytest.raises(UsageError, match=broken_agent):
        arms.build_arms(LENS, paths_with_agents(agents))


def test_an_unreadable_baseline_prompt_is_a_usage_error(monkeypatch, tmp_path):
    monkeypatch.setattr(arms, "GENERALIST_PROMPT_PATH", tmp_path / "missing.md")

    with pytest.raises(UsageError, match="baseline prompt"):
        arms.build_arms(LENS)


def test_a_lens_named_like_a_baseline_arm_is_refused(monkeypatch):
    monkeypatch.setattr(
        arms,
        "validation_roster",
        lambda _dir=None: ((labels.GENERALIST_LABEL, "default"),),
    )

    with pytest.raises(UsageError, match=labels.GENERALIST_LABEL):
        arms.build_arms(labels.GENERALIST_LABEL)


def test_the_cli_exits_2_without_a_traceback_when_an_agent_file_is_unusable(
    lens_world, tmp_path, capsys
):
    agents = agents_copy(tmp_path)
    break_frontmatter(agents, labels.BASELINE_AGENT)
    deps, calls = stubbed(lens_world)
    deps = dataclasses.replace(
        deps, eval_paths=dataclasses.replace(deps.eval_paths, agents_dir=agents)
    )

    code = run_lens(lens_world, deps, "--lens", LENS)

    assert code == 2
    assert calls == []
    assert "Traceback" not in capsys.readouterr().err


def test_an_unreadable_selector_registry_refuses_the_run_instead_of_validating_a_shrunken_roster(
    monkeypatch, tmp_path
):
    real = arms.lens_selector.select_lenses()
    unreadable = SimpleNamespace(
        MANIFEST_GOVERNED=real.MANIFEST_GOVERNED,
        validation_roster=lambda agents_dir: real.validation_roster(
            agents_dir, tmp_path / "no-registry.json"
        ),
    )
    monkeypatch.setattr(arms.lens_selector, "select_lenses", lambda: unreadable)

    with pytest.raises(arms.EmptyRosterError, match="roster is empty"):
        arms.build_arms(LENS)


def test_unknown_lens_is_rejected_with_the_nearest_match_first():
    with pytest.raises(arms.UnknownLensError) as raised:
        arms.build_arms("concurency-review")

    assert raised.value.valid_names[0] == LENS
    assert set(raised.value.valid_names) == {
        name for name, _tag in arms.validation_roster()
    }
    assert raised.value.valid_names[0] in str(raised.value)


def test_one_artifact_holds_three_arms_with_three_trials_per_case(lens_world):
    deps, _calls = stubbed(lens_world)

    code = run_lens(lens_world, deps, "--lens", LENS)

    assert code == 0
    written = lens_world.written()
    assert len(lens_world.artifacts) == 1
    assert list(arm_blocks(written)) == list(ARMS)
    for arm in written["arms"]:
        for trials in trials_by_case(arm).values():
            assert [trial["trial_index"] for trial in trials] == list(
                range(1, TRIALS + 1)
            )


def test_baselines_run_every_case_and_the_lens_only_its_own(lens_world):
    deps, calls = stubbed(lens_world)

    run_lens(lens_world, deps, "--lens", LENS, "--cases", OUTSIDE_CASE)

    ran = {arm: {stem for label, stem in calls if label == arm} for arm, _ in calls}
    lens_cases = {*FINDING_CASES, CLEAN_CASE}
    assert ran == {
        GENERALIST: {*lens_cases, OUTSIDE_CASE},
        CORRECTNESS: {*lens_cases, OUTSIDE_CASE},
        LENS: lens_cases,
    }


def test_only_cases_narrows_every_arm_to_the_named_own_cases(lens_world):
    deps, calls = stubbed(lens_world)

    code = run_lens(lens_world, deps, "--lens", LENS, "--only-cases", CLEAN_CASE)

    assert code == 0
    assert {stem for _label, stem in calls} == {CLEAN_CASE}


def test_only_cases_refuses_a_case_that_is_not_the_lenss_own(lens_world, capsys):
    deps, calls = stubbed(lens_world)

    code = run_lens(lens_world, deps, "--lens", LENS, "--only-cases", OUTSIDE_CASE)

    assert code == 2
    assert calls == []
    assert OUTSIDE_CASE in capsys.readouterr().err


def test_a_baseline_trial_on_another_lenss_case_is_graded_by_that_cases_own_block(
    lens_world,
):
    deps, _calls = stubbed(lens_world)

    run_lens(lens_world, deps, "--lens", LENS, "--cases", OUTSIDE_CASE)

    arm = arm_blocks(lens_world.written())[GENERALIST]
    assert [trial["outcome"] for trial in trials_by_case(arm)[OUTSIDE_CASE]] == [
        PASS_OUTCOME
    ] * TRIALS


def test_each_trial_sees_only_its_own_case_under_an_opaque_name(lens_world):
    stub = StubClaude(
        lens_world.stub_dir, **verdict_call(CLEAN_VERDICT, SONNET_MODEL_ID)
    )
    cases = (*FINDING_CASES, CLEAN_CASE)

    code = run_lens(
        lens_world,
        lens_world.deps,
        "--lens",
        LENS,
        "--trials",
        str(FEWEST_TRIALS),
        claude_bin=str(stub.path),
    )

    assert code == 0
    seen = []
    for call in stub.calls:
        [(name, content)] = call["files_before"].items()
        [stem] = [stem for stem in cases if name == staged_name(Path(f"{stem}.py"))]
        assert stem not in name
        assert content == f"# body of {stem}\n"
        seen.append(stem)
    assert sorted(seen) == sorted(cases * len(ARMS) * FEWEST_TRIALS), (
        "each arm ran each case once"
    )


def test_trials_below_what_a_case_needs_to_be_gradeable_are_refused_before_anything_runs(
    lens_world, capsys
):
    deps, calls = stubbed(lens_world)

    with pytest.raises(SystemExit) as refused:
        run_lens(
            lens_world,
            deps,
            "--lens",
            LENS,
            "--trials",
            str(stats.MIN_GRADEABLE_TRIALS - 1),
            approved=False,
        )

    assert refused.value.code == 2
    assert "--trials" in capsys.readouterr().err
    assert calls == []


def test_no_output_and_a_timeout_are_harness_errors_not_misses(lens_world):
    case = FINDING_CASES[0]
    no_output = process_record.TrialProcessRecord(
        exit_code=0, stdout="", stderr="", timed_out=False
    )
    faults = {
        (GENERALIST, case, NO_OUTPUT_TRIAL): no_output,
        (CORRECTNESS, case, TIMED_OUT_TRIAL): TIMED_OUT_RECORD,
    }
    deps, _calls = stubbed(
        lens_world,
        lambda arm, stem, n: faults.get((arm, stem, n)) or reply_by_case(arm, stem, n),
    )

    code = run_lens(lens_world, deps, "--lens", LENS)

    assert code == 0
    written = lens_world.written()
    kinds = {
        (trial.arm, trial.case_id, trial.trial_index): trial.kind
        for trial in read_artifact(written).trials
    }
    assert kinds[(GENERALIST, case, NO_OUTPUT_TRIAL)] is TrialKind.HARNESS_ERROR
    assert kinds[(CORRECTNESS, case, TIMED_OUT_TRIAL)] is TrialKind.HARNESS_ERROR
    assert list(kinds.values()).count(TrialKind.HARNESS_ERROR) == len(faults)
    assert TrialKind.MISS not in kinds.values()


def test_a_parseable_output_with_no_findings_is_a_miss(lens_world):
    deps, _calls = stubbed(lens_world, lambda arm, stem, n: stdout_of(CLEAN_VERDICT))

    code = run_lens(lens_world, deps, "--lens", LENS)

    assert code == 0
    by_case = {}
    for trial in read_artifact(lens_world.written()).trials:
        by_case.setdefault(trial.case_id, set()).add(trial.kind)
    assert by_case[FINDING_CASES[0]] == {TrialKind.MISS}
    assert by_case[CLEAN_CASE] == {TrialKind.MATCH}


def test_a_matched_trial_records_the_severity_of_the_finding_that_matched(lens_world):
    deps, _calls = stubbed(lens_world)

    run_lens(lens_world, deps, "--lens", LENS)

    severities = {
        (trial.case_id, trial.kind): trial.matched_severity
        for trial in read_artifact(lens_world.written()).trials
    }
    assert severities[(FINDING_CASES[0], TrialKind.MATCH)] == "error"
    assert severities[(CLEAN_CASE, TrialKind.MATCH)] is None


def test_a_missed_trial_records_no_severity(lens_world):
    deps, _calls = stubbed(lens_world, lambda arm, stem, n: stdout_of(CLEAN_VERDICT))

    run_lens(lens_world, deps, "--lens", LENS)

    missed = [
        trial
        for trial in read_artifact(lens_world.written()).trials
        if trial.kind is TrialKind.MISS
    ]
    assert missed
    assert {trial.matched_severity for trial in missed} == {None}


def test_an_unknown_lens_is_refused_with_the_nearest_name_first_and_no_trial_runs(
    lens_world, capsys
):
    deps, calls = stubbed(lens_world)

    code = run_lens(lens_world, deps, "--lens", "concurency-review")

    assert code == 2
    assert calls == []
    assert lens_world.artifacts == []
    [line] = [
        line
        for line in capsys.readouterr().err.splitlines()
        if "nearest match first" in line
    ]
    listed = line.split("nearest match first: ")[1].split(", ")
    assert listed[0] == LENS
    assert {LENS, OTHER_LENS} <= set(listed)


def test_correctness_review_runs_once_and_is_recorded_under_both_labels(lens_world):
    own = ("unguarded-read", "clean-sum")
    write_case(lens_world.root, own[0], "correctness-review", finding_block("race"))
    write_case(
        lens_world.root, own[1], "correctness-review", {"expectedStatus": "pass"}
    )
    deps, calls = stubbed(lens_world)

    code = run_lens(
        lens_world, deps, "--lens", "correctness-review", "--cases", OUTSIDE_CASE
    )

    assert code == 0
    assert {arm for arm, _stem in calls} == {GENERALIST, CORRECTNESS}
    blocks = arm_blocks(lens_world.written())
    assert list(blocks) == [GENERALIST, CORRECTNESS, "correctness-review"]
    assert blocks["correctness-review"]["same_as"] == CORRECTNESS
    baseline = trials_by_case(blocks[CORRECTNESS])
    lens = trials_by_case(blocks["correctness-review"])
    assert set(baseline) == {*own, OUTSIDE_CASE}
    assert set(lens) == set(own)
    for stem in own:
        assert [t["outcome"] for t in lens[stem]] == [
            t["outcome"] for t in baseline[stem]
        ]
        assert {t["arm"] for t in lens[stem]} == {"correctness-review"}


PROGRESS_LINE = re.compile(
    rf"^(\S+) (\S+) ([1-{TRIALS}])/{TRIALS} spent \$(\d+\.\d{{4}}) of \$(\d+\.\d{{4}})$"
)


def test_progress_goes_to_stderr_one_line_per_trial_with_spend_against_the_estimate(
    lens_world, capsys
):
    deps, calls = stubbed(lens_world)

    run_lens(lens_world, deps, "--lens", LENS)

    captured = capsys.readouterr()
    assert captured.out == ""
    lines = [line for line in captured.err.splitlines() if " spent " in line]
    assert all(PROGRESS_LINE.match(line) for line in lines), lines
    assert len(lines) == len(calls)
    spent = [float(PROGRESS_LINE.match(line).group(4)) for line in lines]
    assert spent == sorted(spent)
    assert lines[0].startswith(
        f"{GENERALIST} {CLEAN_CASE} 1/{TRIALS} spent ${PER_TRIAL_USD:.4f} of "
    )
    assert spent[-1] == pytest.approx(len(calls) * PER_TRIAL_USD)


def test_a_finding_reported_on_a_clean_case_is_a_miss(lens_world):
    deps, _calls = stubbed(lens_world, lambda arm, stem, n: stdout_of(RACE_VERDICT))

    code = run_lens(lens_world, deps, "--lens", LENS)

    assert code == 0
    kinds_on_clean_case = {
        trial.kind
        for trial in read_artifact(lens_world.written()).trials
        if trial.case_id == CLEAN_CASE
    }
    assert kinds_on_clean_case == {TrialKind.MISS}


def test_a_run_the_operator_declines_exits_1_and_runs_nothing(lens_world):
    deps, calls = stubbed(lens_world)
    declining = dataclasses.replace(
        deps, stdin=io.StringIO("n\n"), stdin_is_tty=lambda: True
    )

    code = run_lens(lens_world, declining, "--lens", LENS, yes=False)

    assert code == 1
    assert calls == []
    assert lens_world.artifacts == []


UNCONVERTIBLE_CASE = "no-keywords"
UNCONVERTIBLE_BLOCK = {"expectedStatus": "fail", "severities": {"error": {"min": 1}}}


def test_a_lens_case_that_cannot_be_graded_is_skipped_named_and_recorded(
    lens_world, capsys
):
    write_case(lens_world.root, UNCONVERTIBLE_CASE, LENS, UNCONVERTIBLE_BLOCK)
    deps, calls = stubbed(lens_world)

    code = run_lens(lens_world, deps, "--lens", LENS)

    assert code == 0
    assert {stem for _arm, stem in calls} == {*FINDING_CASES, CLEAN_CASE}
    [line] = [
        line
        for line in capsys.readouterr().err.splitlines()
        if line.startswith("unconvertible case skipped: ")
    ]
    assert line.startswith(f"unconvertible case skipped: {UNCONVERTIBLE_CASE}: ")
    [recorded] = lens_world.written()["lens_validation"]["unconvertible_cases"]
    assert recorded["stem"] == UNCONVERTIBLE_CASE
    assert recorded["reason"] in line


def test_an_unconvertible_case_named_with_cases_refuses_the_run(lens_world, capsys):
    write_case(lens_world.root, UNCONVERTIBLE_CASE, LENS, UNCONVERTIBLE_BLOCK)
    deps, calls = stubbed(lens_world)

    code = run_lens(lens_world, deps, "--lens", LENS, "--cases", UNCONVERTIBLE_CASE)

    assert code == 2
    assert calls == []
    assert lens_world.artifacts == []
    assert UNCONVERTIBLE_CASE in capsys.readouterr().err


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write to a read-only directory")
def test_an_artifact_that_cannot_be_written_is_printed_to_stdout_and_exits_1(
    lens_world, capsys
):
    started: list[None] = []

    def reply_then_lock_the_runs_dir(arm, stem, number):
        started.append(None)
        if len(started) == READ_ONLY_AFTER_TRIALS + 1:
            lens_world.runs_dir.chmod(READ_ONLY_MODE)
        return reply_by_case(arm, stem, number)

    deps, calls = stubbed(lens_world, reply_then_lock_the_runs_dir)

    try:
        code = run_lens(lens_world, deps, "--lens", LENS)
    finally:
        lens_world.runs_dir.chmod(WRITABLE_MODE)

    captured = capsys.readouterr()
    assert code == 1
    assert len(calls) == len(ARMS) * len(OWN_CASES) * TRIALS
    printed = json.loads(captured.out)
    assert printed["status"] == "complete"
    assert len(read_artifact(printed).trials) == len(calls)
    assert "cannot write artifact" in captured.err
