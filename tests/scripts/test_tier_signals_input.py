"""tests/scripts/test_tier_signals_input.py — input-size and history signals."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "escalate_tier.py"
LIB = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "lib"
sys.path.insert(0, str(LIB))

import tier_log
from tier_signals import contract, input_signals

RUN_ID = "run-1"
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


def test_window_constants_are_pinned() -> None:
    # Retuning a window or the ratio must update the plan (tier escalation slice) and this test.
    assert (
        input_signals.USABLE_FRACTION_PERCENT,
        input_signals.CHARS_PER_TOKEN,
        input_signals.TIER_WINDOW_TOKENS,
    ) == (40, 4, {"haiku": 200_000, "sonnet": 200_000, "opus": 1_000_000})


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
    assert json.loads(done.stdout)["escalatable"] is False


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
