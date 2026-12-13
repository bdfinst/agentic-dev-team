"""Tier-escalation on/off comparison in the /code-review benchmark harness.

Covers the runner side (arm env, arm stamp on records, per-arm resume,
escalations captured from the review JSON) and the report side (per-signal
fire rates, off-arm baseline, on/off deltas, and a nonzero exit when an arm
is missing).
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

import pytest

_HARNESS_DIR = Path(__file__).resolve().parents[2] / "evals" / "code-review-benchmark"
if str(_HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(_HARNESS_DIR))

import cli
import report
import runner
from _code_review_benchmark_test_helpers import (
    CASE,
    REVIEW_JSON,
    RetryFakeIsolatedDispatch,
    dispatch_result,
    patch_run_dependencies,
    seed_checkout,
)
from _code_review_benchmark_test_helpers import (
    write_jsonl as _write_jsonl,
)

# The shared case plus the new-side line range the fixed-revision review needs.
_CASE: dict[str, Any] = {
    **CASE,
    "ground_truth_hunks": [
        {
            **CASE["ground_truth_hunks"][0],
            "new_start": 10,
            "new_end": 13,
            "new_count": 4,
        }
    ],
}

_ESCALATION = {
    "agentName": "correctness-review",
    "signals": ["large-change", "change-risk"],
    "startTier": "sonnet",
    "dispatchTier": "opus",
}
# What the fixed-revision dispatch reports: not the buggy dispatch's escalation.
_FIXED_ESCALATION = {
    "agentName": "correctness-review",
    "signals": ["stall"],
    "startTier": "sonnet",
    "dispatchTier": "opus",
}


def _review_json(escalations: list[dict[str, Any]] | None) -> dict[str, Any]:
    payload = copy.deepcopy(REVIEW_JSON)
    if escalations is not None:
        payload["escalations"] = escalations
    return payload


def _seed_checkout(workdir: str) -> bool:
    seed_checkout(workdir, ["src/Foo.java"])
    return True


class _StaleEscalationEnvDispatch(RetryFakeIsolatedDispatch):
    """An isolated-dispatch fake whose base env already carries a stale
    `DEV_TEAM_TIER_ESCALATION=on` an operator exported."""

    @staticmethod
    def build_env(home: Path) -> dict[str, str]:
        return {"PATH": "/usr/bin", runner.ESCALATION_ENV_VAR: "on"}


def _dispatch_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, escalation: str | None
) -> dict[str, str]:
    """The env the real dispatch closure hands to the `claude` subprocess."""
    seen: list[dict[str, str]] = []
    monkeypatch.setattr(
        runner, "_load_isolated_dispatch", lambda: _StaleEscalationEnvDispatch
    )

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        seen.append(kwargs["env"])
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=json.dumps({"result": "{}"})
        )

    monkeypatch.setattr(
        runner,
        "subprocess",
        types.SimpleNamespace(run=fake_run, TimeoutExpired=subprocess.TimeoutExpired),
    )
    dispatch = runner.make_isolated_dispatch_fn(
        escalation=escalation, retry_on_unparseable=False
    )
    dispatch("/code-review --json", str(tmp_path))
    return seen[0]


def test_on_arm_dispatch_exports_the_escalation_flag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env = _dispatch_env(monkeypatch, tmp_path, "on")
    assert env["DEV_TEAM_TIER_ESCALATION"] == "on"


def test_off_arm_dispatch_removes_a_leaked_escalation_flag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env = _dispatch_env(monkeypatch, tmp_path, "off")
    assert "DEV_TEAM_TIER_ESCALATION" not in env


def test_dispatch_without_an_arm_leaves_the_env_as_built(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env = _dispatch_env(monkeypatch, tmp_path, None)
    assert env == {"PATH": "/usr/bin", "DEV_TEAM_TIER_ESCALATION": "on"}


def test_append_result_stamps_the_arm_on_results_and_skips(tmp_path: Path) -> None:
    runner.append_result({**_CASE, "skipped": False, "hit": True}, tmp_path, "on")
    runner.append_result({**_CASE, "skipped": True, "reason": "x"}, tmp_path, "on")

    results = json.loads((tmp_path / "results.jsonl").read_text())
    skipped = json.loads((tmp_path / "skipped.jsonl").read_text())
    assert (results["escalation_arm"], skipped["escalation_arm"]) == ("on", "on")


def test_append_result_without_an_arm_adds_no_arm_field(tmp_path: Path) -> None:
    runner.append_result({**_CASE, "skipped": False, "hit": True}, tmp_path)

    results = json.loads((tmp_path / "results.jsonl").read_text())
    assert "escalation_arm" not in results


def test_resume_counts_only_the_requested_arms_records(tmp_path: Path) -> None:
    other = {**_CASE, "bug_id": "2"}
    runner.append_result({**_CASE, "skipped": False}, tmp_path, "off")
    runner.append_result({**other, "skipped": False}, tmp_path, "on")

    assert runner.already_processed(tmp_path, "on") == {"defects4j:Lang:2"}
    assert runner.already_processed(tmp_path, "off") == {"defects4j:Lang:1"}
    assert runner.already_processed(tmp_path) == {
        "defects4j:Lang:1",
        "defects4j:Lang:2",
    }


def test_run_case_keeps_the_review_escalations_on_buggy_and_fixed_sides(
    tmp_path: Path,
) -> None:
    replies = iter(
        [
            dispatch_result(_review_json([_ESCALATION])),
            dispatch_result(_review_json([_FIXED_ESCALATION])),
        ]
    )
    record = runner.run_case(
        _CASE,
        checkout_fn=_seed_checkout,
        fixed_checkout_fn=_seed_checkout,
        dispatch_fn=lambda prompt, cwd: next(replies),
        results_dir=tmp_path,
    )
    assert record["escalations"] == [_ESCALATION]
    assert record["fixed_review"]["escalations"] == [_FIXED_ESCALATION]


def test_run_case_omits_escalations_when_the_review_has_none_field(
    tmp_path: Path,
) -> None:
    record = runner.run_case(
        _CASE,
        checkout_fn=_seed_checkout,
        dispatch_fn=lambda prompt, cwd: dispatch_result(_review_json(None)),
        results_dir=tmp_path,
    )
    assert "escalations" not in record


# --- report: recorded two-arm and one-arm fixtures ---------------------------


def _record(
    bug_id: str,
    arm: str,
    *,
    hit: bool,
    cost: float,
    false_positive: bool,
    escalations: list[list[str]] | None = None,
    fixed_escalations: list[list[str]] | None = None,
) -> dict[str, Any]:
    """One results.jsonl record. `escalations` is a list of signal-id lists,
    one per escalation entry, for the buggy review and the fixed review."""

    def entries(groups: list[list[str]] | None) -> list[dict[str, Any]]:
        return [
            {
                "agentName": "correctness-review",
                "signals": group,
                "startTier": "sonnet",
                "dispatchTier": "opus",
            }
            for group in groups or []
        ]

    return {
        "dataset": "defects4j",
        "project": "Lang",
        "bug_id": bug_id,
        "skipped": False,
        "hit": hit,
        "escalation_arm": arm,
        "findings": [],
        "unmatched_findings": [],
        "cost_usd": cost,
        "escalations": entries(escalations),
        "fixed_review": {
            "findings": [],
            "false_positive": false_positive,
            "cost_usd": 0.0,
            "escalations": entries(fixed_escalations),
        },
    }


def _skip(bug_id: str, arm: str, cost: float) -> dict[str, Any]:
    return {
        "dataset": "defects4j",
        "project": "Lang",
        "bug_id": bug_id,
        "skipped": True,
        "reason": "unparseable --json output",
        "escalation_arm": arm,
        "cost_usd": cost,
    }


def _without_fixed_review(record: dict[str, Any]) -> dict[str, Any]:
    del record["fixed_review"]
    return record


# Off arm: 1 of 4 cases hit; 3 fixed reviews completed (case 4 has none), 1 of
# them flagged; cost 4 x 2.00 + 1.00. Its 7 scored reviews are 4 buggy + 3 fixed.
_OFF_RESULTS = [
    _record("1", "off", hit=True, cost=2.0, false_positive=True),
    _record("2", "off", hit=False, cost=2.0, false_positive=False),
    _record("3", "off", hit=False, cost=2.0, false_positive=False),
    _without_fixed_review(
        _record("4", "off", hit=False, cost=2.0, false_positive=False)
    ),
]
# On arm: 3 of 4 hit, 2 of 4 fixed reviews flagged, cost 4 x 2.50 + 1.50. Of
# its 8 scored reviews (4 buggy + 4 fixed): large-change fires in 4 (case 2
# lists it on two entries but counts once), change-risk in 2, and
# gate-failed-twice in 2.
_ON_RESULTS = [
    _record(
        "1",
        "on",
        hit=True,
        cost=2.5,
        false_positive=True,
        escalations=[["large-change", "change-risk"]],
        fixed_escalations=[["large-change", "change-risk"]],
    ),
    _record(
        "2",
        "on",
        hit=True,
        cost=2.5,
        false_positive=True,
        escalations=[["large-change"], ["large-change"]],
    ),
    _record(
        "3",
        "on",
        hit=True,
        cost=2.5,
        false_positive=False,
        escalations=[["large-change"]],
    ),
    _record(
        "4",
        "on",
        hit=False,
        cost=2.5,
        false_positive=False,
        escalations=[["gate-failed-twice"]],
        fixed_escalations=[["gate-failed-twice"]],
    ),
]


def _two_arm_dir(tmp_path: Path) -> Path:
    _write_jsonl(tmp_path / "results.jsonl", _OFF_RESULTS + _ON_RESULTS)
    _write_jsonl(
        tmp_path / "skipped.jsonl", [_skip("5", "off", 1.0), _skip("5", "on", 1.5)]
    )
    return tmp_path


def _escalation_section(text: str) -> list[str]:
    lines = text.splitlines()
    start = lines.index(report.ESCALATION_HEADING)
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
        len(lines),
    )
    return lines[start + 1 : end]


def _figures(section: list[str], label: str) -> dict[str, str]:
    """`catch rate`, `false-positive rate` and `cost` after a line label."""
    (line,) = [x for x in section if x.startswith(label)]
    parts = [p.strip() for p in line[len(label) :].split(";")]
    return {
        "catch": parts[0].removeprefix("catch rate "),
        "fp": parts[1].removeprefix("fixed-revision false-positive rate "),
        "cost": parts[2].removeprefix("cost "),
    }


def _fire_rates(section: list[str]) -> dict[str, tuple[str, str]]:
    rows = [
        [c.strip() for c in line.strip("|").split("|")]
        for line in section
        if line.startswith("| ") and not line.startswith(("| Signal", "| ---"))
    ]
    return {signal: (off, on) for signal, off, on in rows}


def test_two_arm_report_prints_the_off_arm_baseline_and_on_arm_figures(
    tmp_path: Path,
) -> None:
    section = _escalation_section(report.build_report(_two_arm_dir(tmp_path)))

    assert _figures(section, "Off-arm baseline: ") == {
        "catch": "25%",
        "fp": "33%",
        "cost": "$9.00",
    }
    assert _figures(section, "On arm: ") == {
        "catch": "75%",
        "fp": "50%",
        "cost": "$11.50",
    }


def test_two_arm_report_gives_the_on_minus_off_delta(tmp_path: Path) -> None:
    section = _escalation_section(report.build_report(_two_arm_dir(tmp_path)))

    assert _figures(section, "Delta (on - off): ") == {
        "catch": "+50.0 pp",
        "fp": "+16.7 pp",
        "cost": "+$2.50",
    }


def test_two_arm_report_gives_each_signals_fire_rate_per_arm(tmp_path: Path) -> None:
    section = _escalation_section(report.build_report(_two_arm_dir(tmp_path)))

    assert _fire_rates(section) == {
        "change-risk": ("0/7 (0%)", "2/8 (25%)"),
        "gate-failed-twice": ("0/7 (0%)", "2/8 (25%)"),
        "large-change": ("0/7 (0%)", "4/8 (50%)"),
    }


def test_delta_is_negative_and_cost_signed_when_the_on_arm_is_cheaper(
    tmp_path: Path,
) -> None:
    on_arm = [
        _record("1", "on", hit=False, cost=1.0, false_positive=False),
    ]
    off_arm = [
        _record("1", "off", hit=True, cost=3.0, false_positive=True),
    ]
    _write_jsonl(tmp_path / "results.jsonl", off_arm + on_arm)

    section = _escalation_section(report.build_report(tmp_path))

    assert _figures(section, "Delta (on - off): ") == {
        "catch": "-100.0 pp",
        "fp": "-100.0 pp",
        "cost": "-$2.00",
    }


def test_malformed_escalations_from_model_output_are_skipped(tmp_path: Path) -> None:
    good = {"agentName": "a", "signals": ["change-risk"]}
    on = _record("1", "on", hit=True, cost=1.0, false_positive=False)
    on["escalations"] = [
        "not-a-dict",
        7,
        {"signals": "large-change"},
        {"signals": [["unhashable"], {"k": "v"}, 7, None]},
        {"agentName": "no-signals"},
        good,
    ]
    on["fixed_review"]["escalations"] = {"signals": ["large-change"]}
    off = _record("1", "off", hit=True, cost=1.0, false_positive=False)
    off["escalations"] = "garbage"
    _write_jsonl(tmp_path / "results.jsonl", [off, on])

    section = _escalation_section(report.build_report(tmp_path))

    assert _fire_rates(section) == {"change-risk": ("0/2 (0%)", "1/2 (50%)")}


def test_arm_with_no_completed_fixed_review_has_an_n_a_false_positive_delta(
    tmp_path: Path,
) -> None:
    on = _record("1", "on", hit=True, cost=1.0, false_positive=False)
    del on["fixed_review"]
    _write_jsonl(
        tmp_path / "results.jsonl",
        [_record("1", "off", hit=True, cost=1.0, false_positive=False), on],
    )

    section = _escalation_section(report.build_report(tmp_path))

    assert _figures(section, "Delta (on - off): ")["fp"] == "n/a"


def test_report_without_arm_info_has_no_escalation_section(tmp_path: Path) -> None:
    plain = _record("1", "off", hit=True, cost=1.0, false_positive=False)
    del plain["escalation_arm"]
    _write_jsonl(tmp_path / "results.jsonl", [plain])

    text = report.build_report(tmp_path)

    assert report.ESCALATION_HEADING not in text.splitlines()
    assert "Off-arm baseline" not in text
    assert report.missing_escalation_arms(tmp_path) == []


def _run_report_cli(results_dir: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(_HARNESS_DIR / "report.py"), str(results_dir)],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("present", "missing"), [("on", "off"), ("off", "on")], ids=["only-on", "only-off"]
)
def test_one_arm_report_exits_nonzero_and_names_the_missing_arm(
    tmp_path: Path, present: str, missing: str
) -> None:
    _write_jsonl(
        tmp_path / "results.jsonl",
        [_record("1", present, hit=True, cost=1.0, false_positive=False)],
    )

    proc = _run_report_cli(tmp_path)

    (stderr_line,) = [x for x in proc.stderr.splitlines() if "missing arm(s)" in x]
    assert (proc.returncode, stderr_line.split("missing arm(s): ")[1]) == (1, missing)


def test_one_arm_report_says_in_the_report_which_arm_is_missing(
    tmp_path: Path,
) -> None:
    _write_jsonl(
        tmp_path / "results.jsonl",
        [_record("1", "on", hit=True, cost=1.0, false_positive=False)],
    )

    proc = _run_report_cli(tmp_path)

    section = _escalation_section((tmp_path / "report.md").read_text())
    assert [x for x in section if x] == ["Comparison unavailable: missing arm(s): off."]
    assert proc.returncode == 1


def test_two_arm_report_exits_zero(tmp_path: Path) -> None:
    proc = _run_report_cli(_two_arm_dir(tmp_path))

    assert (proc.returncode, proc.stderr) == (0, "")


# --- cli wiring ---------------------------------------------------------------


def _run_cli(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, extra: list[str]
) -> dict[str, Any]:
    """Drive `cli.main` with the dataset and dispatch loop faked; return what the
    cli handed to `make_isolated_dispatch_fn` and `run_pending`."""
    seen: dict[str, Any] = {}
    patch_run_dependencies(monkeypatch)

    def fake_make_dispatch(**kwargs: Any):
        seen["dispatch"] = kwargs
        return lambda prompt, cwd: {}

    def fake_run_pending(pending: list[Any], **kwargs: Any) -> float:
        seen["run_pending"] = kwargs
        return 0.0

    monkeypatch.setattr(cli.runner, "make_isolated_dispatch_fn", fake_make_dispatch)
    monkeypatch.setattr(cli.scheduler, "run_pending", fake_run_pending)
    argv = ["--dataset", "defects4j", "--results-dir", str(tmp_path), *extra]
    assert cli.main(argv) == 0
    return seen


@pytest.mark.parametrize("arm", ["on", "off"])
def test_cli_arm_reaches_the_dispatch_and_stamps_appended_records(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, arm: str
) -> None:
    seen = _run_cli(monkeypatch, tmp_path, ["--escalation-arm", arm])

    seen["run_pending"]["append_fn"]({**_CASE, "skipped": False}, tmp_path)
    stamped = json.loads((tmp_path / "results.jsonl").read_text())
    assert (seen["dispatch"]["escalation"], stamped["escalation_arm"]) == (arm, arm)


def test_cli_without_an_arm_dispatches_and_appends_as_before(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen = _run_cli(monkeypatch, tmp_path, [])

    assert (seen["dispatch"]["escalation"], seen["run_pending"]["append_fn"]) == (
        None,
        None,
    )


def test_cli_report_only_exits_nonzero_while_an_arm_is_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write_jsonl(
        tmp_path / "results.jsonl",
        [_record("1", "off", hit=True, cost=1.0, false_positive=False)],
    )

    exit_code = cli.main(["--report-only", "--results-dir", str(tmp_path)])

    stderr = capsys.readouterr().err
    assert (exit_code, stderr.split("missing arm(s): ")[1].strip()) == (1, "on")


def test_cli_report_only_exits_zero_with_both_arms(tmp_path: Path) -> None:
    exit_code = cli.main(
        ["--report-only", "--results-dir", str(_two_arm_dir(tmp_path))]
    )

    assert exit_code == 0


def test_cli_rejects_an_arm_for_the_recorded_diff_dataset(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as raised:
        cli.main(
            [
                "--dataset",
                "recorded-diff",
                "--escalation-arm",
                "on",
                "--results-dir",
                str(tmp_path),
            ]
        )
    assert raised.value.code == 2
    # The usage banner also lists the flag, so pin the error line itself.
    assert "error: --escalation-arm" in capsys.readouterr().err
