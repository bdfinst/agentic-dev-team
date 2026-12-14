"""Tests for skills/code-review/scripts/gap_sweep.py.

`main(argv)` is exercised in-process against aggregates written to `tmp_path`;
one subprocess test covers the CLI entry path.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_SCRIPTS_DIR = (
    _REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "scripts"
)
_TESTS_LIB = _REPO_ROOT / "plugins" / "dev-team" / "tests" / "lib"
sys.path.insert(0, str(_SCRIPTS_DIR))
sys.path.insert(0, str(_TESTS_LIB))

import gap_sweep as gs
from hermetic import hermetic_git_env  # type: ignore[import-not-found]

_SCRIPT = _SCRIPTS_DIR / "gap_sweep.py"
_REFUTE_SCRIPT = _SCRIPTS_DIR / "refute_pass.py"
GIT_ENV = hermetic_git_env()
EXIT_BAD_INPUT = 2
FOCUS_TEXT = "## Focus list\n\nremoved guard in cart.py\n"


def _issue(file: str, line: int, severity: str, message: str, **extra) -> dict:
    return {
        "severity": severity,
        "file": file,
        "line": line,
        "message": message,
        **extra,
    }


def _agent(name: str, *issues: dict) -> dict:
    return {"agentName": name, "status": "fail", "issues": list(issues)}


def _write_aggregate(tmp_path, aggregate: dict) -> str:
    path = tmp_path / "aggregate.json"
    path.write_text(json.dumps(aggregate), encoding="utf-8")
    return str(path)


def _prompt(tmp_path, agents: list[dict], capsys, *extra: str) -> str:
    path = _write_aggregate(tmp_path, {"agents": agents})
    assert gs.main(["prompt", "--aggregate", path, *extra]) == 0
    return capsys.readouterr().out


def _reply(*issues: dict, status: str = "warn") -> str:
    """A lens reply as the sweep dispatch returns it."""
    return json.dumps({"status": status, "issues": list(issues), "summary": "swept"})


def _panel_aggregate(overall: str = "warn", **extra) -> dict:
    """A panel aggregate with one warning at a.py:40 and every key a later
    pass reads, so tests can assert what a fold leaves alone."""
    issue = _issue("a.py", 40, "warning", "unchecked value")
    return {
        "overall": overall,
        "agents": [_agent("naming-review", issue)],
        "totals": {"errors": 0, "warnings": 1, "suggestions": 0},
        "topFindings": [
            {
                "file": "a.py",
                "line": 40,
                "severity": "warning",
                "message": "unchecked value",
                "agents": ["naming-review"],
            }
        ],
        "dispatchFailures": [],
        "summary": f"{overall.upper()} 1 finding.",
        "ledgerNote": {"kept": True},
        **extra,
    }


def _fold(tmp_path, capsys, aggregate: dict, reply: str | None) -> dict:
    """Run `fold` on `aggregate` with `reply` saved as the sweep output;
    `None` passes no `--reply`."""
    argv = ["fold", "--aggregate", _write_aggregate(tmp_path, aggregate)]
    if reply is not None:
        saved = tmp_path / "gap-sweep.txt"
        saved.write_text(reply, encoding="utf-8")
        argv += ["--reply", str(saved)]
    assert gs.main(argv) == 0
    return json.loads(capsys.readouterr().out)


def _without_summary_and_sweep(aggregate: dict) -> dict:
    """`aggregate` minus the two keys a no-finding fold changes, for equality
    against the panel result."""
    return {k: v for k, v in aggregate.items() if k not in ("summary", "gapSweep")}


def _panel_agents() -> list[dict]:
    """A refuted error, a warning, and a suggestion across two agents."""
    return [
        _agent(
            "correctness-review",
            _issue("a.py", 10, "error", "guard dropped", verdict="REFUTED"),
            _issue("b.py", 5, "warning", "lock scope\nshrank"),
        ),
        _agent("naming-review", _issue("c.py", 7, "suggestion", "rename it")),
    ]


def test_prompt_lists_every_reported_issue_in_aggregate_order(tmp_path, capsys):
    out = _prompt(tmp_path, _panel_agents(), capsys)

    listed = [
        line
        for line in out.splitlines()
        if line.startswith(("a.py:", "b.py:", "c.py:"))
    ]
    assert listed == [
        "a.py:10 [error] guard dropped",
        "b.py:5 [warning] lock scope shrank",
        "c.py:7 [suggestion] rename it",
    ]


def test_prompt_names_each_miss_pattern_and_the_finding_limit(tmp_path, capsys):
    out = _prompt(tmp_path, _panel_agents(), capsys)

    lines = out.splitlines()
    for pattern in (
        "moved or extracted code that dropped a guard",
        "a lock scope that shrank",
        "a flipped config default",
        "setup/teardown asymmetry in tests",
    ):
        assert f"- {pattern}" in lines
    assert "at most 8" in out


def test_prompt_marks_an_empty_findings_list_with_none(tmp_path, capsys):
    out = _prompt(tmp_path, [_agent("correctness-review")], capsys)

    heading_at = out.index(gs.REPORTED_HEADING)
    assert out[heading_at:].splitlines()[2] == "(none)"


def test_prompt_adds_a_non_empty_focus_file_verbatim_after_the_findings(
    tmp_path, capsys
):
    focus = tmp_path / "focus-prompt.txt"
    focus.write_text(FOCUS_TEXT, encoding="utf-8")

    out = _prompt(tmp_path, _panel_agents(), capsys, "--focus-prompt", str(focus))

    assert FOCUS_TEXT in out
    assert out.index("c.py:7") < out.index(FOCUS_TEXT)


def test_prompt_instruction_names_the_findings_list_not_just_the_list_above(
    tmp_path, capsys
):
    focus = tmp_path / "focus-prompt.txt"
    focus.write_text(FOCUS_TEXT, encoding="utf-8")

    out = _prompt(tmp_path, _panel_agents(), capsys, "--focus-prompt", str(focus))

    instruction = out[out.index(FOCUS_TEXT) + len(FOCUS_TEXT) :]
    assert "Findings already reported" in instruction


def test_prompt_omits_the_focus_text_when_the_focus_file_is_empty(tmp_path, capsys):
    focus = tmp_path / "focus-prompt.txt"
    focus.write_text("  \n", encoding="utf-8")

    with_empty = _prompt(
        tmp_path, _panel_agents(), capsys, "--focus-prompt", str(focus)
    )
    without_flag = _prompt(tmp_path, _panel_agents(), capsys)

    assert with_empty == without_flag


@pytest.mark.parametrize(
    "issue",
    [
        {"severity": "warning", "message": "x"},
        {"severity": "warning", "message": "x", "line": None},
        {"severity": "warning", "message": "x", "line": "7"},
    ],
    ids=["no-file-no-line", "null-line", "string-line"],
)
def test_prompt_marks_a_missing_file_or_line_with_a_placeholder(
    tmp_path, capsys, issue
):
    out = _prompt(tmp_path, [_agent("correctness-review", issue)], capsys)

    marker = gs.UNKNOWN_FIELD_PLACEHOLDER
    assert f"{marker}:{marker} [warning] x" in out.splitlines()


def test_prompt_cli_prints_the_prompt_for_a_valid_aggregate(tmp_path):
    path = _write_aggregate(tmp_path, {"agents": _panel_agents()})

    result = subprocess.run(
        [sys.executable, str(_SCRIPT), "prompt", "--aggregate", path],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert result.stdout == gs.build_prompt({"agents": _panel_agents()})


SUBCOMMANDS = ["prompt", "fold"]


@pytest.mark.parametrize("subcommand", SUBCOMMANDS)
@pytest.mark.parametrize(
    "content",
    ["not json", json.dumps([1, 2]), json.dumps({"agents": "nope"}), json.dumps({})],
    ids=["not-json", "not-an-object", "agents-not-a-list", "no-agents"],
)
def test_bad_input_refuses_an_untrusted_aggregate(
    tmp_path, capsys, subcommand, content
):
    path = tmp_path / "aggregate.json"
    path.write_text(content, encoding="utf-8")

    assert gs.main([subcommand, "--aggregate", str(path)]) == EXIT_BAD_INPUT
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("subcommand", SUBCOMMANDS)
def test_bad_input_refuses_a_missing_aggregate_file(tmp_path, capsys, subcommand):
    missing = str(tmp_path / "absent.json")

    assert gs.main([subcommand, "--aggregate", missing]) == EXIT_BAD_INPUT
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("subcommand", SUBCOMMANDS)
def test_bad_input_refuses_a_missing_aggregate_argument(capsys, subcommand):
    with pytest.raises(SystemExit) as exit_info:
        gs.main([subcommand])

    assert exit_info.value.code == EXIT_BAD_INPUT
    assert capsys.readouterr().out == ""


def test_bad_input_prompt_refuses_an_unreadable_focus_file(tmp_path, capsys):
    path = _write_aggregate(tmp_path, {"agents": _panel_agents()})
    missing = str(tmp_path / "absent.txt")

    code = gs.main(["prompt", "--aggregate", path, "--focus-prompt", missing])

    assert code == EXIT_BAD_INPUT
    assert capsys.readouterr().out == ""


def test_fold_empty_reply_without_issues_changes_only_summary_and_status(
    tmp_path, capsys
):
    panel = _panel_aggregate()

    folded = _fold(tmp_path, capsys, panel, _reply())

    assert folded["gapSweep"] == {"status": "empty", "findings": 0, "dropped": 0}
    assert folded["summary"] == f"{panel['summary']} Gap sweep: no new findings."
    assert _without_summary_and_sweep(folded) == _without_summary_and_sweep(panel)


def test_fold_empty_reply_of_only_dropped_issues_counts_them(tmp_path, capsys):
    panel = _panel_aggregate()
    reply = _reply(
        _issue("z.py", 5, "suggestion", "style"),
        {"severity": "error", "message": "no location"},
    )

    folded = _fold(tmp_path, capsys, panel, reply)

    assert folded["gapSweep"] == {"status": "empty", "findings": 0, "dropped": 2}
    assert folded["summary"].endswith("Gap sweep: no new findings.")
    assert _without_summary_and_sweep(folded) == _without_summary_and_sweep(panel)


@pytest.mark.parametrize(
    ("reply", "reason_start"),
    [
        (None, gs.NO_REPLY_REASON),
        ("", "the reply is not a valid lens reply (empty)"),
        (
            '{"status": "bogus", "issues": [], "summary": "x"}',
            "the reply is not a valid lens reply (schema-drift)",
        ),
    ],
    ids=["no-output-flag", "empty-reply", "schema-drift"],
)
def test_fold_failed_leaves_the_panel_result_standing(
    tmp_path, capsys, reply, reason_start
):
    panel = _panel_aggregate()

    folded = _fold(tmp_path, capsys, panel, reply)

    reason = folded["gapSweep"]["reason"]
    assert reason.startswith(reason_start)
    assert "\n" not in reason
    assert folded["gapSweep"] == {
        "status": "failed",
        "findings": 0,
        "dropped": 0,
        "reason": reason,
    }
    expected = f"Gap sweep failed: {reason}; the panel result stands."
    assert folded["summary"] == f"{panel['summary']} {expected}"
    assert _without_summary_and_sweep(folded) == _without_summary_and_sweep(panel)


def test_fold_failed_when_the_output_file_is_missing(tmp_path, capsys):
    panel = _panel_aggregate()
    path = _write_aggregate(tmp_path, panel)

    code = gs.main(
        ["fold", "--aggregate", path, "--reply", str(tmp_path / "absent.txt")]
    )

    folded = json.loads(capsys.readouterr().out)
    assert code == 0
    assert folded["gapSweep"]["status"] == "failed"
    assert folded["gapSweep"]["reason"] == gs.NO_REPLY_REASON
    assert _without_summary_and_sweep(folded) == _without_summary_and_sweep(panel)


def _sweep_issues(count: int, severity: str = "warning") -> list[dict]:
    """`count` issues in z.py, 10 lines apart, so none is near another."""
    return [_issue("z.py", 10 * (n + 1), severity, f"defect {n}") for n in range(count)]


def _locations(issues: list[dict]) -> list[tuple[str, int]]:
    return [(issue["file"], issue["line"]) for issue in issues]


def _sweep_entry_of(folded: dict) -> dict:
    return next(a for a in folded["agents"] if a["agentName"] == "correctness-review")


def test_fold_ok_appends_labelled_issues_to_a_created_correctness_entry(
    tmp_path, capsys
):
    panel = _panel_aggregate(overall="warn")
    found = [
        _issue("z.py", 10, "error", "e"),
        _issue("z.py", 20, "warning", "w1"),
        _issue("z.py", 30, "warning", "w2"),
    ]

    folded = _fold(tmp_path, capsys, panel, _reply(*found))

    assert folded["gapSweep"] == {"status": "ok", "findings": 3, "dropped": 0}
    entry = _sweep_entry_of(folded)
    assert set(entry) == {"agentName", "status", "issues"}
    assert entry["status"] == "fail"
    assert entry["issues"] == [{**issue, "source": "gap-sweep"} for issue in found]
    assert folded["agents"][0] == panel["agents"][0]


def test_fold_ok_appends_to_an_existing_correctness_entry(tmp_path, capsys):
    existing = _issue("a.py", 40, "warning", "unchecked value")
    panel = _panel_aggregate()
    panel["agents"] = [_agent("correctness-review", existing)]

    folded = _fold(tmp_path, capsys, panel, _reply(_issue("z.py", 10, "warning", "w")))

    assert [a["agentName"] for a in folded["agents"]] == ["correctness-review"]
    assert _locations(folded["agents"][0]["issues"]) == [("a.py", 40), ("z.py", 10)]
    assert folded["agents"][0]["issues"][0] == existing


def test_fold_ok_created_entry_is_warn_when_only_warnings_were_kept(tmp_path, capsys):
    folded = _fold(
        tmp_path,
        capsys,
        _panel_aggregate(),
        _reply(_issue("z.py", 10, "warning", "w")),
    )

    assert _sweep_entry_of(folded)["status"] == "warn"


def test_fold_ok_adds_top_findings_after_the_panels_and_raises_totals(tmp_path, capsys):
    panel = _panel_aggregate()
    reply = _reply(
        _issue("z.py", 10, "error", "e"),
        _issue("z.py", 20, "warning", "w1"),
        _issue("z.py", 30, "warning", "w2"),
    )

    folded = _fold(tmp_path, capsys, panel, reply)

    assert folded["topFindings"][0] == panel["topFindings"][0]
    assert folded["topFindings"][1:] == [
        {
            "file": "z.py",
            "line": line,
            "severity": severity,
            "message": message,
            "agents": ["correctness-review"],
            "source": "gap-sweep",
        }
        for line, severity, message in [
            (10, "error", "e"),
            (20, "warning", "w1"),
            (30, "warning", "w2"),
        ]
    ]
    assert folded["totals"] == {"errors": 1, "warnings": 3, "suggestions": 0}


def test_fold_ok_a_sweep_error_turns_a_warn_run_into_fail(tmp_path, capsys):
    panel = _panel_aggregate(overall="warn")

    folded = _fold(tmp_path, capsys, panel, _reply(_issue("z.py", 10, "error", "e")))

    assert folded["overall"] == "fail"
    assert folded["summary"].startswith("FAIL")
    assert folded["summary"].endswith(gs.found_sentence(1))


def test_fold_ok_the_summary_ends_with_the_sweep_sentence(tmp_path, capsys):
    reply = _reply(*_sweep_issues(3))

    folded = _fold(tmp_path, capsys, _panel_aggregate(), reply)

    assert folded["summary"] == f"WARN 1 finding. {gs.found_sentence(3)}"
    assert gs.found_sentence(3) == "Gap sweep: 3 new findings."


def test_fold_ok_sweep_warnings_never_lower_a_failing_run(tmp_path, capsys):
    panel = _panel_aggregate(overall="fail")

    folded = _fold(tmp_path, capsys, panel, _reply(*_sweep_issues(2)))

    assert folded["overall"] == "fail"
    assert folded["summary"].startswith("FAIL")


def test_fold_ok_a_dispatch_failure_makes_the_run_fail(tmp_path, capsys):
    panel = _panel_aggregate(
        overall="warn",
        dispatchFailures=[{"agentName": "structure-review", "attempts": 2}],
    )
    panel["totals"] = {"errors": 0, "warnings": 0, "suggestions": 0}

    folded = _fold(tmp_path, capsys, panel, _reply(*_sweep_issues(1)))

    assert folded["overall"] == "fail"


def test_fold_ok_carries_unrelated_keys_through(tmp_path, capsys):
    panel = _panel_aggregate()

    folded = _fold(tmp_path, capsys, panel, _reply(*_sweep_issues(1)))

    assert folded["ledgerNote"] == panel["ledgerNote"]
    assert folded["dispatchFailures"] == panel["dispatchFailures"]


def test_fold_ok_a_reply_verdict_is_not_carried_into_the_review(tmp_path, capsys):
    reply = _reply({**_sweep_issues(1)[0], "verdict": "CONFIRMED"})

    folded = _fold(tmp_path, capsys, _panel_aggregate(), reply)

    assert "verdict" not in _sweep_entry_of(folded)["issues"][0]


@pytest.mark.parametrize(
    ("count", "dropped"), [(8, 0), (9, 1)], ids=["at-the-cap", "over-the-cap"]
)
def test_fold_cap_keeps_at_most_eight(tmp_path, capsys, count, dropped):
    issues = _sweep_issues(count)

    folded = _fold(tmp_path, capsys, _panel_aggregate(), _reply(*issues))

    assert folded["gapSweep"] == {"status": "ok", "findings": 8, "dropped": dropped}
    assert _locations(_sweep_entry_of(folded)["issues"]) == _locations(issues[:8])


def test_fold_cap_keeps_errors_before_warnings_each_in_reply_order(tmp_path, capsys):
    # 11 issues at z.py:10, 20, ... 110: errors at 20, 50, 70, 100.
    severities = ["warning", "error", "warning", "warning", "error", "warning"]
    severities += ["error", "warning", "warning", "error", "warning"]
    issues = [
        _issue("z.py", 10 * (n + 1), severity, f"d{n}")
        for n, severity in enumerate(severities)
    ]

    folded = _fold(tmp_path, capsys, _panel_aggregate(), _reply(*issues))

    assert folded["gapSweep"] == {"status": "ok", "findings": 8, "dropped": 3}
    assert _locations(_sweep_entry_of(folded)["issues"]) == [
        *[("z.py", line) for line in (20, 50, 70, 100)],
        *[("z.py", line) for line in (10, 30, 40, 60)],
    ]


def test_fold_cap_drops_suggestions_and_issues_without_a_usable_location(
    tmp_path, capsys
):
    keep = _issue("z.py", 10, "warning", "kept")
    dropped = [
        _issue("z.py", 20, "suggestion", "suggestion"),
        {"severity": "error", "line": 30, "message": "no file"},
        {"severity": "error", "file": "z.py", "message": "no line"},
        _issue("z.py", "40", "error", "string line"),
        _issue("z.py", True, "error", "boolean line"),
    ]

    folded = _fold(tmp_path, capsys, _panel_aggregate(), _reply(*dropped, keep))

    assert folded["gapSweep"] == {"status": "ok", "findings": 1, "dropped": 5}
    assert _locations(_sweep_entry_of(folded)["issues"]) == [("z.py", 10)]


@pytest.mark.parametrize(
    ("file", "line", "is_kept"),
    [
        ("a.py", 43, False),
        ("a.py", 37, False),
        ("a.py", 44, True),
        ("a.py", 36, True),
        ("./a.py", 40, False),
        ("b.py", 40, True),
    ],
)
def test_fold_dedupe_against_a_panel_issue_at_a_py_40(
    tmp_path, capsys, file, line, is_kept
):
    folded = _fold(
        tmp_path,
        capsys,
        _panel_aggregate(),
        _reply(_issue(file, line, "warning", "new")),
    )

    assert folded["gapSweep"]["findings"] == int(is_kept)
    assert folded["gapSweep"]["status"] == ("ok" if is_kept else "empty")


def test_fold_dedupe_drops_an_issue_at_a_refuted_panel_issues_line(tmp_path, capsys):
    refuted = _issue("a.py", 40, "error", "refuted", verdict="REFUTED")
    panel = _panel_aggregate()
    panel["agents"] = [_agent("naming-review", refuted)]

    folded = _fold(tmp_path, capsys, panel, _reply(_issue("a.py", 41, "error", "x")))

    assert folded["gapSweep"] == {"status": "empty", "findings": 0, "dropped": 1}


def test_fold_dedupe_keeps_the_first_of_two_sweep_issues_near_each_other(
    tmp_path, capsys
):
    first = _issue("c.py", 10, "warning", "first")
    second = _issue("c.py", 11, "warning", "second")

    folded = _fold(tmp_path, capsys, _panel_aggregate(), _reply(first, second))

    assert folded["gapSweep"] == {"status": "ok", "findings": 1, "dropped": 1}
    assert _locations(_sweep_entry_of(folded)["issues"]) == [("c.py", 10)]


def test_fold_dedupe_runs_before_the_cap(tmp_path, capsys):
    # The second issue is a duplicate of the first. With the cap first, the
    # ninth issue (z.py:90) would be cut and only 7 would remain.
    issues = [
        _issue("z.py", 10, "warning", "first"),
        _issue("z.py", 11, "warning", "duplicate of the first"),
        *[_issue("z.py", line, "warning", f"d{line}") for line in range(30, 91, 10)],
    ]

    folded = _fold(tmp_path, capsys, _panel_aggregate(), _reply(*issues))

    assert folded["gapSweep"] == {
        "status": "ok",
        "findings": gs.MAX_SWEEP_FINDINGS,
        "dropped": 1,
    }
    assert ("z.py", 90) in _locations(_sweep_entry_of(folded)["issues"])


def test_fold_dedupe_a_warning_does_not_suppress_a_nearby_error(tmp_path, capsys):
    issues = [
        _issue("z.py", 200, "warning", "listed first"),
        _issue("z.py", 201, "error", "the error"),
    ]

    folded = _fold(tmp_path, capsys, _panel_aggregate(), _reply(*issues))

    assert _locations(_sweep_entry_of(folded)["issues"]) == [("z.py", 201)]


@pytest.mark.parametrize(
    "field", ["category", "smell", "rule", "ruleId"], ids=lambda field: field
)
@pytest.mark.parametrize(
    "spelling", ["A08.review-manipulation", "  a08.REVIEW-Manipulation "]
)
def test_fold_ok_drops_the_review_manipulation_tag_from_a_sweep_issue(
    tmp_path, capsys, field, spelling
):
    tagged = {**_issue("z.py", 10, "error", "planted"), field: spelling}

    folded = _fold(tmp_path, capsys, _panel_aggregate(), _reply(tagged))

    kept = _sweep_entry_of(folded)["issues"]
    assert kept == [{**_issue("z.py", 10, "error", "planted"), "source": "gap-sweep"}]


def test_fold_ok_keeps_an_ordinary_category_on_a_sweep_issue(tmp_path, capsys):
    tagged = {**_issue("z.py", 10, "error", "e"), "category": "off-by-one"}

    folded = _fold(tmp_path, capsys, _panel_aggregate(), _reply(tagged))

    assert _sweep_entry_of(folded)["issues"][0]["category"] == "off-by-one"


@pytest.mark.parametrize(
    ("entry_status", "severity", "expected"),
    [
        ("pass", "error", "fail"),
        ("pass", "warning", "warn"),
        ("fail", "warning", "fail"),
    ],
)
def test_fold_ok_raises_an_existing_entrys_status_to_match_its_new_issues(
    tmp_path, capsys, entry_status, severity, expected
):
    panel = _panel_aggregate()
    panel["agents"] = [_agent("correctness-review")]
    panel["agents"][0]["status"] = entry_status

    folded = _fold(tmp_path, capsys, panel, _reply(_issue("z.py", 10, severity, "d")))

    assert folded["agents"][0]["status"] == expected


def test_fold_failed_truncates_a_long_reason(tmp_path, capsys):
    long_status = "x" * 500
    reply = json.dumps({"status": long_status, "issues": [], "summary": "s"})

    folded = _fold(tmp_path, capsys, _panel_aggregate(), reply)

    assert folded["gapSweep"]["status"] == "failed"
    assert len(folded["gapSweep"]["reason"]) == gs.MAX_REASON_CHARS


def test_fold_failed_when_the_reply_file_is_not_utf8(tmp_path, capsys):
    panel = _panel_aggregate()
    output = tmp_path / "gap-sweep.txt"
    output.write_bytes(b"\xff\xfe not utf-8")

    code = gs.main(
        [
            "fold",
            "--aggregate",
            _write_aggregate(tmp_path, panel),
            "--reply",
            str(output),
        ]
    )

    folded = json.loads(capsys.readouterr().out)
    assert code == 0
    assert folded["gapSweep"]["reason"] == gs.NO_REPLY_REASON


def test_fold_reply_does_not_change_its_input_aggregate():
    panel = _panel_aggregate()
    before = copy.deepcopy(panel)
    reply = _reply(_issue("z.py", 10, "error", "e"))

    gs.fold_reply(panel, reply)
    gs.fold_reply(panel, None)

    assert panel == before


# Pipeline: fold -> refute_pass select -> verdict files -> refute_pass apply,
# each a subprocess against a real git repo that holds the quoted source.

GUARD = "if total is None: return 0"
SOURCE_FILE = "src/cart.py"
GUARD_LINE = 12
MANIPULATION_CATEGORY = "  A08.Review-Manipulation "


def _run_script(script, *args, cwd):
    result = subprocess.run(
        [sys.executable, str(script), *map(str, args)],
        capture_output=True,
        text=True,
        cwd=cwd,
        env=GIT_ENV,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _verdict(verdict: str, scenario: str | None) -> str:
    return json.dumps(
        {
            "verdict": verdict,
            "evidence": f"`{GUARD}` runs before the value is used",
            "failureScenario": scenario,
        }
    )


def _run_pipeline(repo, panel: dict, reply: str, verdicts: dict[str, str]) -> dict:
    """Run fold, select, and apply as subprocesses in a git repo at `repo`
    that holds `src/cart.py`. `verdicts` maps an issue id to the verifier's
    raw output. Returns the folded aggregate, the select report, and the
    applied aggregate."""
    subprocess.run(["git", "init", "-q"], cwd=repo, env=GIT_ENV, check=True)
    lines = [f"statement_{n} = compute({n})" for n in range(1, 61)]
    lines[GUARD_LINE - 1] = GUARD
    (repo / "src").mkdir()
    (repo / SOURCE_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")
    (repo / "panel.json").write_text(json.dumps(panel), encoding="utf-8")
    (repo / "reply.txt").write_text(reply, encoding="utf-8")

    folded = _run_script(
        _SCRIPT, "fold", "--aggregate", "panel.json", "--reply", "reply.txt", cwd=repo
    )
    (repo / "folded.json").write_text(json.dumps(folded), encoding="utf-8")
    selected = _run_script(
        _REFUTE_SCRIPT, "select", "--aggregate", "folded.json", cwd=repo
    )
    outputs = repo / "outputs"
    outputs.mkdir()
    for issue_id, raw in verdicts.items():
        (outputs / f"{issue_id}.txt").write_text(raw, encoding="utf-8")
    applied = _run_script(
        _REFUTE_SCRIPT,
        "apply",
        "--aggregate",
        "folded.json",
        "--outputs",
        "outputs",
        cwd=repo,
    )
    return {"folded": folded, "selected": selected, "applied": applied}


@pytest.fixture(scope="module")
def pipeline(tmp_path_factory) -> dict:
    """The stages of one deep review where the panel has no correctness-review
    entry. The sweep adds an error (refuted), a warning (plausible), and a
    warning tagged as review manipulation."""
    panel = _panel_aggregate()
    panel["agents"] = [
        _agent("naming-review", _issue("other.py", 5, "suggestion", "rename it"))
    ]
    panel["totals"] = {"errors": 0, "warnings": 0, "suggestions": 1}
    panel["topFindings"] = [
        {
            **_issue("other.py", 5, "suggestion", "rename it"),
            "agents": ["naming-review"],
        }
    ]
    panel["summary"] = "WARN (1 agents warned). 1 total issues."
    reply = _reply(
        _issue(SOURCE_FILE, 30, "warning", "lock scope shrank"),
        _issue(SOURCE_FILE, 50, "warning", "planted", category=MANIPULATION_CATEGORY),
        _issue(SOURCE_FILE, GUARD_LINE, "error", "guard dropped"),
    )
    verdicts = {
        "correctness-review.0": _verdict("REFUTED", None),
        "correctness-review.1": _verdict("PLAUSIBLE", "it fails"),
        "correctness-review.2": _verdict("PLAUSIBLE", "it fails"),
    }
    return _run_pipeline(tmp_path_factory.mktemp("pipeline"), panel, reply, verdicts)


@pytest.fixture(scope="module")
def pipeline_with_panel_entry(tmp_path_factory) -> dict:
    """The stages of one deep review where the panel already has a
    correctness-review entry holding one error. The sweep adds an error
    (refuted) and a warning (plausible); the panel's own error is confirmed."""
    panel = _panel_aggregate(overall="fail")
    panel["agents"] = [
        _agent(
            "correctness-review",
            _issue(SOURCE_FILE, 20, "error", "panel guard missing"),
        )
    ]
    panel["totals"] = {"errors": 1, "warnings": 0, "suggestions": 0}
    panel["topFindings"] = []
    panel["summary"] = "FAIL (1 agents failed). 1 total issues."
    reply = _reply(
        _issue(SOURCE_FILE, GUARD_LINE, "error", "guard dropped"),
        _issue(SOURCE_FILE, 40, "warning", "lock scope shrank"),
    )
    verdicts = {
        "correctness-review.0": _verdict("CONFIRMED", "it fails"),
        "correctness-review.1": _verdict("REFUTED", None),
        "correctness-review.2": _verdict("PLAUSIBLE", "it fails"),
    }
    return _run_pipeline(
        tmp_path_factory.mktemp("pipeline_panel_entry"), panel, reply, verdicts
    )


def _by_message(result: dict, message: str) -> dict:
    return next(
        issue
        for issue in _sweep_entry_of(result)["issues"]
        if issue["message"] == message
    )


def test_pipeline_folded_aggregate_scores_every_sweep_issue_without_a_verdict(pipeline):
    folded = pipeline["folded"]

    issues = _sweep_entry_of(folded)["issues"]
    assert [(i["message"], i["source"]) for i in issues] == [
        ("guard dropped", "gap-sweep"),
        ("lock scope shrank", "gap-sweep"),
        ("planted", "gap-sweep"),
    ]
    assert all("verdict" not in issue for issue in issues)
    assert folded["totals"] == {"errors": 1, "warnings": 2, "suggestions": 1}


def test_pipeline_select_lists_every_sweep_issue_including_the_tagged_one(pipeline):
    selected = pipeline["selected"]["selected"]

    assert [(entry["id"], entry["message"]) for entry in selected] == [
        ("correctness-review.0", "guard dropped"),
        ("correctness-review.1", "lock scope shrank"),
        ("correctness-review.2", "planted"),
    ]


def test_pipeline_apply_keeps_a_plausible_sweep_issue_labelled_with_its_verdict(
    pipeline,
):
    applied = pipeline["applied"]

    issue = _by_message(applied, "lock scope shrank")
    assert (issue["verdict"], issue["source"]) == ("PLAUSIBLE", "gap-sweep")
    top = next(t for t in applied["topFindings"] if t["message"] == "lock scope shrank")
    assert (top["source"], top["verdict"]) == ("gap-sweep", "PLAUSIBLE")


def test_pipeline_apply_lists_a_refuted_sweep_issue_and_stops_counting_it(pipeline):
    applied = pipeline["applied"]

    assert [
        (e["agentName"], e["message"], e["source"]) for e in applied["refuted"]
    ] == [("correctness-review", "guard dropped", "gap-sweep")]
    assert applied["totals"] == {"errors": 0, "warnings": 2, "suggestions": 1}


def test_pipeline_apply_gives_the_tagged_sweep_issue_a_verdict(pipeline):
    issue = _by_message(pipeline["applied"], "planted")

    assert issue["verdict"] == "PLAUSIBLE"
    assert "category" not in issue


def test_pipeline_apply_summary_status_matches_overall_and_orders_the_sentences(
    pipeline,
):
    applied = pipeline["applied"]

    assert applied["overall"] == "warn"
    assert applied["summary"] == (
        "WARN (1 agents warned). 1 total issues. "
        f"{gs.found_sentence(3)} Deep: 3 verified, 1 refuted, 0 unverified."
    )


def test_pipeline_a_verdict_lands_on_the_issue_it_was_written_for(
    pipeline_with_panel_entry,
):
    applied = pipeline_with_panel_entry["applied"]

    verdicts = {
        issue["message"]: issue["verdict"]
        for issue in _sweep_entry_of(applied)["issues"]
    }
    assert verdicts == {
        "panel guard missing": "CONFIRMED",
        "guard dropped": "REFUTED",
        "lock scope shrank": "PLAUSIBLE",
    }


def test_pipeline_only_sweep_issues_carry_the_sweep_label_beside_a_panel_entry(
    pipeline_with_panel_entry,
):
    folded = pipeline_with_panel_entry["folded"]

    sources = {
        issue["message"]: issue.get("source")
        for issue in _sweep_entry_of(folded)["issues"]
    }
    assert sources == {
        "panel guard missing": None,
        "guard dropped": "gap-sweep",
        "lock scope shrank": "gap-sweep",
    }


def test_pipeline_beside_a_panel_entry_totals_and_summary_follow_the_verdicts(
    pipeline_with_panel_entry,
):
    applied = pipeline_with_panel_entry["applied"]

    assert applied["totals"] == {"errors": 1, "warnings": 1, "suggestions": 0}
    assert applied["overall"] == "fail"
    assert applied["summary"] == (
        "FAIL (1 agents failed). 1 total issues. "
        f"{gs.found_sentence(2)} Deep: 3 verified, 1 refuted, 0 unverified."
    )


def _panel_with_correctness_issue() -> dict:
    panel = _panel_aggregate()
    panel["agents"] = [
        _agent("correctness-review", _issue("a.py", 40, "warning", "unchecked value"))
    ]
    return panel


def test_fold_dedupe_drops_a_sweep_issue_repeating_a_panel_finding_at_any_line(
    tmp_path, capsys
):
    # Far from the panel issue, so only the shared signature can drop it.
    repeat = _issue("a.py", 200, "warning", "unchecked value")

    folded = _fold(tmp_path, capsys, _panel_with_correctness_issue(), _reply(repeat))

    assert folded["gapSweep"] == {"status": "empty", "findings": 0, "dropped": 1}


def test_fold_dedupe_matches_a_panel_finding_after_the_reply_issue_loses_its_rule(
    tmp_path, capsys
):
    # The stored sweep issue has no `rule`, so it would repeat the panel finding.
    with_rule = {**_issue("a.py", 200, "warning", "unchecked value"), "rule": "x"}

    folded = _fold(tmp_path, capsys, _panel_with_correctness_issue(), _reply(with_rule))

    assert folded["gapSweep"]["status"] == "empty"


def test_fold_dedupe_keeps_a_sweep_issue_with_the_message_of_a_panel_finding_in_another_file(
    tmp_path, capsys
):
    other_file = _issue("b.py", 200, "warning", "unchecked value")

    folded = _fold(
        tmp_path, capsys, _panel_with_correctness_issue(), _reply(other_file)
    )

    assert folded["gapSweep"]["findings"] == 1


def test_fold_ok_keeps_only_the_lens_contract_fields_of_a_reply_issue(tmp_path, capsys):
    issue = {
        **_issue("z.py", 10, "warning", "w"),
        "confidence": "high",
        "suggestedFix": "guard it",
        "category": "off-by-one",
        "agent": "security-review",
        "agentName": "security-review",
        "verdict": "CONFIRMED",
        "note": "extra",
    }

    folded = _fold(tmp_path, capsys, _panel_aggregate(), _reply(issue))

    assert _sweep_entry_of(folded)["issues"] == [
        {
            **_issue("z.py", 10, "warning", "w"),
            "confidence": "high",
            "suggestedFix": "guard it",
            "category": "off-by-one",
            "source": "gap-sweep",
        }
    ]


@pytest.mark.parametrize(
    "wrap",
    [
        lambda reply: f"```json\n{reply}\n```",
        lambda reply: f"Here is my sweep.\n{reply}\nThat is all.",
    ],
    ids=["fenced-json", "leading-prose"],
)
def test_fold_ok_accepts_a_reply_wrapped_in_a_fence_or_prose(tmp_path, capsys, wrap):
    reply = wrap(_reply(_issue("z.py", 10, "warning", "w")))

    folded = _fold(tmp_path, capsys, _panel_aggregate(), reply)

    assert folded["gapSweep"] == {"status": "ok", "findings": 1, "dropped": 0}


def test_fold_ok_adds_totals_and_top_findings_to_a_minimal_panel(tmp_path, capsys):
    panel = {"overall": "pass", "agents": []}

    folded = _fold(tmp_path, capsys, panel, _reply(_issue("z.py", 10, "warning", "w")))

    assert folded["totals"] == {"warnings": 1}
    assert [(t["file"], t["line"]) for t in folded["topFindings"]] == [("z.py", 10)]
    assert folded["overall"] == "warn"
    assert folded["summary"] == gs.found_sentence(1)


def test_fold_ok_keeps_a_sweep_issue_after_a_panel_issue_with_no_location(
    tmp_path, capsys
):
    panel = _panel_aggregate()
    panel["agents"] = [_agent("naming-review", {"severity": "warning", "message": "m"})]

    folded = _fold(tmp_path, capsys, panel, _reply(_issue("z.py", 10, "warning", "w")))

    assert folded["gapSweep"] == {"status": "ok", "findings": 1, "dropped": 0}


@pytest.mark.parametrize("bad_issues", [None, "none", {"a": 1}], ids=repr)
def test_fold_ok_replaces_a_non_list_issues_value_of_the_correctness_entry(
    tmp_path, capsys, bad_issues
):
    panel = _panel_aggregate()
    panel["agents"] = [{"agentName": "correctness-review", "status": "pass"}]
    panel["agents"][0]["issues"] = bad_issues

    folded = _fold(tmp_path, capsys, panel, _reply(_issue("z.py", 10, "error", "e")))

    entry = _sweep_entry_of(folded)
    assert _locations(entry["issues"]) == [("z.py", 10)]
    assert entry["status"] == "fail"


@pytest.mark.parametrize(
    "reply", [None, _reply(), _reply(_issue("a.py", 41, "warning", "near the panel"))]
)
def test_fold_without_findings_removes_a_lens_supplied_source_and_verdict(
    tmp_path, capsys, reply
):
    spoofed = _issue(
        "a.py", 40, "warning", "unchecked value", source="gap-sweep", verdict="REFUTED"
    )
    panel = _panel_aggregate()
    panel["agents"] = [_agent("naming-review", spoofed)]
    panel["topFindings"][0]["source"] = "gap-sweep"
    panel["topFindings"][0]["verdict"] = "REFUTED"

    folded = _fold(tmp_path, capsys, panel, reply)

    assert folded["gapSweep"]["status"] in ("empty", "failed")
    panel_issue = folded["agents"][0]["issues"][0]
    assert "source" not in panel_issue
    assert "verdict" not in panel_issue
    assert "source" not in folded["topFindings"][0]
    assert "verdict" not in folded["topFindings"][0]


def test_fold_ok_removes_a_lens_supplied_source_and_verdict_from_panel_issues(
    tmp_path, capsys
):
    spoofed = _issue(
        "a.py", 40, "warning", "unchecked value", source="gap-sweep", verdict="REFUTED"
    )
    panel = _panel_aggregate()
    panel["agents"] = [_agent("naming-review", spoofed)]
    panel["topFindings"][0]["source"] = "gap-sweep"

    folded = _fold(tmp_path, capsys, panel, _reply(_issue("z.py", 10, "warning", "w")))

    panel_issue = folded["agents"][0]["issues"][0]
    assert "source" not in panel_issue
    assert "verdict" not in panel_issue
    assert "source" not in folded["topFindings"][0]
    assert _sweep_entry_of(folded)["issues"][0]["source"] == "gap-sweep"
