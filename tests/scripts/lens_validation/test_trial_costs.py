"""Measured trial costs: what the artifacts give, the file that keeps them, and the committed file."""

from __future__ import annotations

import json
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import lens_costs
import lens_trial_costs
import pytest
from lens_artifacts import CORRECTNESS, ERROR, LENS, corpus_run, set_trial
from lens_validation import trial_costs
from lens_validation.lens_run import artifact_paths
from model_effort.errors import UsageError

from _repo_root import REPO_ROOT

SMALL = {"findings": 1, "clean": 0}


def write(path: Path, raw: dict) -> Path:
    path.write_text(json.dumps(raw), encoding="utf-8")
    return path


def test_an_arm_costs_the_mean_over_the_trials_of_every_run(tmp_path):
    short = write(tmp_path / "a.json", corpus_run(LENS, {}, cost=0.1, **SMALL))
    long = write(
        tmp_path / "b.json",
        corpus_run(LENS, {}, findings=3, clean=0, cost=0.5, run_id="run-2"),
    )

    arm = trial_costs.measure([short, long]).arms[LENS]

    # 3 trials at $0.10 and 9 at $0.50; a mean of the two runs' means would say $0.30.
    assert (arm.model, arm.trials, arm.per_trial_usd) == ("sonnet", 12, 0.4)


@pytest.mark.parametrize(
    "change",
    [
        {"cost_reported": False},
        {"outcome": ERROR, "error": "boom"},
    ],
    ids=["cost not reported", "harness error"],
)
def test_a_trial_that_does_not_say_what_a_trial_costs_is_left_out(tmp_path, change):
    raw = corpus_run(LENS, {}, cost=0.2, **SMALL)
    set_trial(raw, LENS, "f000", 1, cost_usd=0.0, **change)

    arm = trial_costs.measure([write(tmp_path / "a.json", raw)]).arms[LENS]

    assert (arm.trials, arm.per_trial_usd) == (2, 0.2)


def test_correctness_review_is_measured_once_as_the_baseline(tmp_path):
    raw = corpus_run("correctness-review", {}, **SMALL)

    arms = trial_costs.measure([write(tmp_path / "a.json", raw)]).arms

    assert set(arms) == {"B-generalist", CORRECTNESS}


def test_an_arm_that_ran_on_two_models_is_refused(tmp_path):
    first = write(tmp_path / "a.json", corpus_run(LENS, {}, **SMALL))
    moved = corpus_run(LENS, {}, run_id="run-2", **SMALL)
    for arm in moved["arms"]:
        arm["model"] = "haiku"
    second = write(tmp_path / "b.json", moved)

    with pytest.raises(UsageError, match=r"b\.json.*ran on haiku, but on sonnet"):
        trial_costs.measure([first, second])


def test_a_run_listed_twice_is_refused(tmp_path):
    path = write(tmp_path / "a.json", corpus_run(LENS, {}, **SMALL))

    with pytest.raises(UsageError, match="run-1 is listed twice"):
        trial_costs.measure([path, path])


def test_an_incomplete_run_is_refused(tmp_path):
    raw = corpus_run(LENS, {}, status="incomplete", **SMALL)

    with pytest.raises(UsageError, match="incomplete"):
        trial_costs.measure([write(tmp_path / "a.json", raw)])


def test_a_written_file_reads_back_as_the_same_costs(tmp_path):
    costs = lens_costs.costs_of({"B-generalist": 0.03, LENS: 0.2})
    path = tmp_path / "costs.json"
    path.write_text(trial_costs.render_trial_costs(costs, []), encoding="utf-8")

    assert trial_costs.read_trial_costs(path) == costs


def test_a_missing_file_measures_nothing(tmp_path):
    assert trial_costs.read_trial_costs(tmp_path / "absent.json").arms == {}


@pytest.mark.parametrize(
    "changes",
    [
        {"schema_version": 2},
        {"arms": []},
        {"arms": {LENS: {"model": "haiku", "trials": 3}}},
        {"arms": {LENS: {"model": None, "trials": 3, "per_trial_usd": 0.2}}},
        {"arms": {LENS: {"model": "haiku", "trials": 0, "per_trial_usd": 0.2}}},
        {"arms": {LENS: 3}},
        {
            "arms": {
                LENS: {"model": "haiku", "trials": 3, "per_trial_usd": float("inf")}
            }
        },
        {"arms": {LENS: {"model": "haiku", "trials": 3, "per_trial_usd": 0}}},
        {"arms": {LENS: {"model": "haiku", "trials": 3, "per_trial_usd": True}}},
    ],
    ids=[
        "other schema",
        "arms a list",
        "no cost",
        "no model",
        "no trials",
        "entry not an object",
        "infinite cost",
        "zero cost",
        "boolean cost",
    ],
)
def test_a_damaged_file_is_refused_and_named(tmp_path, changes):
    path = lens_costs.write_trial_costs(tmp_path / "costs.json", {LENS: 0.2})

    with pytest.raises(UsageError, match=r"costs\.json"):
        trial_costs.read_trial_costs(lens_costs.edited(path, **changes))


@pytest.mark.parametrize("text", ['{"schema_version": 1, "arms": {', "[]", ""])
def test_a_torn_or_foreign_file_is_refused_not_read_as_nothing_measured(tmp_path, text):
    path = tmp_path / "costs.json"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(UsageError, match=r"costs\.json"):
        trial_costs.read_trial_costs(path)


def test_an_arm_whose_trials_cost_nothing_is_refused(tmp_path):
    path = write(tmp_path / "a.json", corpus_run(LENS, {}, cost=0.0, **SMALL))

    with pytest.raises(UsageError, match=LENS):
        trial_costs.measure([path])


def test_the_command_refuses_an_incomplete_run_and_writes_nothing(tmp_path, capsys):
    runs = tmp_path / "runs"
    runs.mkdir()
    write(runs / "a.json", corpus_run(LENS, {}, status="incomplete", **SMALL))
    out = tmp_path / "costs.json"

    code = lens_trial_costs.main(["--runs", str(runs), "--out", str(out)])

    assert code == 2
    assert "incomplete" in capsys.readouterr().err
    assert not out.exists()


def test_the_committed_file_is_what_its_runs_measure():
    committed = trial_costs.TRIAL_COSTS_PATH.read_text(encoding="utf-8")
    paths = [REPO_ROOT / run for run in json.loads(committed)["runs"]]

    assert (
        trial_costs.render_trial_costs(trial_costs.measure(paths), paths) == committed
    )


def test_the_command_writes_the_costs_of_a_directory_of_runs(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    write(runs / "a.json", corpus_run(LENS, {}, cost=0.2, **SMALL))
    out = tmp_path / "costs.json"

    code = lens_trial_costs.main(["--runs", str(runs), "--out", str(out)])

    assert code == 0
    assert trial_costs.read_trial_costs(out) == trial_costs.measure(
        artifact_paths(runs)
    )
