"""The lens-validation run: its arms and the cascade CLI over a stub model."""

from __future__ import annotations

import dataclasses
import re
import shutil
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from ab_constants import SONNET_MODEL_ID
from ab_results import TIMED_OUT_RECORD
from ab_stub_claude import StubClaude, verdict_call
from lens_run import (
    CLEAN_VERDICT,
    TRIALS,
    arm_blocks,
    reply_by_case,
    run_lens,
    stdout_of,
    stubbed,
    trials_by_case,
)
from lens_validation import arms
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
from model_effort.agent_file import load_agent_file
from model_effort.artifact import read_artifact
from model_effort.errors import UsageError
from model_effort.fixtures import staged_name
from model_effort.outcome import TrialKind
from model_effort.paths import AGENTS_DIR, EvalPaths


def frontmatter_of(agent: str) -> dict:
    return load_agent_file(agent, AGENTS_DIR).frontmatter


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
