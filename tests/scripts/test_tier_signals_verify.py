"""tests/scripts/test_tier_signals_verify.py — verification signals (refuted, disagreement)."""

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

from tier_signals import verify_signals


def issue(message: str, severity: str = "warning") -> dict:
    return {
        "file": "a.py",
        "line": 3,
        "severity": severity,
        "message": message,
        "category": "c",
    }


def write_verdict(evidence: Path, verdict: str, tier: str, final: bool = False) -> None:
    evidence.mkdir(exist_ok=True)
    (evidence / "verdict.json").write_text(
        json.dumps({"verdict": verdict, "tier": tier, "final": final}), encoding="utf-8"
    )


def write_outputs(evidence: Path, outputs: list[tuple[str, list[dict]]]) -> None:
    (evidence / "outputs").mkdir(parents=True, exist_ok=True)
    for n, (tier, issues) in enumerate(outputs):
        (evidence / "outputs" / f"{n}.json").write_text(
            json.dumps({"tier": tier, "issues": issues}), encoding="utf-8"
        )


def decide(tmp_path: Path, model: str = "sonnet") -> dict:
    agents = tmp_path / "agents"
    root = tmp_path / "repo"
    agents.mkdir(exist_ok=True)
    root.mkdir(exist_ok=True)
    (agents / "verifier.md").write_text(
        f"---\nname: verifier\nmodel: {model}\n---\n", encoding="utf-8"
    )
    done = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "decide",
            "--root",
            str(root),
            "--run-id",
            "r1",
            "--agent",
            "verifier",
            "--skill",
            "code-review",
            "--task-type",
            "verifier:code-review",
            "--dispatch-kind",
            "review",
            "--evidence-dir",
            str(tmp_path / "evidence"),
        ],
        capture_output=True,
        text=True,
        check=False,
        env={
            "PATH": "/usr/bin:/bin",
            "DEV_TEAM_AGENTS_DIR": str(agents),
            "DEV_TEAM_TIER_ESCALATION": "on",
        },
    )
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    return {"dispatch": out["dispatch"], "fired": [s["id"] for s in out["signals"]]}


def test_refuted_verdict_from_sonnet_sends_the_second_check_to_opus(
    tmp_path: Path,
) -> None:
    write_verdict(tmp_path / "evidence", "REFUTED", "sonnet")
    assert decide(tmp_path) == {"dispatch": "opus", "fired": ["refuted"]}


@pytest.mark.parametrize("verdict", ["CONFIRMED", "PLAUSIBLE"])
def test_kept_verdicts_do_not_fire_refuted(tmp_path: Path, verdict: str) -> None:
    write_verdict(tmp_path / "evidence", verdict, "sonnet")
    assert decide(tmp_path) == {"dispatch": "sonnet", "fired": []}


def test_a_final_refuted_verdict_does_not_fire_again(tmp_path: Path) -> None:
    write_verdict(tmp_path / "evidence", "REFUTED", "opus", final=True)
    assert decide(tmp_path, model="opus") == {"dispatch": "opus", "fired": []}


def test_refuted_from_an_opus_verifier_stays_at_opus(tmp_path: Path) -> None:
    write_verdict(tmp_path / "evidence", "REFUTED", "opus")
    assert decide(tmp_path, model="opus")["dispatch"] == "opus"


def test_a_second_check_overturns_a_refutation() -> None:
    first = {"verdict": "REFUTED"}
    second = {"verdict": "CONFIRMED"}
    assert verify_signals.final_verdict(first, second) == "CONFIRMED"


def test_a_refuted_second_check_is_the_final_verdict() -> None:
    assert (
        verify_signals.final_verdict({"verdict": "REFUTED"}, {"verdict": "REFUTED"})
        == "REFUTED"
    )


def test_two_cheap_reviewers_disagreeing_on_a_finding_send_the_verifier_up(
    tmp_path: Path,
) -> None:
    evidence = tmp_path / "evidence"
    write_outputs(
        evidence, [("haiku", [issue("a"), issue("b")]), ("sonnet", [issue("a")])]
    )
    assert decide(tmp_path) == {"dispatch": "opus", "fired": ["disagreement"]}


def test_disagreement_one_tier_above_the_higher_reviewer(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence"
    write_outputs(evidence, [("haiku", [issue("a")]), ("haiku", [])])
    assert decide(tmp_path, model="haiku") == {
        "dispatch": "sonnet",
        "fired": ["disagreement"],
    }


def test_severity_split_on_one_signature_is_a_disagreement(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence"
    write_outputs(
        evidence,
        [("sonnet", [issue("a", "error")]), ("sonnet", [issue("a", "warning")])],
    )
    assert decide(tmp_path)["fired"] == ["disagreement"]


def test_an_opus_reviewer_caps_the_verifier_at_opus(tmp_path: Path) -> None:
    write_outputs(tmp_path / "evidence", [("sonnet", [issue("a")]), ("opus", [])])
    assert decide(tmp_path)["dispatch"] == "opus"


def test_matching_outputs_in_a_different_order_do_not_fire(tmp_path: Path) -> None:
    write_outputs(
        tmp_path / "evidence",
        [("sonnet", [issue("a"), issue("b")]), ("sonnet", [issue("b"), issue("a")])],
    )
    assert decide(tmp_path) == {"dispatch": "sonnet", "fired": []}


def test_a_single_reviewer_output_does_not_fire(tmp_path: Path) -> None:
    write_outputs(tmp_path / "evidence", [("sonnet", [issue("a")])])
    assert decide(tmp_path)["fired"] == []
