"""Tests for skills/code-review/scripts/gap_sweep.py.

`main(argv)` is exercised in-process against aggregates written to `tmp_path`;
one subprocess test covers the CLI entry path.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_SCRIPTS_DIR = (
    _REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "scripts"
)
sys.path.insert(0, str(_SCRIPTS_DIR))

import gap_sweep as gs

_SCRIPT = _SCRIPTS_DIR / "gap_sweep.py"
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


def _write_aggregate(tmp_path, agents: list[dict], name: str = "aggregate.json"):
    path = tmp_path / name
    path.write_text(json.dumps({"agents": agents}), encoding="utf-8")
    return str(path)


def _prompt(tmp_path, agents: list[dict], capsys, *extra: str) -> str:
    path = _write_aggregate(tmp_path, agents)
    assert gs.main(["prompt", "--aggregate", path, *extra]) == 0
    return capsys.readouterr().out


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

    for pattern in gs.MISS_PATTERNS:
        assert pattern in out
    assert f"at most {gs.MAX_SWEEP_FINDINGS}" in out


def test_prompt_marks_an_empty_findings_list_with_none(tmp_path, capsys):
    out = _prompt(tmp_path, [_agent("correctness-review")], capsys)

    heading_at = out.index(gs.REPORTED_HEADING)
    assert out[heading_at:].splitlines()[2] == gs.NO_FINDINGS_MARKER


def test_prompt_adds_a_non_empty_focus_file_verbatim_after_the_findings(
    tmp_path, capsys
):
    focus = tmp_path / "focus-prompt.txt"
    focus.write_text(FOCUS_TEXT, encoding="utf-8")

    out = _prompt(tmp_path, _panel_agents(), capsys, "--focus-prompt", str(focus))

    assert FOCUS_TEXT in out
    assert out.index("c.py:7") < out.index(FOCUS_TEXT)


def test_prompt_omits_the_focus_text_when_the_focus_file_is_empty(tmp_path, capsys):
    focus = tmp_path / "focus-prompt.txt"
    focus.write_text("  \n", encoding="utf-8")

    with_empty = _prompt(
        tmp_path, _panel_agents(), capsys, "--focus-prompt", str(focus)
    )
    without_flag = _prompt(tmp_path, _panel_agents(), capsys)

    assert with_empty == without_flag


def test_prompt_marks_a_missing_file_or_line_with_a_placeholder(tmp_path, capsys):
    agents = [_agent("correctness-review", {"severity": "warning", "message": "x"})]

    out = _prompt(tmp_path, agents, capsys)

    assert f"{gs._MISSING}:{gs._MISSING} [warning] x" in out.splitlines()


def test_prompt_cli_prints_the_prompt_for_a_valid_aggregate(tmp_path):
    path = _write_aggregate(tmp_path, _panel_agents())

    result = subprocess.run(
        [sys.executable, str(_SCRIPT), "prompt", "--aggregate", path],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert result.stdout == gs.build_prompt({"agents": _panel_agents()})


@pytest.mark.parametrize(
    "content",
    ["not json", json.dumps([1, 2]), json.dumps({"agents": "nope"}), json.dumps({})],
    ids=["not-json", "not-an-object", "agents-not-a-list", "no-agents"],
)
def test_bad_input_prompt_refuses_an_untrusted_aggregate(tmp_path, capsys, content):
    path = tmp_path / "aggregate.json"
    path.write_text(content, encoding="utf-8")

    assert gs.main(["prompt", "--aggregate", str(path)]) == EXIT_BAD_INPUT
    assert capsys.readouterr().out == ""


def test_bad_input_prompt_refuses_a_missing_aggregate_file(tmp_path, capsys):
    missing = str(tmp_path / "absent.json")

    assert gs.main(["prompt", "--aggregate", missing]) == EXIT_BAD_INPUT
    assert capsys.readouterr().out == ""


def test_bad_input_prompt_refuses_an_unreadable_focus_file(tmp_path, capsys):
    path = _write_aggregate(tmp_path, _panel_agents())
    missing = str(tmp_path / "absent.txt")

    code = gs.main(["prompt", "--aggregate", path, "--focus-prompt", missing])

    assert code == EXIT_BAD_INPUT
    assert capsys.readouterr().out == ""


def test_bad_input_prompt_refuses_a_missing_aggregate_argument(capsys):
    with pytest.raises(SystemExit) as exit_info:
        gs.main(["prompt"])

    assert exit_info.value.code == EXIT_BAD_INPUT
    assert capsys.readouterr().out == ""
