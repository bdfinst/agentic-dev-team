"""The lens-validation run: its arms, the grading they share, and the cascade CLI over a stub model."""

from __future__ import annotations

import dataclasses
import re
import shutil
import signal
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import lens_validation_run
import model_effort_ab
import pytest
from ab_constants import SONNET_MODEL_ID
from ab_results import TIMED_OUT_RECORD
from ab_signals import TERMINATION_SIGNALS, note_signal, signal_own_thread
from ab_stub_claude import StubClaude, verdict_call
from eval_graders.finding_ids import grade_finding_ids
from lens_validation import arms, case_grading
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
from model_effort import process_record
from model_effort.agent_file import load_agent_file
from model_effort.artifact import read_artifact
from model_effort.errors import UsageError
from model_effort.fixtures import staged_name
from model_effort.outcome import TrialKind
from model_effort.paths import AGENTS_DIR, EvalPaths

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


VERDICT_ENTRY = {
    "fixture": "lost-update-counter-verdict",
    "applicableAgents": [LENS],
    "agents": {
        LENS: {
            "expectedStatus": "fail",
            "issueCount": {"min": 1, "max": 1},
            "severities": {"error": {"min": 1, "max": 1}},
            "expectedFindings": [
                {"category": "concurrency.lost-update", "severity": "error"}
            ],
            "mustMention": ["lock"],
        }
    },
}


def frontmatter_of(agent: str) -> dict:
    return load_agent_file(agent, AGENTS_DIR).frontmatter


def grade(grading: case_grading.CaseGrading, issues: list[dict]) -> list[str]:
    """Grade `issues` the way every arm's trial is graded: by the case's shared spec."""
    return grade_finding_ids(grading.spec, {"status": "fail", "issues": issues})


def test_both_baselines_use_correctness_reviews_model_and_effort():
    generalist, correctness, lens = arms.build_arms(LENS).arms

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
        == f"plugins/dev-team/agents/{arms.BASELINE_AGENT}.md"
    )
    assert lens.require_prompt().source == f"plugins/dev-team/agents/{LENS}.md"


def test_generalist_finding_in_its_own_words_matches_the_lens_case():
    grading = case_grading.grading_spec(LENS, LENS_CASE_ENTRY)

    assert grading.spec is LENS_CASE_ENTRY["agents"][LENS]
    assert not grading.clean
    assert grade(grading, [ERROR_FINDING]) == []


def test_right_keywords_with_an_excluded_severity_is_a_miss():
    grading = case_grading.grading_spec(LENS, LENS_CASE_ENTRY)

    fails = grade(grading, [{**ERROR_FINDING, "severity": "suggestion"}])

    assert any("lost-update" in fail for fail in fails)


def test_verdict_block_becomes_finding_constraints_without_the_lens_rule_id():
    grading = case_grading.grading_spec(LENS, VERDICT_ENTRY)

    assert not grading.clean
    [expected] = grading.spec["expectedFindingIds"]
    assert expected["allOf"] == ["lock"]
    assert expected["severityAnyOf"] == ["error"]
    assert "concurrency.lost-update" not in str(grading.spec)


def test_generalist_finding_in_its_own_words_matches_a_converted_verdict_case():
    grading = case_grading.grading_spec(LENS, VERDICT_ENTRY)

    assert grade(grading, [ERROR_FINDING]) == []
    assert grade(grading, [{**ERROR_FINDING, "severity": "suggestion"}]) != []
    assert grade(grading, [{**ERROR_FINDING, "message": "Names are unclear."}]) != []


def test_severities_with_a_required_count_stand_in_when_no_findings_are_listed():
    block = {
        "expectedStatus": "warn",
        "severities": {"error": {"min": 0, "max": 1}, "warning": {"min": 1}},
        "mustMention": ["lock"],
    }

    grading = case_grading.grading_spec(LENS, {"agents": {LENS: block}})

    assert grading.spec["expectedFindingIds"][0]["severityAnyOf"] == ["warning"]


def test_keywords_alone_leave_the_severity_unconstrained():
    block = {"expectedStatus": "fail", "mustMention": ["lock"]}

    grading = case_grading.grading_spec(LENS, {"agents": {LENS: block}})

    [expected] = grading.spec["expectedFindingIds"]
    assert "severityAnyOf" not in expected
    assert grade(grading, [{**ERROR_FINDING, "severity": "suggestion"}]) == []


def test_pass_verdict_is_a_clean_case_where_any_finding_is_a_false_positive():
    grading = case_grading.grading_spec(
        LENS, {"agents": {LENS: {"expectedStatus": "pass"}}}
    )

    assert grading.clean
    assert grade(grading, []) == []
    assert grade(grading, [ERROR_FINDING]) != []


def test_verdict_block_with_no_keywords_cannot_be_derived():
    entry = {
        "fixture": "no-keywords",
        "agents": {
            LENS: {"expectedStatus": "fail", "severities": {"error": {"min": 1}}}
        },
    }

    with pytest.raises(UsageError, match="no-keywords"):
        case_grading.grading_spec(LENS, entry)


def test_case_without_a_block_for_the_lens_is_refused():
    with pytest.raises(UsageError, match="other-case"):
        case_grading.grading_spec(LENS, {"fixture": "other-case", "agents": {}})


def agents_copy(tmp_path: Path) -> Path:
    agents = tmp_path / "agents-copy"
    shutil.copytree(AGENTS_DIR, agents)
    return agents


def paths_with_agents(agents: Path) -> EvalPaths:
    return dataclasses.replace(EvalPaths.default(), agents_dir=agents)


def break_frontmatter(agents: Path, agent: str) -> None:
    (agents / f"{agent}.md").write_text("no frontmatter here\n", encoding="utf-8")


def remove_agent(agents: Path, agent: str) -> None:
    (agents / f"{agent}.md").unlink()


@pytest.mark.parametrize(
    ("damage", "broken_agent"),
    [
        (break_frontmatter, LENS),
        (break_frontmatter, arms.BASELINE_AGENT),
        (remove_agent, arms.BASELINE_AGENT),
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
        arms, "lens_roster", lambda _dir=None: ((arms.GENERALIST_LABEL, "default"),)
    )

    with pytest.raises(UsageError, match=arms.GENERALIST_LABEL):
        arms.build_arms(arms.GENERALIST_LABEL)


def test_the_cli_exits_2_without_a_traceback_when_an_agent_file_is_unusable(
    lens_world, tmp_path, capsys
):
    agents = agents_copy(tmp_path)
    break_frontmatter(agents, arms.BASELINE_AGENT)
    deps, calls = stubbed(lens_world)
    deps = dataclasses.replace(
        deps, eval_paths=dataclasses.replace(deps.eval_paths, agents_dir=agents)
    )

    code = run_lens(lens_world, deps, "--lens", LENS)

    assert code == 2
    assert calls == []
    assert "Traceback" not in capsys.readouterr().err


def test_unknown_lens_is_rejected_with_the_nearest_match_first():
    with pytest.raises(arms.UnknownLensError) as raised:
        arms.build_arms("concurency-review")

    assert raised.value.valid_names[0] == LENS
    assert set(raised.value.valid_names) == {name for name, _tag in arms.lens_roster()}
    assert raised.value.valid_names[0] in str(raised.value)


TRIALS = 3
RACE_VERDICT = {
    "status": "fail",
    "issues": [
        {
            "severity": "error",
            "file": "counter.py",
            "line": 3,
            "message": "A race: two threads update the total without a lock.",
        }
    ],
    "summary": "One defect.",
}
ASSERT_VERDICT = {
    "status": "fail",
    "issues": [
        {
            "severity": "warning",
            "file": "t.py",
            "line": 1,
            "message": "The assert checks nothing.",
        }
    ],
    "summary": "One defect.",
}
CLEAN_VERDICT = {"status": "pass", "issues": [], "summary": "Nothing to report."}


def stdout_of(verdict: dict) -> process_record.TrialProcessRecord:
    return process_record.TrialProcessRecord(
        exit_code=0,
        stdout=verdict_call(verdict, SONNET_MODEL_ID)["stdout"],
        stderr="",
        timed_out=False,
    )


def reply_by_case(
    arm: str, stem: str, number: int
) -> process_record.TrialProcessRecord:
    """What a model that finds every planted defect says, whichever arm runs."""
    if stem in FINDING_CASES:
        return stdout_of(RACE_VERDICT)
    if stem == OUTSIDE_CASE:
        return stdout_of(ASSERT_VERDICT)
    return stdout_of(CLEAN_VERDICT)


Reply = Callable[[str, str, int], process_record.TrialProcessRecord]


def stubbed(world: LensWorld, reply: Reply = reply_by_case):
    """Deps whose trials run no process; each is logged as `(arm label, case stem)`.

    `reply(arm, stem, n)` answers the nth trial of that arm on that case (1-based).
    """
    calls: list[tuple[str, str]] = []

    def canned_trial(fixture_path, config, _timeout):
        key = (config.arm.label, fixture_path.stem)
        calls.append(key)
        return reply(*key, calls.count(key))

    return dataclasses.replace(world.deps, run_trial=canned_trial), calls


def run_lens(
    world: LensWorld,
    deps: model_effort_ab.Deps,
    *args: str,
    claude_bin: str = "unused-claude",
) -> int:
    argv = [
        *args,
        "--yes",
        "--claude-bin",
        claude_bin,
        "--runs-dir",
        str(world.runs_dir),
    ]
    return lens_validation_run.main(argv, deps=deps)


def arm_blocks(written: dict) -> dict[str, dict]:
    return {arm["label"]: arm for arm in written["arms"]}


def trials_by_case(arm: dict) -> dict[str, list[dict]]:
    return {fixture["stem"]: fixture["trials"] for fixture in arm["fixtures"]}


def test_one_artifact_holds_three_arms_with_three_trials_per_case(lens_world):
    deps, _calls = stubbed(lens_world)

    code = run_lens(lens_world, deps, "--lens", LENS)

    assert code == 0
    written = lens_world.written()
    assert len(lens_world.artifacts) == 1
    assert list(arm_blocks(written)) == ["B-generalist", "B-correctness", LENS]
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
        "B-generalist": {*lens_cases, OUTSIDE_CASE},
        "B-correctness": {*lens_cases, OUTSIDE_CASE},
        LENS: lens_cases,
    }


def test_a_baseline_trial_on_another_lenss_case_is_graded_by_that_cases_own_block(
    lens_world,
):
    deps, _calls = stubbed(lens_world)

    run_lens(lens_world, deps, "--lens", LENS, "--cases", OUTSIDE_CASE)

    arm = arm_blocks(lens_world.written())["B-generalist"]
    assert [trial["outcome"] for trial in trials_by_case(arm)[OUTSIDE_CASE]] == [
        "pass"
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
        "1",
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
    assert sorted(seen) == sorted(cases * 3), "each arm ran each case once"


def trial_outcomes(written: dict, arm: str, case: str) -> list[str]:
    return [
        trial["outcome"] for trial in trials_by_case(arm_blocks(written)[arm])[case]
    ]


def test_no_output_and_a_timeout_are_harness_errors_not_misses(lens_world):
    case = FINDING_CASES[0]
    no_output = process_record.TrialProcessRecord(
        exit_code=0, stdout="", stderr="", timed_out=False
    )
    faults = {
        ("B-generalist", case, 2): no_output,
        ("B-correctness", case, 3): TIMED_OUT_RECORD,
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
    assert kinds[("B-generalist", case, 2)] is TrialKind.HARNESS_ERROR
    assert kinds[("B-correctness", case, 3)] is TrialKind.HARNESS_ERROR
    assert list(kinds.values()).count(TrialKind.HARNESS_ERROR) == 2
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


@pytest.fixture
def harmless_termination_signals():
    """Swap in a no-op SIGTERM/SIGHUP handler so a signal a test sends cannot end pytest."""
    originals = {sig: signal.signal(sig, note_signal) for sig in TERMINATION_SIGNALS}
    yield
    for sig, handler in originals.items():
        signal.signal(sig, handler)


def interrupted_after(trials: int, reply: Reply = reply_by_case) -> Reply:
    """A reply that sends SIGTERM while the `trials`th trial runs."""
    ran: list[None] = []

    def reply_then_terminate(arm: str, stem: str, number: int):
        ran.append(None)
        if len(ran) == trials:
            signal_own_thread(signal.SIGTERM)
        return reply(arm, stem, number)

    return reply_then_terminate


def timing_out(key: tuple[str, str, int], reply: Reply = reply_by_case) -> Reply:
    return lambda *k: TIMED_OUT_RECORD if k == key else reply(*k)


def test_a_resumed_run_repeats_no_finished_trial_and_reruns_harness_errors(
    lens_world, harmless_termination_signals
):
    case = FINDING_CASES[0]
    timed_out = ("B-generalist", case, 2)
    first, first_calls = stubbed(
        lens_world, interrupted_after(16, timing_out(timed_out))
    )

    code = run_lens(lens_world, first, "--lens", LENS)

    assert code == 1
    [artifact_path] = lens_world.artifacts
    assert read_artifact(lens_world.written()).incomplete
    assert len(first_calls) == 16
    second, second_calls = stubbed(lens_world)

    code = run_lens(lens_world, second, "--lens", LENS, "--resume", str(artifact_path))

    assert code == 0
    assert lens_world.artifacts == [artifact_path]
    assert Counter(second_calls) == {
        ("B-generalist", case): 1,
        ("B-correctness", case): 1,
        (LENS, case): 1,
        **{
            (arm, FINDING_CASES[1]): TRIALS
            for arm in ("B-generalist", "B-correctness", LENS)
        },
    }
    finished = read_artifact(lens_world.written())
    assert not finished.incomplete
    live = [trial for trial in finished.trials if not trial.superseded]
    assert Counter((t.arm, t.case_id, t.trial_index) for t in live) == dict.fromkeys(
        [
            (arm, stem, number)
            for arm in ("B-generalist", "B-correctness", LENS)
            for stem in (*FINDING_CASES, CLEAN_CASE)
            for number in range(1, TRIALS + 1)
        ],
        1,
    )
    assert {t.kind for t in live} == {TrialKind.MATCH}
    [replaced] = [trial for trial in finished.trials if trial.superseded]
    assert (replaced.arm, replaced.case_id, replaced.trial_index) == timed_out
    assert replaced.kind is TrialKind.HARNESS_ERROR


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
    assert {arm for arm, _stem in calls} == {"B-generalist", "B-correctness"}
    blocks = arm_blocks(lens_world.written())
    assert list(blocks) == ["B-generalist", "B-correctness", "correctness-review"]
    assert blocks["correctness-review"]["same_as"] == "B-correctness"
    baseline = trials_by_case(blocks["B-correctness"])
    lens = trials_by_case(blocks["correctness-review"])
    assert set(baseline) == {*own, OUTSIDE_CASE}
    assert set(lens) == set(own)
    for stem in own:
        assert [t["outcome"] for t in lens[stem]] == [
            t["outcome"] for t in baseline[stem]
        ]
        assert {t["arm"] for t in lens[stem]} == {"correctness-review"}


def test_progress_goes_to_stderr_one_line_per_trial_with_spend_against_the_estimate(
    lens_world, capsys
):
    deps, calls = stubbed(lens_world)

    run_lens(lens_world, deps, "--lens", LENS)

    captured = capsys.readouterr()
    assert captured.out == ""
    lines = [line for line in captured.err.splitlines() if " spent " in line]
    pattern = re.compile(
        r"^(\S+) (\S+) ([123])/3 spent \$(\d+\.\d{4}) of \$(\d+\.\d{4})$"
    )
    assert all(pattern.match(line) for line in lines), lines
    assert len(lines) == len(calls)
    spent = [float(pattern.match(line).group(4)) for line in lines]
    assert spent == sorted(spent)
    assert lines[0].startswith(f"B-generalist {CLEAN_CASE} 1/3 spent $0.0100 of ")
    assert spent[-1] == pytest.approx(len(calls) * 0.01)


def test_a_resumed_runs_progress_counts_what_the_earlier_run_spent(
    lens_world, harmless_termination_signals, capsys
):
    first, first_calls = stubbed(lens_world, interrupted_after(5))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    capsys.readouterr()
    second, _calls = stubbed(lens_world)

    run_lens(lens_world, second, "--lens", LENS, "--resume", str(artifact_path))

    [first_line, *_rest] = [
        line for line in capsys.readouterr().err.splitlines() if " spent " in line
    ]
    assert f" spent ${(len(first_calls) + 1) * 0.01:.4f} of " in first_line


def test_resume_is_refused_for_another_lens(
    lens_world, harmless_termination_signals, capsys
):
    first, _calls = stubbed(lens_world, interrupted_after(2))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    second, calls = stubbed(lens_world)

    code = run_lens(
        lens_world, second, "--lens", OTHER_LENS, "--resume", str(artifact_path)
    )

    assert code == 2
    assert calls == []
    assert f"validates lens {LENS!r}" in capsys.readouterr().err


@pytest.mark.parametrize("option", [("--trials", "2"), ("--cases", OUTSIDE_CASE)])
def test_resume_takes_trials_and_cases_from_the_artifact(
    lens_world, harmless_termination_signals, capsys, option
):
    first, _calls = stubbed(lens_world, interrupted_after(2))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    second, calls = stubbed(lens_world)

    code = run_lens(
        lens_world, second, "--lens", LENS, "--resume", str(artifact_path), *option
    )

    assert code == 2
    assert calls == []
    assert "drop --trials and --cases" in capsys.readouterr().err


def test_resume_is_refused_when_the_lens_corpus_has_grown(
    lens_world, harmless_termination_signals, capsys
):
    first, _calls = stubbed(lens_world, interrupted_after(2))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    write_case(lens_world.root, "lost-update-c", LENS, finding_block("race"))
    second, calls = stubbed(lens_world)

    code = run_lens(lens_world, second, "--lens", LENS, "--resume", str(artifact_path))

    assert code == 2
    assert calls == []
    assert "the cases changed" in capsys.readouterr().err


def test_resume_is_refused_when_an_arms_model_changed(
    lens_world, harmless_termination_signals, tmp_path, capsys
):
    first, _calls = stubbed(lens_world, interrupted_after(2))
    run_lens(lens_world, first, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    agents = tmp_path / "agents-copy"
    shutil.copytree(AGENTS_DIR, agents)
    lens_file = agents / f"{LENS}.md"
    lens_file.write_text(
        lens_file.read_text(encoding="utf-8").replace(
            "model: haiku", "model: sonnet", 1
        ),
        encoding="utf-8",
    )
    second, calls = stubbed(lens_world)
    second = dataclasses.replace(
        second,
        eval_paths=dataclasses.replace(second.eval_paths, agents_dir=agents),
    )

    code = run_lens(lens_world, second, "--lens", LENS, "--resume", str(artifact_path))

    assert code == 2
    assert calls == []
    assert "model, effort or prompt source changed" in capsys.readouterr().err


def test_resuming_a_finished_run_has_nothing_to_run(lens_world, capsys):
    deps, _calls = stubbed(lens_world)
    run_lens(lens_world, deps, "--lens", LENS)
    [artifact_path] = lens_world.artifacts
    before = artifact_path.read_text(encoding="utf-8")
    again, calls = stubbed(lens_world)

    code = run_lens(lens_world, again, "--lens", LENS, "--resume", str(artifact_path))

    assert code == 2
    assert calls == []
    assert artifact_path.read_text(encoding="utf-8") == before
    assert "nothing to resume" in capsys.readouterr().err
