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
    return {"dispatch": out["dispatch"], "fired": [s["id"] for s in out["signals"]]}


def write_validator_exit(tmp_path: Path, status: str) -> None:
    evidence = tmp_path / "evidence"
    evidence.mkdir(exist_ok=True)
    (evidence / "validator.exit").write_text(status, encoding="utf-8")


def record(
    tmp_path: Path, results: list[str], *, run_id: str = RUN_ID, tier: str = "sonnet"
) -> None:
    root = tmp_path / "repo"
    root.mkdir(exist_ok=True)
    for n, result in enumerate(results):
        tier_log.append_row(
            root,
            {
                "ts": float(n),
                "run_id": run_id,
                "task_type": TASK_TYPE,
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


def test_failures_of_different_gates_count_together(tmp_path: Path) -> None:
    # An outcome row records pass or fail per attempt, not which gate failed.
    record(tmp_path, ["fail", "fail"])
    assert decide(tmp_path)["fired"] == ["gate-failed-twice"]
