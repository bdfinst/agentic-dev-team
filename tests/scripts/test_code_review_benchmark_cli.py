"""Unit tests for the #821 benchmark harness's cli.py argument parsing and
case selection.

#974 investigated a 900s single-case timeout in the harness (see
`runner.make_isolated_dispatch_fn`'s docstring for the full finding); the
fix raised `--timeout`'s default 900 -> 1800 and lowered `--workers`'s
default 4 -> 2. Those tests pin both new defaults and confirm explicit
overrides still take effect, via `cli._build_parser()` — the parser-only
extraction added by that same change so tests don't need to exercise
`cli.run()`'s dataset auto-provisioning/detection just to check argparse
defaults.

#970 covers `_list_cases`' `--bug-ids` filter: deterministic, explicit case
selection for reproducible verification sweeps, as an alternative to
`--sample`'s unseeded `random.sample` (flagged during #970's plan review as
a reproducibility gap — a fresh sweep couldn't be pinned to specific,
previously-problematic bug IDs without it).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

_HARNESS_DIR = Path(__file__).resolve().parents[2] / "evals" / "code-review-benchmark"
if str(_HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(_HARNESS_DIR))

import cli


def test_timeout_default_is_1800() -> None:
    args = cli._build_parser().parse_args(["--dataset", "defects4j"])
    assert args.timeout == 1800


def test_workers_default_is_2() -> None:
    args = cli._build_parser().parse_args(["--dataset", "defects4j"])
    assert args.workers == 2


def test_timeout_override_still_works() -> None:
    args = cli._build_parser().parse_args(
        ["--dataset", "defects4j", "--timeout", "600"]
    )
    assert args.timeout == 600


def test_workers_override_still_works() -> None:
    args = cli._build_parser().parse_args(["--dataset", "defects4j", "--workers", "4"])
    assert args.workers == 4


def test_workers_rejects_zero() -> None:
    """arch-review finding on #1000: --workers must fail loud at the CLI
    boundary, like --max-cost-usd, rather than silently clamping."""
    with pytest.raises(SystemExit):
        cli._build_parser().parse_args(["--dataset", "defects4j", "--workers", "0"])


def test_workers_rejects_negative() -> None:
    with pytest.raises(SystemExit):
        cli._build_parser().parse_args(["--dataset", "defects4j", "--workers", "-1"])


def test_no_json_retry_defaults_off_so_retry_backstop_stays_on() -> None:
    """#999/#1002: the retry-once backstop (`runner.make_isolated_dispatch_fn`'s
    `retry_on_unparseable`) defaults ON — `--no-json-retry` must default to
    `False` so an operator opts OUT, not opts in."""
    args = cli._build_parser().parse_args(["--dataset", "defects4j"])
    assert args.no_json_retry is False


def test_no_json_retry_flag_disables_the_backstop() -> None:
    args = cli._build_parser().parse_args(["--dataset", "defects4j", "--no-json-retry"])
    assert args.no_json_retry is True


def test_json_retry_timeout_defaults_to_none() -> None:
    """`None` lets `runner.make_isolated_dispatch_fn` fall back to its own
    `min(timeout, 300)` default rather than cli.py hard-coding a number."""
    args = cli._build_parser().parse_args(["--dataset", "defects4j"])
    assert args.json_retry_timeout is None


def test_json_retry_timeout_override_still_works() -> None:
    args = cli._build_parser().parse_args(
        ["--dataset", "defects4j", "--json-retry-timeout", "120"]
    )
    assert args.json_retry_timeout == 120


def test_dev_team_plugin_path_default_is_none() -> None:
    args = cli._build_parser().parse_args(["--dataset", "defects4j"])
    assert args.dev_team_plugin_path is None


def test_dev_team_plugin_path_override_still_works() -> None:
    args = cli._build_parser().parse_args(
        [
            "--dataset",
            "defects4j",
            "--dev-team-plugin-path",
            "/tmp/worktree/plugins/dev-team",
        ]
    )
    assert args.dev_team_plugin_path == "/tmp/worktree/plugins/dev-team"


class _FakeCase:
    def __init__(self, bug_id: str) -> None:
        self.bug_id = bug_id


def _fake_list_bugs(project: str, home: str) -> list[_FakeCase]:
    return [_FakeCase(str(n)) for n in range(1, 6)]  # bug ids "1".."5"


def _fake_list_projects(home: str) -> list[str]:
    return ["Lang"]


@pytest.fixture(autouse=True)
def _patch_adapter():
    with (
        patch.object(cli.defects4j_adapter, "list_bugs", side_effect=_fake_list_bugs),
        patch.object(
            cli.defects4j_adapter, "list_projects", side_effect=_fake_list_projects
        ),
    ):
        yield


def test_bug_ids_filters_to_exact_explicit_set():
    cases = cli._list_cases(
        "defects4j",
        home="unused",
        project_filter="Lang",
        limit_projects=None,
        sample=None,
        bug_ids={"2", "4"},
    )
    assert sorted(c.bug_id for c in cases) == ["2", "4"]


def test_bug_ids_takes_precedence_over_sample():
    """An explicit --bug-ids selection must not be subject to --sample's
    random thinning — the whole point is deterministic, pinned case IDs."""
    cases = cli._list_cases(
        "defects4j",
        home="unused",
        project_filter="Lang",
        limit_projects=None,
        sample=1,
        bug_ids={"1", "2", "3"},
    )
    assert sorted(c.bug_id for c in cases) == ["1", "2", "3"]


def test_bug_ids_silently_drops_unmatched_ids():
    """An id with no matching case (typo, wrong project) is just absent from
    the result — not an error — mirroring --sample's non-strict behavior."""
    cases = cli._list_cases(
        "defects4j",
        home="unused",
        project_filter="Lang",
        limit_projects=None,
        sample=None,
        bug_ids={"2", "999"},
    )
    assert [c.bug_id for c in cases] == ["2"]


def test_no_bug_ids_falls_back_to_existing_sample_behavior():
    cases = cli._list_cases(
        "defects4j",
        home="unused",
        project_filter="Lang",
        limit_projects=None,
        sample=None,
        bug_ids=None,
    )
    assert sorted(c.bug_id for c in cases) == ["1", "2", "3", "4", "5"]


def test_parse_bug_ids_arg_splits_comma_separated_string():
    assert cli._parse_bug_ids("36,44, 7 ,23") == {"36", "44", "7", "23"}


def test_parse_bug_ids_arg_none_stays_none():
    assert cli._parse_bug_ids(None) is None


def test_max_cost_usd_default_is_none() -> None:
    args = cli._build_parser().parse_args(["--dataset", "defects4j"])
    assert args.max_cost_usd is None


def test_max_cost_usd_override_still_works() -> None:
    args = cli._build_parser().parse_args(
        ["--dataset", "defects4j", "--max-cost-usd", "12.5"]
    )
    assert args.max_cost_usd == 12.5


def test_max_cost_usd_rejects_zero() -> None:
    with pytest.raises(SystemExit):
        cli._build_parser().parse_args(
            ["--dataset", "defects4j", "--max-cost-usd", "0"]
        )


def test_max_cost_usd_rejects_negative() -> None:
    with pytest.raises(SystemExit):
        cli._build_parser().parse_args(
            ["--dataset", "defects4j", "--max-cost-usd", "-1"]
        )


class _FullFakeCase:
    """Unlike `_FakeCase` above (which only needs `.bug_id` for
    `_list_cases`' filtering tests), `cli.run()`'s dispatch path calls
    `.to_dict()` on every case — this stand-in supports that."""

    def __init__(self, bug_id: str) -> None:
        self.bug_id = bug_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset": "defects4j",
            "project": "Lang",
            "bug_id": self.bug_id,
            "language": "java",
            "ground_truth_files": [],
            "ground_truth_hunks": [],
            "description": None,
            "extra": {},
        }


def _fake_list_bugs_full(project: str, home: str) -> list[_FullFakeCase]:
    return [_FullFakeCase(str(n)) for n in range(1, 6)]  # bug ids "1".."5"


@pytest.fixture
def _patch_run_dependencies(monkeypatch: pytest.MonkeyPatch):
    """Stand in for everything `cli.run()` needs besides case selection —
    dataset bootstrap/detection and the actual dispatch loop — so tests can
    drive `cli.run()`/`cli.main()` end to end without real Defects4J/claude."""
    monkeypatch.setattr(
        cli.bootstrap,
        "ensure_defects4j_home",
        lambda explicit_home: {"home": "fake-home", "bin": "defects4j", "env": {}},
    )
    monkeypatch.setattr(cli.defects4j_adapter, "detect", lambda home, bin: True)
    monkeypatch.setattr(cli.defects4j_adapter, "list_bugs", _fake_list_bugs_full)
    monkeypatch.setattr(cli.defects4j_adapter, "list_projects", lambda home: ["Lang"])
    monkeypatch.setattr(
        cli.report, "write_report", lambda results_dir: Path(results_dir) / "report.md"
    )


def test_pre_sweep_estimate_warning_printed_before_dispatch(
    tmp_path: Path,
    _patch_run_dependencies,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli.scheduler, "run_pending", lambda *a, **k: 0.0)
    args = cli._build_parser().parse_args(
        ["--dataset", "defects4j", "--project", "Lang", "--results-dir", str(tmp_path)]
    )
    exit_code = cli.run(args)
    assert exit_code == 0
    err = capsys.readouterr().err
    assert "about to dispatch 5 case(s)" in err
    # 5 cases * $4.50 per dispatch * 2 dispatches (buggy + fixed review)
    assert "$45.00" in err
    assert "includes the fixed-revision review" in err


def test_pre_sweep_estimate_counts_one_dispatch_per_case_without_fixed_review(
    tmp_path: Path,
    _patch_run_dependencies,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli.scheduler, "run_pending", lambda *a, **k: 0.0)
    args = cli._build_parser().parse_args(
        [
            "--dataset",
            "defects4j",
            "--project",
            "Lang",
            "--no-fixed-review",
            "--results-dir",
            str(tmp_path),
        ]
    )
    assert cli.run(args) == 0
    err = capsys.readouterr().err
    assert "about to dispatch 5 case(s)" in err
    assert "$22.50" in err  # 5 cases * $4.50 per dispatch
    assert "fixed-revision review" not in err


def test_pre_sweep_estimate_scales_the_per_dispatch_constant(
    tmp_path: Path,
    _patch_run_dependencies,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli.scheduler, "run_pending", lambda *a, **k: 0.0)
    monkeypatch.setattr(cli, "DEFAULT_COST_PER_DISPATCH_ESTIMATE_USD", 1.0)
    args = cli._build_parser().parse_args(
        [
            "--dataset",
            "defects4j",
            "--project",
            "Lang",
            "--no-fixed-review",
            "--results-dir",
            str(tmp_path),
        ]
    )
    assert cli.run(args) == 0
    assert "$5.00" in capsys.readouterr().err  # 5 cases * $1.00 * 1 dispatch


def test_pre_sweep_estimate_skipped_when_report_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = cli._build_parser().parse_args(
        ["--report-only", "--results-dir", str(tmp_path)]
    )
    exit_code = cli.run(args)
    assert exit_code == 0
    err = capsys.readouterr().err
    assert "about to dispatch" not in err


def test_pre_sweep_estimate_skipped_when_resume_leaves_zero_pending(
    tmp_path: Path,
    _patch_run_dependencies,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Drives the real --resume pending-computation path down to zero by
    pre-seeding results.jsonl with every case _fake_list_bugs_full produces."""
    results_dir = tmp_path
    with open(results_dir / "results.jsonl", "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(
                    {
                        "dataset": "defects4j",
                        "project": "Lang",
                        "bug_id": str(n),
                        "skipped": False,
                        "hit": True,
                    }
                )
                + "\n" for n in range(1, 6))

    called = []
    monkeypatch.setattr(
        cli.scheduler,
        "run_pending",
        lambda pending, **k: (called.append(len(pending)), 0.0)[1],
    )
    args = cli._build_parser().parse_args(
        [
            "--dataset",
            "defects4j",
            "--project",
            "Lang",
            "--resume",
            "--results-dir",
            str(results_dir),
        ]
    )
    exit_code = cli.run(args)
    assert exit_code == 0
    assert called == [0]  # every case was already processed
    err = capsys.readouterr().err
    assert "about to dispatch" not in err


# --- #2051: --dataset recorded-diff wiring ---

_REAL_FIXTURES_DIR = (
    Path(__file__).resolve().parents[2]
    / "evals"
    / "code-review-benchmark"
    / "fixtures"
    / "recorded-diffs"
)


def test_dataset_accepts_recorded_diff_choice() -> None:
    args = cli._build_parser().parse_args(
        ["--dataset", "recorded-diff", "--diffs-dir", "/some/dir"]
    )
    assert args.dataset == "recorded-diff"
    assert args.diffs_dir == "/some/dir"


def test_recorded_diff_requires_diffs_dir(tmp_path: Path) -> None:
    args = cli._build_parser().parse_args(
        ["--dataset", "recorded-diff", "--results-dir", str(tmp_path)]
    )
    assert cli.run(args) == 1


def test_recorded_diff_missing_dir_fails_loudly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = cli._build_parser().parse_args(
        [
            "--dataset",
            "recorded-diff",
            "--diffs-dir",
            str(tmp_path / "does-not-exist"),
            "--results-dir",
            str(tmp_path),
        ]
    )
    exit_code = cli.run(args)
    assert exit_code == 1
    assert "no recorded-diff cases found" in capsys.readouterr().err


def test_recorded_diff_dispatches_via_run_recorded_diff_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end (fake dispatch/scheduler) check that `--dataset
    recorded-diff` routes through `runner.run_recorded_diff_case` /
    `runner.append_recorded_diff_result`, not the recall-scoring pair."""
    seen_run_case_fn = []
    seen_append_fn = []

    def fake_run_pending(pending, **kwargs):
        seen_run_case_fn.append(kwargs["run_case_fn"])
        seen_append_fn.append(kwargs["append_fn"])
        return 1.23

    monkeypatch.setattr(cli.scheduler, "run_pending", fake_run_pending)
    monkeypatch.setattr(
        cli.runner, "make_isolated_dispatch_fn", lambda **k: (lambda p, c: {})
    )

    args = cli._build_parser().parse_args(
        [
            "--dataset",
            "recorded-diff",
            "--diffs-dir",
            str(_REAL_FIXTURES_DIR),
            "--results-dir",
            str(tmp_path),
        ]
    )
    exit_code = cli.run(args)
    assert exit_code == 0
    assert seen_run_case_fn == [cli.runner.run_recorded_diff_case]
    assert seen_append_fn == [cli.runner.append_recorded_diff_result]


# --- fixed-revision review wiring ---

_REVIEWED_FILE = "src/Foo.java"


class _CaseWithFixHunk:
    """A case whose inline ground truth already carries new-side ranges."""

    def __init__(self, bug_id: str) -> None:
        self.bug_id = bug_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset": "defects4j",
            "project": "Lang",
            "bug_id": self.bug_id,
            "language": "java",
            "ground_truth_files": [_REVIEWED_FILE],
            "ground_truth_hunks": [
                {
                    "file": _REVIEWED_FILE,
                    "start_line": 10,
                    "end_line": 12,
                    "new_start": 10,
                    "new_end": 13,
                    "new_count": 4,
                }
            ],
            "description": None,
            "extra": {},
        }


class _SweepRecorder:
    """Fake adapter checkout + fake dispatch that log what a sweep did."""

    def __init__(self) -> None:
        self.checkout_calls: list[tuple[str, str]] = []
        self.dispatched_prompts: list[str] = []

    def checkout(self, case: Any, workdir: str, **kwargs: Any) -> bool:
        self.checkout_calls.append((case.bug_id, kwargs.get("revision", "buggy")))
        target = Path(workdir) / _REVIEWED_FILE
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("stub\n", encoding="utf-8")
        return True

    def dispatch(self, prompt: str, cwd: str) -> dict[str, Any]:
        self.dispatched_prompts.append(prompt)
        return {
            "raw_stdout": "{}",
            "result_text": json.dumps({"agents": []}),
            "cost_usd": 1.0,
        }


@pytest.fixture
def sweep(_patch_run_dependencies, monkeypatch: pytest.MonkeyPatch) -> _SweepRecorder:
    recorder = _SweepRecorder()
    monkeypatch.setattr(
        cli.defects4j_adapter,
        "list_bugs",
        lambda project, home: [_CaseWithFixHunk("1"), _CaseWithFixHunk("2")],
    )
    monkeypatch.setattr(cli.defects4j_adapter, "checkout", recorder.checkout)
    monkeypatch.setattr(
        cli.runner, "make_isolated_dispatch_fn", lambda **k: recorder.dispatch
    )
    return recorder


def _sweep_args(tmp_path: Path, *extra: str) -> Any:
    return cli._build_parser().parse_args(
        [
            "--dataset",
            "defects4j",
            "--project",
            "Lang",
            "--no-verify-tests",
            "--workers",
            "1",
            "--results-dir",
            str(tmp_path),
            *extra,
        ]
    )


def _written_records(results_dir: Path) -> list[dict[str, Any]]:
    path = results_dir / "results.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_tolerance_help_says_it_also_applies_to_the_fixed_revision() -> None:
    parser = cli._build_parser()
    (tolerance,) = (a for a in parser._actions if "--tolerance" in a.option_strings)
    assert "fixed" in tolerance.help


def test_no_fixed_review_defaults_off() -> None:
    args = cli._build_parser().parse_args(["--dataset", "defects4j"])
    assert args.no_fixed_review is False


def test_no_fixed_review_flag_switches_the_fixed_side_off() -> None:
    args = cli._build_parser().parse_args(
        ["--dataset", "defects4j", "--no-fixed-review"]
    )
    assert args.no_fixed_review is True


class _RevisionRecordingCheckout:
    """Stands in for an adapter's `checkout`, recording the `revision` it got."""

    def __init__(self) -> None:
        self.revisions: list[str] = []

    def __call__(self, case: Any, workdir: str, **kwargs: Any) -> bool:
        self.revisions.append(kwargs["revision"])
        return True


@pytest.mark.parametrize("revision", ["buggy", "fixed"])
@pytest.mark.parametrize(
    ("dataset", "adapter_name"),
    [("defects4j", "defects4j_adapter"), ("bugsjs", "bugsjs_adapter")],
)
def test_make_checkout_fn_passes_the_revision_to_the_adapter(
    monkeypatch: pytest.MonkeyPatch, dataset: str, adapter_name: str, revision: str
) -> None:
    checkout = _RevisionRecordingCheckout()
    monkeypatch.setattr(getattr(cli, adapter_name), "checkout", checkout)
    cli._make_checkout_fn(dataset, object(), "home", revision=revision)("wd")
    assert checkout.revisions == [revision]


def test_run_reviews_the_buggy_and_the_fixed_revision_of_each_case(
    tmp_path: Path, sweep: _SweepRecorder
) -> None:
    assert cli.run(_sweep_args(tmp_path)) == 0
    assert sweep.checkout_calls == [
        ("1", "buggy"),
        ("1", "fixed"),
        ("2", "buggy"),
        ("2", "fixed"),
    ]
    assert len(sweep.dispatched_prompts) == 4
    assert all("fixed_review" in r for r in _written_records(tmp_path))


def test_no_fixed_review_dispatches_only_the_buggy_revision(
    tmp_path: Path, sweep: _SweepRecorder
) -> None:
    assert cli.run(_sweep_args(tmp_path, "--no-fixed-review")) == 0
    assert sweep.checkout_calls == [("1", "buggy"), ("2", "buggy")]
    assert len(sweep.dispatched_prompts) == 2
    assert not any("fixed_review" in r for r in _written_records(tmp_path))


def test_resume_skips_a_finished_case_and_reruns_an_unrecorded_one_in_full(
    tmp_path: Path, sweep: _SweepRecorder
) -> None:
    """Case 1 has a finished record. Case 2 was interrupted after its buggy
    review, so no record exists and both of its sides run again."""
    finished = {"dataset": "defects4j", "project": "Lang", "bug_id": "1"}
    (tmp_path / "results.jsonl").write_text(
        json.dumps({**finished, "skipped": False, "hit": True}) + "\n",
        encoding="utf-8",
    )
    assert cli.run(_sweep_args(tmp_path, "--resume")) == 0
    assert sweep.checkout_calls == [("2", "buggy"), ("2", "fixed")]
    assert len(sweep.dispatched_prompts) == 2
    records = _written_records(tmp_path)
    assert [r["bug_id"] for r in records] == ["1", "2"]
    assert "fixed_review" in records[1]


def test_recorded_diff_cases_get_no_fixed_checkout_fn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen_kwargs: list[dict[str, Any]] = []

    def fake_run_pending(pending, **kwargs):
        case = pending[0][0]
        seen_kwargs.append(kwargs["make_kwargs"](case))
        return 0.0

    monkeypatch.setattr(cli.scheduler, "run_pending", fake_run_pending)
    monkeypatch.setattr(
        cli.runner, "make_isolated_dispatch_fn", lambda **k: lambda p, c: {}
    )
    args = cli._build_parser().parse_args(
        [
            "--dataset",
            "recorded-diff",
            "--diffs-dir",
            str(_REAL_FIXTURES_DIR),
            "--results-dir",
            str(tmp_path),
        ]
    )
    assert cli.run(args) == 0
    assert "fixed_checkout_fn" not in seen_kwargs[0]
    assert "review_fixed" not in seen_kwargs[0]
