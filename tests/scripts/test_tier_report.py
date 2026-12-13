"""tests/scripts/test_tier_report.py — build-side escalation report over recorded logs."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

SCRIPTS = REPO_ROOT / "plugins" / "dev-team" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import tier_report

AGENT = "software-engineer"
TASK = f"{AGENT}:build"

# $/1M tokens: sonnet 3 in / 15 out, opus 5 in / 25 out; reached through aliases.
PRICING = {
    "models": {
        "m-sonnet": {"input": 3.0, "output": 15.0},
        "m-opus": {"input": 5.0, "output": 25.0},
    },
    "aliases": {"sonnet": "m-sonnet", "opus": "m-opus"},
}

# Mean usage over 4 decide rows below: 0.5M in, 0.25M out per dispatch.
# sonnet 0.5*3 + 0.25*15 = 5.25; opus 0.5*5 + 0.25*25 = 8.75; added 3.50.
ADDED_PER_RAISED_DISPATCH = 3.5
COST_ROWS = [
    {
        "transcript": "t1.jsonl",
        "by_agent_type": {
            f"dev-team:{AGENT}": {
                "input_tokens": 2_000_000,
                "output_tokens": 1_000_000,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 0,
            },
            "dev-team:test-review": {"input_tokens": 9_000_000, "output_tokens": 0},
        },
    }
]


def decision(
    run_id: str,
    signals: list[str],
    *,
    start_tier: str = "sonnet",
    dispatch_tier: str = "opus",
    mode: str = "on",
    agent: str = AGENT,
    task_type: str = TASK,
    ignored: bool = False,
) -> dict:
    return {
        "ts": 1.0,
        "run_id": run_id,
        "task_type": task_type,
        "dispatch_key": f"{run_id}:{agent}:1",
        "agent": agent,
        "start_tier": start_tier,
        "dispatch_tier": dispatch_tier,
        "failed_attempt_tier": None,
        "escalatable": not ignored,
        "mode": mode,
        "verdict": "ok",
        "signals": [
            {
                "id": s,
                "kind": "step",
                "evidence": "",
                "shadow": mode != "on",
                "ignored": ignored,
            }
            for s in signals
        ],
        "signal_errors": [],
    }


def outcome(run_id: str, result: str, *, task_type: str = TASK) -> dict:
    return {
        "ts": 2.0,
        "run_id": run_id,
        "task_type": task_type,
        "tier": "opus",
        "result": result,
    }


def recorder(key: str) -> dict:
    return {
        "dispatch_key": key,
        "failed_calls": 0,
        "edits_by_file": {},
        "no_change_turns": 0,
    }


def signal(report: dict, signal_id: str) -> dict:
    (found,) = [s for s in report["signals"] if s["signal"] == signal_id]
    return found


def report_of(
    rows: list[dict],
    cost_rows: list[dict] | None = None,
    *,
    cost_rows_skipped: int = 0,
    log_line_count: int | None = None,
) -> dict:
    return tier_report.build_report(
        rows,
        COST_ROWS if cost_rows is None else cost_rows,
        PRICING,
        cost_rows_skipped=cost_rows_skipped,
        log_line_count=len(rows) if log_line_count is None else log_line_count,
    )


def write_log(root: Path, lines: list[str], name: str = "model-tiers.jsonl") -> Path:
    log = root / ".claude" / "metrics" / name
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    return log


def run_cli(root: Path, *flags: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "tier_report.py"),
            "--root",
            str(root),
            "--pricing",
            str(root / "pricing.json"),
            *flags,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def build_log() -> list[dict]:
    """Four decide rows, hand-computed below: three live, one shadow."""
    return [
        decision("r1", ["large-change"]),
        outcome("r1", "pass"),
        decision("r2", ["large-change", "prior-failure"]),
        outcome("r2", "fail"),
        decision("r3", [], dispatch_tier="sonnet"),
        outcome("r3", "pass"),
        decision("r4", ["large-change"], dispatch_tier="sonnet", mode="off"),
        recorder("r1:software-engineer:1"),
    ]


def test_census_counts_each_kind_of_row(build_log) -> None:
    assert report_of(build_log)["census"] == {
        "decisions": 4,
        "live": 3,
        "shadow": 1,
        "outcomes": 3,
        "recorders": 1,
        "other_skill": 0,
        "cost_rows_skipped": 0,
        "skipped": 0,
    }


def test_census_skipped_is_the_log_lines_no_row_accounts_for(build_log) -> None:
    census = report_of(build_log, log_line_count=len(build_log) + 2)["census"]

    assert census["skipped"] == 2


def test_census_reports_the_cost_lines_the_reader_skipped(build_log) -> None:
    census = report_of(build_log, cost_rows_skipped=3)["census"]

    assert census["cost_rows_skipped"] == 3


def test_fire_rate_is_the_live_rows_where_the_signal_fired(build_log) -> None:
    report = report_of(build_log)

    large = signal(report, "large-change")
    assert (large["fired"], large["fire_rate"]) == (2, pytest.approx(2 / 3))
    prior = signal(report, "prior-failure")
    assert (prior["fired"], prior["fire_rate"]) == (1, pytest.approx(1 / 3))


def test_pass_rate_is_the_share_of_raised_dispatches_whose_next_attempt_passed(
    build_log,
) -> None:
    report = report_of(build_log)

    large = signal(report, "large-change")
    assert (large["attempts"], large["passes"], large["pass_rate"]) == (2, 1, 0.5)
    prior = signal(report, "prior-failure")
    assert (prior["attempts"], prior["passes"], prior["pass_rate"]) == (1, 0, 0.0)


def test_added_cost_sums_the_price_gap_of_each_raised_dispatch(build_log) -> None:
    report = report_of(build_log)

    large = signal(report, "large-change")
    assert large["added_cost_usd"] == pytest.approx(2 * ADDED_PER_RAISED_DISPATCH)
    prior = signal(report, "prior-failure")
    assert prior["added_cost_usd"] == pytest.approx(ADDED_PER_RAISED_DISPATCH)


def test_shadow_rows_are_reported_apart_from_live_rows(build_log) -> None:
    large = signal(report_of(build_log), "large-change")

    assert (large["shadow_fired"], large["shadow_fire_rate"]) == (1, 1.0)
    assert large["fired"] == 2  # the shadow row is not in the live count


def test_rows_of_other_skills_are_excluded_and_counted_apart() -> None:
    review = "correctness-review:code-review"
    rows = [
        decision("r1", ["large-change"]),
        outcome("r1", "pass"),
        decision("r2", ["large-change"], task_type="software-engineer:test-writing"),
        decision("r3", ["change-risk"], agent="correctness-review", task_type=review),
        decision("r3", ["change-risk"], agent="correctness-review", task_type=review),
        outcome("r3", "fail", task_type=review),
    ]

    report = report_of(rows)

    assert [s["signal"] for s in report["signals"]] == ["large-change"]
    assert report["signals"][0]["fired"] == 2
    assert report["census"] == {
        "decisions": 2,
        "live": 2,
        "shadow": 0,
        "outcomes": 1,
        "recorders": 0,
        "other_skill": 3,
        "cost_rows_skipped": 0,
        "skipped": 0,
    }


def test_signal_with_only_shadow_rows_has_no_live_rate() -> None:
    only_shadow = [decision("r1", ["large-change"], dispatch_tier="sonnet", mode="off")]

    large = signal(report_of(only_shadow), "large-change")

    assert (large["fired"], large["fire_rate"]) == (0, None)
    assert (large["shadow_fired"], large["shadow_fire_rate"]) == (1, 1.0)
    assert large["tiers"] == {}


def test_report_lists_the_start_and_dispatch_tier_of_each_decide_row() -> None:
    rows = [
        decision("r1", ["large-change"], start_tier="sonnet", dispatch_tier="opus"),
        recorder("r1:software-engineer:1"),  # unrelated row kinds are present
        outcome("other-run", "pass", task_type="x:y"),
    ]

    large = signal(report_of(rows), "large-change")

    assert large["tiers"] == {"sonnet->opus": 1}


def test_tiers_count_each_start_dispatch_pair() -> None:
    rows = [
        decision("r1", ["large-change"], start_tier="sonnet", dispatch_tier="opus"),
        decision("r2", ["large-change"], start_tier="sonnet", dispatch_tier="opus"),
        decision("r3", ["large-change"], start_tier="haiku", dispatch_tier="sonnet"),
    ]

    assert signal(report_of(rows), "large-change")["tiers"] == {
        "haiku->sonnet": 1,
        "sonnet->opus": 2,
    }


def test_signal_that_fired_with_no_attempt_after_it_has_no_pass_rate() -> None:
    rows = [decision("r1", ["large-change"])]

    large = signal(report_of(rows), "large-change")

    assert (large["attempts"], large["passes"], large["pass_rate"]) == (0, 0, None)
    assert large["escalated"] == 1


def test_a_retry_decision_before_any_outcome_leaves_the_first_without_an_attempt() -> (
    None
):
    rows = [
        decision("r1", ["large-change"]),
        decision("r1", ["large-change"]),
        outcome("r1", "pass"),
    ]

    large = signal(report_of(rows), "large-change")

    assert (large["escalated"], large["attempts"], large["passes"]) == (2, 1, 1)


def test_each_decision_pairs_with_the_next_outcome_of_its_own_run_and_task() -> None:
    rows = [
        decision("r1", ["large-change"]),
        outcome("r1", "fail"),
        decision("r1", ["large-change"]),
        outcome("r1", "pass"),
        decision("r2", ["large-change"]),
        outcome("r2", "pass", task_type="software-engineer:test-writing"),
        outcome("r9", "pass"),
    ]

    large = signal(report_of(rows), "large-change")

    assert (large["escalated"], large["attempts"], large["passes"]) == (3, 2, 1)
    assert large["pass_rate"] == 0.5


def test_only_the_first_outcome_after_a_decision_is_its_attempt() -> None:
    rows = [
        decision("r1", ["large-change"]),
        outcome("r1", "fail"),
        outcome("r1", "pass"),  # no decision before it: not this dispatch
    ]

    large = signal(report_of(rows), "large-change")

    assert (large["attempts"], large["passes"], large["pass_rate"]) == (1, 0, 0.0)


def test_a_signal_that_did_not_raise_the_dispatch_is_not_an_escalated_attempt() -> None:
    rows = [
        decision("r1", ["large-change"], start_tier="opus", dispatch_tier="opus"),
        outcome("r1", "pass"),
    ]

    large = signal(report_of(rows), "large-change")

    assert large["fired"] == 1
    assert (large["escalated"], large["attempts"], large["pass_rate"]) == (0, 0, None)
    assert large["added_cost_usd"] is None


def test_an_ignored_signal_counts_as_fired_but_never_raised_the_dispatch() -> None:
    # A non-escalatable agent: the signal fires, the dispatch stays at start.
    rows = [
        decision("r1", ["large-change"], dispatch_tier="sonnet", ignored=True),
        outcome("r1", "pass"),
    ]

    large = signal(report_of(rows), "large-change")

    assert (large["fired"], large["tiers"]) == (1, {"sonnet->sonnet": 1})
    assert (large["escalated"], large["attempts"], large["added_cost_usd"]) == (
        0,
        0,
        None,
    )


@pytest.mark.parametrize(
    "cost_rows",
    [
        [],
        [{"transcript": "t", "by_agent_type": {"dev-team:test-review": {}}}],
        [{"transcript": "t", "by_agent_type": "not-a-dict"}],
        [{"transcript": "t", "by_agent_type": {AGENT: {}}}],
        [{"transcript": "t", "by_agent_type": {AGENT: {"input_tokens": "many"}}}],
    ],
    ids=[
        "no-cost-log",
        "agent-absent-from-cost-log",
        "malformed-cost-row",
        "agent-bucket-empty",
        "agent-bucket-non-numeric",
    ],
)
def test_added_cost_is_none_when_the_agent_has_no_cost_data(cost_rows) -> None:
    rows = [decision("r1", ["large-change"]), outcome("r1", "pass")]

    large = signal(report_of(rows, cost_rows), "large-change")

    assert large["added_cost_usd"] is None
    assert large["pass_rate"] == 1.0  # the other measures still report


def test_one_raised_dispatch_without_cost_data_makes_the_signal_cost_none() -> None:
    rows = [
        decision("r1", ["large-change"]),
        decision("r2", ["large-change"], agent="test-writer"),  # no usage anywhere
    ]

    assert signal(report_of(rows), "large-change")["added_cost_usd"] is None


def test_added_cost_is_none_when_a_tier_has_no_price() -> None:
    rows = [
        decision("r1", ["large-change"], start_tier="haiku", dispatch_tier="sonnet")
    ]

    assert signal(report_of(rows), "large-change")["added_cost_usd"] is None


def test_agent_usage_comes_from_the_last_row_of_each_transcript() -> None:
    def usage_row(transcript: str, input_tokens: int) -> dict:
        return {
            "transcript": transcript,
            "by_agent_type": {AGENT: {"input_tokens": input_tokens}},
        }

    cost_rows = [
        usage_row("t1", 1_000_000),  # superseded: cumulative rows of one session
        usage_row("t1", 2_000_000),
        usage_row("t2", 2_000_000),
    ]
    rows = [decision("r1", ["large-change"]), decision("r2", ["large-change"])]

    large = signal(report_of(rows, cost_rows), "large-change")

    # 4M input over 2 dispatches = 2M each; opus-minus-sonnet input rate is $2/M.
    assert large["added_cost_usd"] == pytest.approx(2 * 2 * 2.0)


@pytest.mark.parametrize("transcript", [["t1"], {"path": "t1"}], ids=["list", "dict"])
def test_cost_row_with_an_unhashable_transcript_is_skipped_and_counted(
    tmp_path: Path, transcript
) -> None:
    bad = {
        "transcript": transcript,
        "by_agent_type": {AGENT: {"input_tokens": 9_000_000}},
    }
    log = tmp_path / "usage.jsonl"
    log.write_text(
        "".join(json.dumps(r) + "\n" for r in (COST_ROWS[0], bad)), encoding="utf-8"
    )

    assert tier_report.read_cost_rows(log) == ([COST_ROWS[0]], 1)


def test_cost_log_line_with_non_utf8_bytes_is_skipped_not_the_whole_log(
    tmp_path: Path,
) -> None:
    log = tmp_path / "usage.jsonl"
    log.write_bytes(b"\xff\xfe\n" + json.dumps(COST_ROWS[0]).encode() + b"\n")

    assert tier_report.read_cost_rows(log) == ([COST_ROWS[0]], 1)


def test_cost_log_with_non_utf8_bytes_does_not_crash_the_cli(tmp_path: Path) -> None:
    write_log(tmp_path, [json.dumps(decision("r1", ["large-change"]))])
    (tmp_path / "pricing.json").write_text(json.dumps(PRICING), encoding="utf-8")
    cost_log = tmp_path / ".claude" / "metrics" / "cost-metering.jsonl"
    cost_log.write_bytes(b"\xff\xfe not utf-8\n")

    result = run_cli(tmp_path, "--json")

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["census"]["cost_rows_skipped"] == 1
    assert signal(payload, "large-change")["added_cost_usd"] is None


def test_empty_log_reports_a_zero_census_and_no_signals() -> None:
    report = report_of([])

    assert report == {
        "census": {
            "decisions": 0,
            "live": 0,
            "shadow": 0,
            "outcomes": 0,
            "recorders": 0,
            "other_skill": 0,
            "cost_rows_skipped": 0,
            "skipped": 0,
        },
        "signals": [],
    }


def signal_block(stdout: str) -> list[str]:
    """The text report from its first `signal:` line on."""
    lines = stdout.splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith("signal:"))
    return lines[first:]


def test_empty_log_prints_zero_counts_and_no_signal_lines(tmp_path: Path) -> None:
    text = run_cli(tmp_path)
    data = run_cli(tmp_path, "--json")

    assert (text.returncode, data.returncode) == (0, 0)
    assert not [x for x in text.stdout.splitlines() if x.startswith("signal:")]
    payload = json.loads(data.stdout)
    assert payload["signals"] == []
    assert set(payload["census"].values()) == {0}


def test_text_prints_n_a_for_each_measure_with_no_data(tmp_path: Path) -> None:
    write_log(tmp_path, [json.dumps(decision("r1", ["large-change"]))])

    result = run_cli(tmp_path)

    assert result.returncode == 0
    assert signal_block(result.stdout) == [
        "signal: large-change",
        "  fire rate: 100% (1/1 live); shadow n/a (0/0)",
        "  tiers: sonnet->opus x1",
        "  escalated-attempt pass rate: n/a (0/0)",
        "  added cost (est.): n/a",
    ]


def test_text_prints_rates_and_cost_from_the_logs(tmp_path: Path) -> None:
    rows = [decision("r1", ["large-change"]), outcome("r1", "pass")]
    write_log(tmp_path, [json.dumps(r) for r in rows])
    write_log(tmp_path, [json.dumps(r) for r in COST_ROWS], "cost-metering.jsonl")
    (tmp_path / "pricing.json").write_text(json.dumps(PRICING), encoding="utf-8")

    result = run_cli(tmp_path)

    # 1 decide row: usage is 2M in / 1M out; opus 2*5+1*25 less sonnet 2*3+1*15.
    assert signal_block(result.stdout) == [
        "signal: large-change",
        "  fire rate: 100% (1/1 live); shadow n/a (0/0)",
        "  tiers: sonnet->opus x1",
        "  escalated-attempt pass rate: 100% (1/1)",
        "  added cost (est.): $14.0000",
    ]


def test_json_flag_prints_the_report_as_data(tmp_path: Path) -> None:
    write_log(tmp_path, [json.dumps(decision("r1", ["large-change"]))])

    payload = json.loads(run_cli(tmp_path, "--json").stdout)

    assert payload["census"]["decisions"] == 1
    assert signal(payload, "large-change")["tiers"] == {"sonnet->opus": 1}


def test_without_a_root_or_git_the_report_reads_the_current_directory(
    tmp_path: Path,
) -> None:
    write_log(tmp_path, [json.dumps(decision("r1", ["large-change"]))])
    (tmp_path / "pricing.json").write_text(json.dumps(PRICING), encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "tier_report.py"),
            "--pricing",
            str(tmp_path / "pricing.json"),
            "--json",
        ],
        capture_output=True,
        text=True,
        env={**os.environ, "PATH": str(tmp_path / "no-bin")},
        cwd=tmp_path,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["census"]["decisions"] == 1


def test_cost_log_flag_overrides_the_default_location(tmp_path: Path) -> None:
    write_log(tmp_path, [json.dumps(decision("r1", ["large-change"]))])
    elsewhere = tmp_path / "usage.jsonl"
    elsewhere.write_text(json.dumps(COST_ROWS[0]) + "\n", encoding="utf-8")
    (tmp_path / "pricing.json").write_text(json.dumps(PRICING), encoding="utf-8")

    payload = json.loads(
        run_cli(tmp_path, "--json", "--cost-log", str(elsewhere)).stdout
    )

    assert signal(payload, "large-change")["added_cost_usd"] == pytest.approx(14.0)


def test_unrecognised_and_malformed_lines_are_skipped_and_counted(
    tmp_path: Path,
) -> None:
    bad_signals = decision("r2", ["large-change"])
    bad_signals["signals"] = "not-a-list"
    unhashable_run = outcome("r3", "pass")
    unhashable_run["run_id"] = ["r3"]
    write_log(
        tmp_path,
        [
            "not json at all",
            json.dumps({"some": "other row"}),
            json.dumps(bad_signals),
            json.dumps(unhashable_run),
            "",
            json.dumps(decision("r1", ["large-change"])),
        ],
    )

    result = run_cli(tmp_path, "--json")

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["census"]["decisions"] == 1
    assert payload["census"]["skipped"] == 4
    assert signal(payload, "large-change")["fired"] == 1
