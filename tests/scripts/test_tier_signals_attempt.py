"""tests/scripts/test_tier_signals_attempt.py — after-attempt signals."""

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

RUN_ID = "run-1"
TASK_TYPE = "worker:build"


def decide(
    tmp_path: Path,
    *,
    model: str = "sonnet",
    task_type: str = TASK_TYPE,
    run_id: str = RUN_ID,
    failed_attempt_tier: str | None = None,
) -> dict:
    agents = tmp_path / "agents"
    evidence = tmp_path / "evidence"
    root = tmp_path / "repo"
    for directory in (agents, evidence, root):
        directory.mkdir(exist_ok=True)
    (agents / "worker.md").write_text(
        f"---\nname: worker\nmodel: {model}\n---\nbody\n", encoding="utf-8"
    )
    argv = [
        sys.executable,
        str(SCRIPT),
        "decide",
        "--root",
        str(root),
        "--run-id",
        run_id,
        "--agent",
        "worker",
        "--skill",
        "build",
        "--task-type",
        task_type,
        "--dispatch-kind",
        "build",
        "--evidence-dir",
        str(evidence),
    ]
    if failed_attempt_tier:
        argv += ["--failed-attempt-tier", failed_attempt_tier]
    done = subprocess.run(
        argv,
        capture_output=True,
        text=True,
        env={
            "PATH": "/usr/bin:/bin",
            "DEV_TEAM_AGENTS_DIR": str(agents),
            "DEV_TEAM_TIER_ESCALATION": "on",
        },
        cwd=root,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    return {
        "dispatch": out["dispatch_tier"],
        "fired": [s["id"] for s in out["signals"]],
    }


def write_validator_exit(tmp_path: Path, status: str) -> None:
    evidence = tmp_path / "evidence"
    evidence.mkdir(exist_ok=True)
    (evidence / "validator.exit").write_text(status, encoding="utf-8")


def record(
    tmp_path: Path,
    results: list[str],
    *,
    run_id: str = RUN_ID,
    tier: str = "sonnet",
    task_type: str = TASK_TYPE,
) -> None:
    root = tmp_path / "repo"
    root.mkdir(exist_ok=True)
    for n, result in enumerate(results):
        tier_log.append_row(
            root,
            {
                "ts": float(n),
                "run_id": run_id,
                "task_type": task_type,
                "tier": tier,
                "result": result,
            },
        )


def test_validator_exit_1_sends_the_retry_one_tier_above_the_failed_attempt(
    tmp_path: Path,
) -> None:
    write_validator_exit(tmp_path, "1")
    assert decide(tmp_path, failed_attempt_tier="sonnet") == {
        "dispatch": "opus",
        "fired": ["schema-invalid"],
    }


def test_validator_exit_0_does_not_fire_schema_invalid(tmp_path: Path) -> None:
    write_validator_exit(tmp_path, "0\n")
    assert decide(tmp_path) == {"dispatch": "sonnet", "fired": []}


@pytest.mark.parametrize("text", ["2", "", "bad", "137"])
def test_a_validator_crash_or_unreadable_status_is_not_a_schema_failure(
    tmp_path: Path, text: str
) -> None:
    write_validator_exit(tmp_path, text)
    assert decide(tmp_path)["fired"] == []


def test_two_failed_attempts_send_the_next_attempt_one_tier_up(tmp_path: Path) -> None:
    record(tmp_path, ["fail", "fail"])
    assert decide(tmp_path, failed_attempt_tier="sonnet") == {
        "dispatch": "opus",
        "fired": ["gate-failed-twice"],
    }


def test_one_failed_attempt_repeats_at_the_same_tier(tmp_path: Path) -> None:
    record(tmp_path, ["fail"])
    assert decide(tmp_path, failed_attempt_tier="sonnet") == {
        "dispatch": "sonnet",
        "fired": [],
    }


def test_a_passed_attempt_ends_the_run(tmp_path: Path) -> None:
    record(tmp_path, ["fail", "pass", "fail"])
    assert decide(tmp_path)["fired"] == []


def test_failures_do_not_carry_into_a_new_run(tmp_path: Path) -> None:
    record(tmp_path, ["fail", "fail"], run_id="previous-run")
    assert decide(tmp_path, run_id="new-run")["fired"] == []


def test_another_task_types_failures_in_the_same_run_do_not_count(
    tmp_path: Path,
) -> None:
    record(tmp_path, ["fail", "fail"], task_type="worker:test-writing")
    assert decide(tmp_path)["fired"] == []


def test_failures_of_the_decided_task_type_count_amid_another_types_rows(
    tmp_path: Path,
) -> None:
    record(tmp_path, ["fail"], task_type=TASK_TYPE)
    record(tmp_path, ["pass"], task_type="worker:test-writing")
    record(tmp_path, ["fail"], task_type=TASK_TYPE)
    assert decide(tmp_path)["fired"] == ["gate-failed-twice"]


def test_failures_of_different_gates_count_together(tmp_path: Path) -> None:
    # An outcome row records pass or fail per attempt, not which gate failed.
    record(tmp_path, ["fail", "fail"])
    assert decide(tmp_path)["fired"] == ["gate-failed-twice"]


TEST_WRITING = "worker:test-writing"


def write_mutation_report(
    tmp_path: Path, *, killed: int, survived: int, break_at: float | None = None
) -> None:
    evidence = tmp_path / "evidence"
    evidence.mkdir(exist_ok=True)
    mutants = [{"status": "Killed"}] * killed + [{"status": "Survived"}] * survived
    report: dict = {"files": {"src/a.py": {"mutants": mutants}}}
    if break_at is not None:
        report["thresholds"] = {"high": 90, "low": 70, "break": break_at}
    (evidence / "mutation.json").write_text(json.dumps(report), encoding="utf-8")


def write_gate_record(tmp_path: Path, decision: str) -> None:
    evidence = tmp_path / "evidence"
    evidence.mkdir(exist_ok=True)
    (evidence / "mutation-gate.json").write_text(
        json.dumps({"decision": decision, "reason": "x"}), encoding="utf-8"
    )


def test_a_score_below_the_configured_break_threshold_raises_a_test_writing_dispatch(
    tmp_path: Path,
) -> None:
    write_mutation_report(tmp_path, killed=7, survived=3, break_at=80)
    assert decide(tmp_path, task_type=TEST_WRITING) == {
        "dispatch": "opus",
        "fired": ["weak-tests"],
    }


def test_a_score_equal_to_the_break_threshold_does_not_fire(tmp_path: Path) -> None:
    write_mutation_report(tmp_path, killed=8, survived=2, break_at=80)
    assert decide(tmp_path, task_type=TEST_WRITING)["fired"] == []


def test_without_a_configured_threshold_the_default_applies(tmp_path: Path) -> None:
    write_mutation_report(tmp_path, killed=59, survived=41)
    assert decide(tmp_path, task_type=TEST_WRITING)["fired"] == ["weak-tests"]
    write_mutation_report(tmp_path, killed=60, survived=40)
    assert decide(tmp_path, task_type=TEST_WRITING)["fired"] == []


def test_a_gate_block_fires_without_a_report(tmp_path: Path) -> None:
    write_gate_record(tmp_path, "block")
    assert decide(tmp_path, task_type=TEST_WRITING)["fired"] == ["weak-tests"]


def test_a_gate_record_that_did_not_block_does_not_fire(tmp_path: Path) -> None:
    write_gate_record(tmp_path, "approve")
    assert decide(tmp_path, task_type=TEST_WRITING)["fired"] == []


def test_a_report_with_no_scored_mutants_does_not_fire(tmp_path: Path) -> None:
    write_mutation_report(tmp_path, killed=0, survived=0, break_at=80)
    assert decide(tmp_path, task_type=TEST_WRITING)["fired"] == []


def test_a_dispatch_that_is_not_test_writing_is_ignored(tmp_path: Path) -> None:
    write_mutation_report(tmp_path, killed=1, survived=9, break_at=80)
    write_gate_record(tmp_path, "block")
    assert decide(tmp_path, task_type="worker:code-review")["fired"] == []


def write_recorder(
    tmp_path: Path,
    *,
    failed_calls: int = 0,
    edits_by_file: dict | None = None,
    no_change_turns: int = 0,
) -> None:
    evidence = tmp_path / "evidence"
    evidence.mkdir(exist_ok=True)
    (evidence / "recorder.json").write_text(
        json.dumps(
            {
                "failed_calls": failed_calls,
                "edits_by_file": edits_by_file or {},
                "no_change_turns": no_change_turns,
            }
        ),
        encoding="utf-8",
    )


def test_failed_tool_calls_at_the_threshold_raise_the_dispatch(tmp_path: Path) -> None:
    write_recorder(tmp_path, failed_calls=5)
    assert decide(tmp_path) == {"dispatch": "opus", "fired": ["tool-errors"]}


def test_one_below_the_tool_error_threshold_does_not_fire(tmp_path: Path) -> None:
    write_recorder(tmp_path, failed_calls=4)
    assert decide(tmp_path)["fired"] == []


def test_one_file_edited_three_times_stalls(tmp_path: Path) -> None:
    write_recorder(tmp_path, edits_by_file={"a.py": 3, "b.py": 1})
    assert decide(tmp_path) == {"dispatch": "opus", "fired": ["stall"]}


def test_edits_spread_across_files_do_not_stall(tmp_path: Path) -> None:
    write_recorder(tmp_path, edits_by_file={"a.py": 2, "b.py": 2, "c.py": 2})
    assert decide(tmp_path)["fired"] == []


def test_turns_with_no_file_change_at_the_threshold_stall(tmp_path: Path) -> None:
    write_recorder(tmp_path, no_change_turns=8)
    assert decide(tmp_path)["fired"] == ["stall"]


def test_one_below_the_idle_turn_threshold_does_not_stall(tmp_path: Path) -> None:
    write_recorder(tmp_path, no_change_turns=7)
    assert decide(tmp_path)["fired"] == []


def test_stall_fires_once_when_both_conditions_hold(tmp_path: Path) -> None:
    write_recorder(tmp_path, edits_by_file={"a.py": 9}, no_change_turns=9)
    assert decide(tmp_path)["fired"] == ["stall"]


@pytest.mark.parametrize(
    "text", ["[]", '{"failed_calls": "9"}', '{"edits_by_file": 3}']
)
def test_a_recorder_file_of_the_wrong_shape_does_not_fire(
    tmp_path: Path, text: str
) -> None:
    (tmp_path / "evidence").mkdir()
    (tmp_path / "evidence" / "recorder.json").write_text(text, encoding="utf-8")
    assert decide(tmp_path)["fired"] == []
