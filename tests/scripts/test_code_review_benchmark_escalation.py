"""Tier-escalation on/off comparison in the /code-review benchmark harness.

Covers the runner side (arm env, arm stamp on records, per-arm resume,
escalations captured from the review JSON) and the report side (per-signal
fire rates, off-arm baseline, on/off deltas, and a nonzero exit when an arm
is missing).
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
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
    RetryFakeIsolatedDispatch,
    commit_file_at,
    dispatch_result,
    init_git_repo,
    make_case,
    make_review_json,
    patch_run_dependencies,
    seed_checkout,
)
from _code_review_benchmark_test_helpers import (
    write_jsonl as _write_jsonl,
)


def _case() -> dict[str, Any]:
    """The shared case plus the new-side line range the fixed-revision review needs."""
    case = make_case()
    case["ground_truth_hunks"][0].update(new_start=10, new_end=13, new_count=4)
    return case


_ESCALATION = {
    "agentName": "correctness-review",
    "signals": ["large-change", "churn"],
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
    payload = make_review_json()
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
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    escalation: str | None,
    review_dir: Path | None = None,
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
    dispatch("/code-review --json", str(review_dir or tmp_path))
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


def test_the_benchmark_arms_and_env_var_are_the_flag_escalate_tier_reads() -> None:
    lib = (
        Path(__file__).resolve().parents[2] / "plugins" / "dev-team" / "scripts" / "lib"
    )
    sys.path.insert(0, str(lib))
    from tier_log import TIER_LOG_RELPATH
    from tier_signals import contract

    assert runner.TIER_LOG_RELPATH == TIER_LOG_RELPATH
    assert runner.ESCALATION_ENV_VAR == contract.ESCALATION_ENV_VAR
    assert runner.CLOCK_ENV_VAR == contract.CLOCK_ENV_VAR
    assert (report.ARM_ON, report.ARM_OFF) == (
        contract.MODE_ON,
        contract.MODE_OFF,
    )


def test_append_result_stamps_the_arm_on_results_and_skips(tmp_path: Path) -> None:
    runner.append_result({**_case(), "skipped": False, "hit": True}, tmp_path, "on")
    runner.append_result({**_case(), "skipped": True, "reason": "x"}, tmp_path, "on")

    results = json.loads((tmp_path / "results.jsonl").read_text())
    skipped = json.loads((tmp_path / "skipped.jsonl").read_text())
    assert (results["escalation_arm"], skipped["escalation_arm"]) == ("on", "on")


def test_append_result_without_an_arm_adds_no_arm_field(tmp_path: Path) -> None:
    runner.append_result({**_case(), "skipped": False, "hit": True}, tmp_path)

    results = json.loads((tmp_path / "results.jsonl").read_text())
    assert "escalation_arm" not in results


def test_resume_counts_only_the_requested_arms_records(tmp_path: Path) -> None:
    other = {**_case(), "bug_id": "2"}
    runner.append_result({**_case(), "skipped": False}, tmp_path, "off")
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
        _case(),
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
        _case(),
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
# lists it on two entries but counts once), churn in 2, and
# gate-failed-twice in 2.
_ON_RESULTS = [
    _record(
        "1",
        "on",
        hit=True,
        cost=2.5,
        false_positive=True,
        escalations=[["large-change", "churn"]],
        fixed_escalations=[["large-change", "churn"]],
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
        "churn": ("0/7 (0%)", "2/8 (25%)"),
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


_GOOD_ESCALATION = {"agentName": "a", "signals": ["churn"]}


@pytest.mark.parametrize(
    "malformed_entry",
    [
        "not-a-dict",
        7,
        {"signals": "large-change"},
        {"signals": [["unhashable"], {"k": "v"}, 7, None]},
        {"agentName": "no-signals"},
    ],
    ids=[
        "string-entry",
        "int-entry",
        "signals-not-a-list",
        "signal-ids-not-strings",
        "entry-without-signals",
    ],
)
def test_a_malformed_escalation_entry_is_skipped_and_its_neighbours_count(
    tmp_path: Path, malformed_entry: Any
) -> None:
    on = _record("1", "on", hit=True, cost=1.0, false_positive=False)
    on["escalations"] = [malformed_entry, _GOOD_ESCALATION]
    off = _record("1", "off", hit=True, cost=1.0, false_positive=False)
    _write_jsonl(tmp_path / "results.jsonl", [off, on])

    section = _escalation_section(report.build_report(tmp_path))

    assert _fire_rates(section) == {"churn": ("0/2 (0%)", "1/2 (50%)")}


@pytest.mark.parametrize(
    "not_a_list",
    ["garbage", {"signals": ["large-change"]}, 7, None],
    ids=["string", "object", "int", "null"],
)
def test_escalations_that_are_not_a_list_are_skipped_on_both_review_sides(
    tmp_path: Path, not_a_list: Any
) -> None:
    on = _record("1", "on", hit=True, cost=1.0, false_positive=False)
    on["escalations"] = [_GOOD_ESCALATION]
    on["fixed_review"]["escalations"] = not_a_list
    off = _record("1", "off", hit=True, cost=1.0, false_positive=False)
    off["escalations"] = not_a_list
    _write_jsonl(tmp_path / "results.jsonl", [off, on])

    section = _escalation_section(report.build_report(tmp_path))

    assert _fire_rates(section) == {"churn": ("0/2 (0%)", "1/2 (50%)")}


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


@pytest.mark.parametrize(
    ("arms", "missing"),
    [
        (["on"], ["off"]),
        (["off"], ["on"]),
        (["on", "off"], []),
        ([None], []),
    ],
    ids=["only-on", "only-off", "both", "no-arm-named"],
)
def test_missing_arms_is_decided_from_the_records_it_is_given(
    arms: list[str | None], missing: list[str]
) -> None:
    records = [{"escalation_arm": arm} for arm in arms]

    assert report._missing_arms(records) == missing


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

    seen["run_pending"]["append_fn"]({**_case(), "skipped": False}, tmp_path)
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


def _run_cli_capturing_pending(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, extra: list[str]
) -> list[str]:
    """Drive `cli.main` and return the bug ids it handed to `run_pending`."""
    patch_run_dependencies(monkeypatch)
    monkeypatch.setattr(cli.runner, "make_isolated_dispatch_fn", lambda **_: None)
    pending_ids: list[str] = []

    def fake_run_pending(pending: list[Any], **kwargs: Any) -> float:
        pending_ids.extend(case.bug_id for case, _ in pending)
        return 0.0

    monkeypatch.setattr(cli.scheduler, "run_pending", fake_run_pending)
    argv = [
        "--dataset",
        "defects4j",
        "--bug-ids",
        "1",
        "--results-dir",
        str(tmp_path),
        *extra,
    ]
    assert cli.main(argv) == 0
    return pending_ids


def test_cli_resume_of_the_on_arm_dispatches_a_case_only_the_off_arm_recorded(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _write_jsonl(
        tmp_path / "results.jsonl",
        [_record("1", "off", hit=True, cost=1.0, false_positive=False)],
    )

    pending = _run_cli_capturing_pending(
        monkeypatch, tmp_path, ["--escalation-arm", "on", "--resume"]
    )

    assert pending == ["1"]


def test_cli_resume_of_an_arm_skips_a_case_that_arm_recorded(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _write_jsonl(
        tmp_path / "results.jsonl",
        [_record("1", "on", hit=True, cost=1.0, false_positive=False)],
    )

    pending = _run_cli_capturing_pending(
        monkeypatch, tmp_path, ["--escalation-arm", "on", "--resume"]
    )

    assert pending == []


def test_cli_single_arm_run_exits_zero_and_names_the_missing_arm(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    patch_run_dependencies(monkeypatch)
    monkeypatch.setattr(cli.runner, "make_isolated_dispatch_fn", lambda **_: None)

    def fake_run_pending(pending: list[Any], **kwargs: Any) -> float:
        kwargs["append_fn"]({**_case(), "skipped": False}, tmp_path)
        return 0.0

    monkeypatch.setattr(cli.scheduler, "run_pending", fake_run_pending)

    exit_code = cli.main(
        [
            "--dataset",
            "defects4j",
            "--escalation-arm",
            "off",
            "--results-dir",
            str(tmp_path),
        ]
    )

    assert exit_code == 0
    assert capsys.readouterr().err.splitlines()[-1].endswith("missing arm(s): on")


COMMIT_TIME = 1500000000


@pytest.fixture
def private_tmp(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Point `tempfile` at a directory the test owns, so the scoped review dirs
    the runner creates are visible to assertions and removed with `tmp_path`."""
    sandbox = tmp_path / "tmp"
    sandbox.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(sandbox))
    return sandbox


def _checkout_with_dated_commit(tmp_path: Path) -> Path:
    checkout = tmp_path / "checkout"
    init_git_repo(checkout)
    commit_file_at(checkout, "keep.js", "a\n", COMMIT_TIME)
    commit_file_at(checkout, "other.js", "b\n", COMMIT_TIME)
    return checkout


def test_scoped_review_dir_of_a_git_checkout_keeps_the_history(
    tmp_path: Path, private_tmp: Path
) -> None:
    checkout = _checkout_with_dated_commit(tmp_path)
    scoped = runner._scoped_review_dir("fix-only", str(checkout), ["keep.js"])
    assert scoped is not None
    assert runner.git_stdout(scoped, "log", "-1", "--format=%ct") == str(COMMIT_TIME)


def test_scoped_review_dir_of_a_git_checkout_holds_only_the_fix_files(
    tmp_path: Path, private_tmp: Path
) -> None:
    checkout = _checkout_with_dated_commit(tmp_path)
    scoped = runner._scoped_review_dir("fix-only", str(checkout), ["keep.js"])
    assert scoped is not None
    assert sorted(p.name for p in Path(scoped).iterdir() if p.name != ".git") == [
        "keep.js"
    ]


def test_scoped_review_dir_does_not_check_out_a_same_named_file_deeper_in_the_tree(
    tmp_path: Path, private_tmp: Path
) -> None:
    checkout = tmp_path / "checkout"
    init_git_repo(checkout)
    commit_file_at(checkout, "index.js", "root\n", COMMIT_TIME)
    commit_file_at(checkout, "lib/router/index.js", "deep\n", COMMIT_TIME)
    scoped = runner._scoped_review_dir("fix-only", str(checkout), ["index.js"])
    assert scoped is not None
    assert not (Path(scoped) / "lib").exists()


def test_scoped_review_dir_falls_back_to_a_plain_copy_when_git_is_unusable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, private_tmp: Path
) -> None:
    checkout = _checkout_with_dated_commit(tmp_path)

    def failing_git(*args: Any, **kwargs: Any) -> None:
        raise subprocess.CalledProcessError(128, "git")

    # double-waiver: B1 — _run_process wraps the git subprocess
    monkeypatch.setattr(runner, "_run_process", failing_git)
    scoped = runner._scoped_review_dir("fix-only", str(checkout), ["keep.js"])
    assert scoped is not None
    assert (Path(scoped) / "keep.js").is_file()
    assert not (Path(scoped) / ".git").exists()


def test_scoped_review_dir_checks_out_a_file_named_with_pattern_characters(
    tmp_path: Path, private_tmp: Path
) -> None:
    checkout = tmp_path / "checkout"
    init_git_repo(checkout)
    commit_file_at(checkout, "pages/[id].js", "named\n", COMMIT_TIME)
    commit_file_at(checkout, "pages/i.js", "decoy\n", COMMIT_TIME)
    scoped = runner._scoped_review_dir("fix-only", str(checkout), ["pages/[id].js"])
    assert scoped is not None
    assert sorted(p.name for p in (Path(scoped) / "pages").iterdir()) == ["[id].js"]


def test_the_scoped_review_repo_carries_no_tags(
    tmp_path: Path, private_tmp: Path
) -> None:
    checkout = _checkout_with_dated_commit(tmp_path)
    runner.git_stdout(str(checkout), "-c", "tag.gpgsign=false", "tag", "Bug-1")
    scoped = runner._scoped_review_dir("fix-only", str(checkout), ["keep.js"])
    assert scoped is not None
    assert runner.git_stdout(scoped, "tag") == ""


def test_a_failed_clone_leaves_no_scoped_dir_behind(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, private_tmp: Path
) -> None:
    checkout = _checkout_with_dated_commit(tmp_path)
    real_run = subprocess.run
    calls: list[str] = []

    def fail_on_clone(cmd: list[str], **kwargs: Any) -> Any:
        calls.append(cmd[1])
        if cmd[1] == "clone":
            raise subprocess.CalledProcessError(128, cmd)
        return real_run(cmd, **kwargs)

    # double-waiver: B1 — _run_process wraps the git subprocess
    monkeypatch.setattr(runner, "_run_process", fail_on_clone)
    with pytest.raises(subprocess.CalledProcessError):
        runner._build_scoped_repo(str(checkout), ["keep.js"])
    assert "clone" in calls
    assert list(private_tmp.iterdir()) == []


@pytest.mark.parametrize("arm", ["on", "off"])
def test_an_escalation_arm_dispatch_pins_the_clock_to_the_review_dirs_head_commit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, arm: str
) -> None:
    checkout = _checkout_with_dated_commit(tmp_path)
    env = _dispatch_env(monkeypatch, tmp_path, arm, review_dir=checkout)
    assert env[runner.CLOCK_ENV_VAR] == str(COMMIT_TIME)


def test_a_dispatch_without_an_arm_leaves_the_clock_unset(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    checkout = _checkout_with_dated_commit(tmp_path)
    env = _dispatch_env(monkeypatch, tmp_path, None, review_dir=checkout)
    assert runner.CLOCK_ENV_VAR not in env


def test_review_clock_is_the_review_dirs_head_commit_date(tmp_path: Path) -> None:
    checkout = _checkout_with_dated_commit(tmp_path)
    env: dict[str, str] = {}
    runner._apply_review_clock(env, str(checkout))
    assert env == {runner.CLOCK_ENV_VAR: str(COMMIT_TIME)}


def test_review_clock_is_left_unset_outside_a_git_repository(tmp_path: Path) -> None:
    env = {runner.CLOCK_ENV_VAR: "stale"}
    runner._apply_review_clock(env, str(tmp_path))
    assert runner.CLOCK_ENV_VAR not in env


def _review_dir_with_tier_log(root: Path, *rows: str) -> Path:
    review_dir = root / "review"
    log = review_dir / ".claude" / "metrics" / "model-tiers.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return review_dir


def _save_rows(tmp_path: Path, review_dir: Path, name: str) -> list[dict[str, Any]]:
    raw_dir = tmp_path / "results" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    runner._save_tier_rows(str(review_dir), raw_dir / f"{name}.txt")
    saved = (tmp_path / "results" / "model-tiers.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in saved.splitlines()]


def test_review_saves_the_dispatchs_tier_rows_tagged_with_the_case(
    tmp_path: Path,
) -> None:
    review_dir = _review_dir_with_tier_log(
        tmp_path, json.dumps({"agent": "doc-review", "mode": "on"}), "not json"
    )
    assert _save_rows(tmp_path, review_dir, "bugsjs-Express-1-fixed") == [
        {
            "agent": "doc-review",
            "mode": "on",
            "case": "bugsjs-Express-1-fixed",
            "arm": "on",
        }
    ]


def test_a_case_run_again_replaces_its_saved_tier_rows(tmp_path: Path) -> None:
    review_dir = _review_dir_with_tier_log(tmp_path, json.dumps({"agent": "a"}))
    other = _review_dir_with_tier_log(tmp_path / "other", json.dumps({"agent": "b"}))
    _save_rows(tmp_path, review_dir, "bugsjs-Express-1")
    _save_rows(tmp_path, other, "bugsjs-Express-1-fixed")
    rows = _save_rows(tmp_path, review_dir, "bugsjs-Express-1")
    assert sorted((r["case"], r["agent"]) for r in rows) == [
        ("bugsjs-Express-1", "a"),
        ("bugsjs-Express-1-fixed", "b"),
    ]


def test_the_second_arm_keeps_the_first_arms_rows_for_the_same_case(
    tmp_path: Path,
) -> None:
    off = _review_dir_with_tier_log(tmp_path / "off", json.dumps({"mode": "off"}))
    on = _review_dir_with_tier_log(tmp_path / "on", json.dumps({"mode": "on"}))
    _save_rows(tmp_path, off, "bugsjs-Express-1")
    rows = _save_rows(tmp_path, on, "bugsjs-Express-1")
    assert sorted(r["arm"] for r in rows) == ["off", "on"]


def test_the_scoped_review_repo_has_no_branch_or_remote_ref(
    tmp_path: Path, private_tmp: Path
) -> None:
    checkout = _checkout_with_dated_commit(tmp_path)
    scoped = runner._scoped_review_dir("fix-only", str(checkout), ["keep.js"])
    assert scoped is not None
    assert runner.git_stdout(scoped, "for-each-ref") == ""


def test_a_failing_git_log_leaves_an_inherited_clock_unset(tmp_path: Path) -> None:
    init_git_repo(tmp_path)  # a repository with no commit, so `git log` fails
    env = {runner.CLOCK_ENV_VAR: "stale"}
    runner._apply_review_clock(env, str(tmp_path))
    assert runner.CLOCK_ENV_VAR not in env


def test_a_review_revision_saves_the_dispatchs_tier_rows(tmp_path: Path) -> None:
    review_dir = tmp_path / "review"
    raw_dir = tmp_path / "results" / "raw"
    raw_dir.mkdir(parents=True)

    def dispatch(prompt: str, cwd: str) -> dict[str, Any]:
        log = Path(cwd) / runner.TIER_LOG_RELPATH
        log.parent.mkdir(parents=True)
        log.write_text(json.dumps({"agent": "doc-review"}) + "\n", encoding="utf-8")
        return {"raw_stdout": "", "result_text": None}

    review_dir.mkdir()
    runner._review_revision(dispatch, str(review_dir), raw_dir / "bugsjs-Express-1.txt")
    saved = (tmp_path / "results" / "model-tiers.jsonl").read_text(encoding="utf-8")
    assert json.loads(saved) == {
        "agent": "doc-review",
        "case": "bugsjs-Express-1",
        "arm": None,
    }


def test_review_without_a_tier_log_saves_nothing(tmp_path: Path) -> None:
    raw_dir = tmp_path / "results" / "raw"
    raw_dir.mkdir(parents=True)
    runner._save_tier_rows(str(tmp_path), raw_dir / "bugsjs-Express-1.txt")
    assert not (tmp_path / "results" / "model-tiers.jsonl").exists()
