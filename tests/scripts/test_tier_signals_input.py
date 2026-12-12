"""tests/scripts/test_tier_signals_input.py — input-size and history signals."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "escalate_tier.py"
LIB = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "lib"
sys.path.insert(0, str(LIB))

import tier_log
from tier_signals import contract, input_signals

RUN_ID = "run-1"
TASK_TYPE = "worker:code-review"
DAY = 86400
WINDOW = 7 * DAY
PRIOR_FAILURES = 2
NOW = 10_000_000.0
SONNET_USABLE = input_signals.usable_chars("sonnet")
OPUS_USABLE = input_signals.usable_chars("opus")


def run_decide(
    tmp_path: Path,
    *,
    input_size: int | None = None,
    model: str = "sonnet",
    on: bool = True,
) -> subprocess.CompletedProcess[str]:
    agents = tmp_path / "agents"
    evidence = tmp_path / "evidence"
    root = tmp_path / "repo"
    for directory in (agents, evidence, root):
        directory.mkdir(exist_ok=True)
    (agents / "worker.md").write_text(
        f"---\nname: worker\nmodel: {model}\n---\nbody\n", encoding="utf-8"
    )
    if input_size is not None:
        (evidence / "input.size").write_text(str(input_size), encoding="utf-8")
    env = {"PATH": "/usr/bin:/bin", "DEV_TEAM_AGENTS_DIR": str(agents)}
    if on:
        env["DEV_TEAM_TIER_ESCALATION"] = "on"
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "decide",
            "--root",
            str(root),
            "--run-id",
            RUN_ID,
            "--agent",
            "worker",
            "--skill",
            "code-review",
            "--task-type",
            "worker:code-review",
            "--dispatch-kind",
            "review",
            "--evidence-dir",
            str(evidence),
        ],
        capture_output=True,
        text=True,
        env=env,
        cwd=root,
        check=False,
    )


def fired_ids(done: subprocess.CompletedProcess[str]) -> list[str]:
    return [s["id"] for s in json.loads(done.stdout)["signals"]]


def test_usable_window_is_forty_percent_of_the_window_in_chars() -> None:
    assert input_signals.usable_chars("sonnet") == 320_000
    assert input_signals.usable_chars("opus") == 1_600_000


def test_input_at_the_start_tier_window_does_not_fire(tmp_path: Path) -> None:
    done = run_decide(tmp_path, input_size=SONNET_USABLE)
    assert done.returncode == 0, done.stderr
    assert fired_ids(done) == []
    assert json.loads(done.stdout)["dispatch"] == "sonnet"


def test_input_one_past_the_start_window_moves_up_to_opus(tmp_path: Path) -> None:
    done = run_decide(tmp_path, input_size=SONNET_USABLE + 1)
    assert done.returncode == 0, done.stderr
    assert fired_ids(done) == ["context-overflow"]
    assert json.loads(done.stdout)["dispatch"] == "opus"


def test_input_at_the_largest_window_still_fits_opus(tmp_path: Path) -> None:
    done = run_decide(tmp_path, input_size=OPUS_USABLE)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["dispatch"] == "opus"


def test_input_no_tier_holds_stops_with_exit_3_and_names_the_size(
    tmp_path: Path,
) -> None:
    size = OPUS_USABLE + 1
    done = run_decide(tmp_path, input_size=size)
    assert done.returncode == 3
    assert str(size) in done.stderr


def test_a_stop_writes_a_row_marked_stop(tmp_path: Path) -> None:
    run_decide(tmp_path, input_size=OPUS_USABLE + 1)
    rows = tier_log.read_rows(tmp_path / "repo", tier_log.KIND_DECISION)
    assert [row["outcome"] for row in rows] == ["stop"]


def test_stop_does_not_fire_with_escalation_off(tmp_path: Path) -> None:
    done = run_decide(tmp_path, input_size=OPUS_USABLE + 1, on=False)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["dispatch"] == "sonnet"


@pytest.mark.parametrize("text", ["", "not-a-number", "12.5"])
def test_unreadable_input_size_does_not_fire(tmp_path: Path, text: str) -> None:
    run_decide(tmp_path)
    (tmp_path / "evidence" / "input.size").write_text(text, encoding="utf-8")
    done = run_decide(tmp_path)
    assert done.returncode == 0, done.stderr
    assert fired_ids(done) == []


def test_missing_input_size_does_not_fire(tmp_path: Path) -> None:
    done = run_decide(tmp_path)
    assert done.returncode == 0, done.stderr
    assert fired_ids(done) == []


def test_opus_agent_over_its_window_stops(tmp_path: Path) -> None:
    done = run_decide(tmp_path, input_size=OPUS_USABLE + 1, model="opus")
    assert done.returncode == 3


def test_full_model_id_agent_is_never_changed(tmp_path: Path) -> None:
    done = run_decide(tmp_path, input_size=OPUS_USABLE + 1, model="claude-sonnet-5-5")
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["escalatable"] is False
    assert out["dispatch"] == "claude-sonnet-5-5"


def test_signal_result_shapes(tmp_path: Path) -> None:
    evidence = tmp_path
    ctx = contract.Ctx(
        agent="worker",
        skill="s",
        task_type="worker:s",
        dispatch_kind="review",
        scope_files=(),
        run_id=RUN_ID,
        start="sonnet",
        failed_attempt_tier=None,
        evidence_dir=evidence,
        clock=lambda: 0.0,
    )
    (evidence / "input.size").write_text(str(SONNET_USABLE + 1), encoding="utf-8")
    fit = input_signals.context_overflow(ctx)
    assert (fit.kind, fit.tier, fit.base) == ("fit", "opus", "start")
    (evidence / "input.size").write_text(str(OPUS_USABLE + 1), encoding="utf-8")
    stop = input_signals.context_overflow(ctx)
    assert (stop.kind, stop.tier) == ("stop", None)


def outcome_row(
    ts: float, *, tier: str = "sonnet", result: str = "fail", task_type: str = TASK_TYPE
) -> dict:
    return {
        "ts": ts,
        "run_id": RUN_ID,
        "task_type": task_type,
        "tier": tier,
        "result": result,
    }


def prior_failure_fires(tmp_path: Path, rows: list[dict]) -> bool:
    for row in rows:
        tier_log.append_row(tmp_path, row)
    ctx = contract.Ctx(
        agent="worker",
        skill="code-review",
        task_type=TASK_TYPE,
        dispatch_kind="review",
        scope_files=(),
        run_id=RUN_ID,
        start="sonnet",
        failed_attempt_tier=None,
        evidence_dir=tmp_path,
        clock=lambda: NOW,
        root=tmp_path,
    )
    return input_signals.prior_failure(ctx) is not None


@pytest.mark.parametrize(
    ("count", "fires"), [(PRIOR_FAILURES - 1, False), (PRIOR_FAILURES, True)]
)
def test_prior_failure_fires_at_the_count(
    tmp_path: Path, count: int, fires: bool
) -> None:
    rows = [outcome_row(NOW - n) for n in range(count)]
    assert prior_failure_fires(tmp_path, rows) is fires


def test_failure_on_the_window_edge_counts(tmp_path: Path) -> None:
    rows = [outcome_row(NOW - WINDOW)] * PRIOR_FAILURES
    assert prior_failure_fires(tmp_path, rows) is True


def test_failures_one_second_past_the_edge_lapse(tmp_path: Path) -> None:
    rows = [outcome_row(NOW - WINDOW - 1)] * PRIOR_FAILURES
    assert prior_failure_fires(tmp_path, rows) is False


def test_failures_at_another_tier_do_not_count(tmp_path: Path) -> None:
    rows = [outcome_row(NOW - 1, tier="opus")] * (PRIOR_FAILURES + 3)
    assert prior_failure_fires(tmp_path, rows) is False


def test_failures_of_another_task_type_do_not_count(tmp_path: Path) -> None:
    rows = [outcome_row(NOW - 1, task_type="other:skill")] * PRIOR_FAILURES
    assert prior_failure_fires(tmp_path, rows) is False


def test_passing_outcomes_do_not_count(tmp_path: Path) -> None:
    passes = [outcome_row(NOW - 1, result="pass")] * 5
    assert prior_failure_fires(tmp_path, passes) is False


def test_passing_outcomes_do_not_cancel_failures(tmp_path: Path) -> None:
    fails = [outcome_row(NOW - 1)] * PRIOR_FAILURES
    passes = [outcome_row(NOW - 1, result="pass")] * 5
    assert prior_failure_fires(tmp_path, passes + fails) is True


def test_rows_with_a_non_numeric_timestamp_are_ignored(tmp_path: Path) -> None:
    rows = [outcome_row("yesterday")] * PRIOR_FAILURES
    assert prior_failure_fires(tmp_path, rows) is False


def test_prior_failure_result_shape(tmp_path: Path) -> None:
    for n in range(PRIOR_FAILURES):
        tier_log.append_row(tmp_path, outcome_row(NOW - n))
    ctx = contract.Ctx(
        "worker",
        "s",
        TASK_TYPE,
        "review",
        (),
        RUN_ID,
        "sonnet",
        None,
        tmp_path,
        lambda: NOW,
        tmp_path,
    )
    result = input_signals.prior_failure(ctx)
    assert (result.kind, result.base, result.tier) == ("step", "start", None)


def test_haiku_start_overflows_straight_to_opus(tmp_path: Path) -> None:
    done = run_decide(tmp_path, input_size=SONNET_USABLE + 1, model="haiku")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["dispatch"] == "opus"


def test_prior_failure_raises_one_tier_through_decide(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    for n in range(PRIOR_FAILURES):
        earlier_run = {**outcome_row(time.time() - n), "run_id": "earlier-run"}
        tier_log.append_row(root, earlier_run)
    done = run_decide(tmp_path)
    assert done.returncode == 0, done.stderr
    assert fired_ids(done) == ["prior-failure"]
    assert json.loads(done.stdout)["dispatch"] == "opus"
