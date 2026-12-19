"""Tests for hooks/tier_dispatch_recorder.py.

Each test writes a subagent transcript, runs the hook as a subprocess with a
SubagentStop payload, and reads back the `model-tiers.jsonl` recorder row.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

_HOOKS_DIR = Path(__file__).resolve().parents[2] / "hooks"
if str(_HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_DIR))
_TESTS_LIB = Path(__file__).resolve().parents[1] / "lib"
if str(_TESTS_LIB) not in sys.path:
    sys.path.insert(0, str(_TESTS_LIB))

import tier_dispatch_recorder as recorder  # type: ignore[import-not-found]
from hermetic import hermetic_git_env  # type: ignore[import-not-found]

_HOOK_PY = Path(__file__).resolve().parents[2] / "hooks" / "tier_dispatch_recorder.py"
_KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"
_LOG_REL = Path(".claude") / "metrics" / "model-tiers.jsonl"
_KEY = "run-1:software-engineer:1"


def _user_row(text: str) -> dict:
    return {"type": "user", "message": {"role": "user", "content": text}}


def _dispatch_row(key: str | None = _KEY) -> dict:
    marker = f"\n{recorder.TIER_KEY_MARKER_PREFIX}{key}\n" if key else ""
    return _user_row(f"Implement step 1.{marker}")


def _assistant(*blocks: dict) -> dict:
    return {
        "type": "assistant",
        "message": {"role": "assistant", "content": list(blocks)},
    }


def _tool_use(call_id: str, name: str, tool_input) -> dict:
    return {"type": "tool_use", "id": call_id, "name": name, "input": tool_input}


def _result(call_id: str, is_error: bool = False) -> dict:
    return {
        "type": "user",
        "message": {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": call_id,
                    "is_error": is_error,
                    "content": "x",
                }
            ],
        },
    }


def _edit(call_id: str, path: str) -> dict:
    return _assistant(_tool_use(call_id, "Edit", {"file_path": path}))


def _read(call_id: str) -> dict:
    return _assistant(_tool_use(call_id, "Read", {"file_path": "/r"}))


def _run(tmp_path: Path, rows: list[dict], raw_tail: str = "") -> dict | None:
    transcript = tmp_path / "subagents" / "agent-1.jsonl"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    transcript.write_text(
        "".join(json.dumps(r) + "\n" for r in rows) + raw_tail, encoding="utf-8"
    )
    return _invoke(tmp_path, str(transcript))


def _invoke(
    tmp_path: Path,
    transcript_path: str,
    *,
    cwd: Path | None = None,
    agent_id: str | None = None,
) -> dict | None:
    payload = {
        "transcript_path": transcript_path,
        "cwd": str(cwd or tmp_path),
        "session_id": "s",
    }
    if agent_id is not None:
        payload["agent_id"] = agent_id
    proc = subprocess.run(
        [sys.executable, str(_HOOK_PY)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    log = tmp_path / _LOG_REL
    if not log.exists():
        return None
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    return json.loads(lines[0])


def test_failed_and_malformed_calls_are_counted(tmp_path):
    rows = [
        _dispatch_row(),
        _assistant(_tool_use("a", "Bash", {"command": "x"})),
        _result("a", is_error=True),
        _assistant(_tool_use("b", "Bash", {"command": "y"})),
        _result("b", is_error=True),
        _assistant(_tool_use("c", "Bash", "not-an-object")),
        _assistant(_tool_use("d", "Bash", {"command": "ok"})),
        _result("d"),
    ]
    assert _run(tmp_path, rows)["failed_calls"] == 3


def test_a_malformed_call_that_also_errors_counts_once(tmp_path):
    rows = [
        _dispatch_row(),
        _assistant(_tool_use("a", "Bash", None)),
        _result("a", is_error=True),
    ]
    assert _run(tmp_path, rows)["failed_calls"] == 1


def test_edits_are_counted_per_file(tmp_path):
    rows = [_dispatch_row()]
    rows += [_edit(f"e{i}", "/src/a.py") for i in range(3)]
    rows.append(_edit("e9", "/src/b.py"))
    assert _run(tmp_path, rows)["edits_by_file"] == {"/src/a.py": 3, "/src/b.py": 1}


def test_turns_without_an_edit_are_counted(tmp_path):
    rows = [_dispatch_row()] + [_read(f"r{i}") for i in range(3)]
    assert _run(tmp_path, rows)["no_change_turns"] == 3


def test_a_turn_with_an_edit_is_not_a_no_change_turn(tmp_path):
    rows = [_dispatch_row(), _read("r"), _edit("e", "/src/a.py")]
    assert _run(tmp_path, rows)["no_change_turns"] == 1


def test_record_has_exactly_the_count_keys(tmp_path):
    record = _run(tmp_path, [_dispatch_row(), _read("r")])
    assert set(record) == {
        "dispatch_key",
        "failed_calls",
        "edits_by_file",
        "no_change_turns",
    }
    assert record["dispatch_key"] == _KEY


def test_read_only_transcript_records_no_failures_and_no_edits(tmp_path):
    record = _run(tmp_path, [_dispatch_row(), _read("r1"), _read("r2")])
    assert record == {
        "dispatch_key": _KEY,
        "failed_calls": 0,
        "edits_by_file": {},
        "no_change_turns": 2,
    }


def test_missing_transcript_writes_nothing_and_exits_zero(tmp_path):
    assert _invoke(tmp_path, str(tmp_path / "absent.jsonl")) is None


def test_truncated_last_line_counts_only_readable_lines(tmp_path):
    rows = [_dispatch_row(), _edit("e", "/src/a.py")]
    record = _run(tmp_path, rows, raw_tail='{"type": "assistant", "mess')
    assert record["edits_by_file"] == {"/src/a.py": 1}


def test_dispatch_without_a_key_marker_writes_nothing(tmp_path):
    assert _run(tmp_path, [_dispatch_row(key=None), _read("r")]) is None


_ATTACHMENT_ROW = {"type": "attachment", "attachment": {"type": "deferred_tools_delta"}}


def test_attachment_rows_before_the_dispatch_prompt_are_skipped(tmp_path):
    rows = [_ATTACHMENT_ROW, _ATTACHMENT_ROW, _dispatch_row(), _read("r1")]
    assert _run(tmp_path, rows) == {
        "dispatch_key": _KEY,
        "failed_calls": 0,
        "edits_by_file": {},
        "no_change_turns": 1,
    }


def test_a_transcript_of_only_attachment_rows_writes_nothing(tmp_path):
    assert _run(tmp_path, [_ATTACHMENT_ROW, _ATTACHMENT_ROW]) is None


def test_the_marker_line_the_protocol_documents_is_one_the_hook_reads():
    protocol = (_KNOWLEDGE_DIR / "tier-dispatch-protocol.md").read_text(
        encoding="utf-8"
    )
    documented = re.search(
        re.escape(recorder.TIER_KEY_MARKER_PREFIX) + r"<dispatch_key>", protocol
    )
    assert documented is not None
    line = documented.group(0).replace("<dispatch_key>", _KEY)

    assert recorder.dispatch_key(f"Implement step 1.\n{line}\n") == _KEY


def test_blank_key_marker_writes_nothing(tmp_path):
    assert (
        _run(tmp_path, [_user_row(f"x\n{recorder.TIER_KEY_MARKER_PREFIX}\n")]) is None
    )


@pytest.mark.parametrize(
    "key", ["not-a-key", "run-1:agent", "run-1:agent:0", "run-1:agent:x"]
)
def test_a_marker_whose_value_is_not_a_dispatch_key_writes_nothing(tmp_path, key):
    assert _run(tmp_path, [_dispatch_row(key=key), _read("r")]) is None


def test_garbage_stdin_exits_zero_and_writes_nothing(tmp_path):
    proc = subprocess.run(
        [sys.executable, str(_HOOK_PY)],
        input="not json",
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
    )
    assert proc.returncode == 0
    assert not (tmp_path / _LOG_REL).exists()


def test_every_edit_tool_counts_as_an_edit():
    rows = [
        _assistant(_tool_use("w", "Write", {"file_path": "/w"})),
        _assistant(_tool_use("m", "MultiEdit", {"file_path": "/m"})),
        _assistant(_tool_use("n", "NotebookEdit", {"notebook_path": "/n"})),
    ]
    counts = recorder.count_dispatch(rows)
    assert counts["edits_by_file"] == {"/w": 1, "/m": 1, "/n": 1}
    assert counts["no_change_turns"] == 0


def test_a_turn_with_a_read_and_an_edit_is_a_change_turn():
    rows = [
        _assistant(
            _tool_use("r", "Read", {"file_path": "/r"}),
            _tool_use("e", "Edit", {"file_path": "/e"}),
        )
    ]
    assert recorder.count_dispatch(rows)["no_change_turns"] == 0


def test_an_edit_without_a_file_path_marks_the_turn_but_records_no_file():
    counts = recorder.count_dispatch([_assistant(_tool_use("e", "Edit", {}))])
    assert counts["edits_by_file"] == {}
    assert counts["no_change_turns"] == 0


def test_a_malformed_edit_is_a_failed_call_and_a_no_change_turn():
    counts = recorder.count_dispatch([_assistant(_tool_use("e", "Edit", "bad"))])
    assert counts["failed_calls"] == 1
    assert counts["edits_by_file"] == {}
    assert counts["no_change_turns"] == 1


def test_calls_without_ids_are_each_counted():
    rows = [
        _assistant({"type": "tool_use", "name": "Bash", "input": 1}),
        _assistant({"type": "tool_use", "name": "Bash", "input": 2}),
        {
            "type": "user",
            "message": {
                "content": [{"type": "tool_result", "is_error": True, "content": "x"}]
            },
        },
    ]
    assert recorder.count_dispatch(rows)["failed_calls"] == 3


def test_rows_of_one_request_are_one_turn():
    split = {"id": "msg_1"}
    rows = [
        {"type": "assistant", "message": {**split, "content": [{"type": "text"}]}},
        {
            "type": "assistant",
            "message": {
                **split,
                "content": [_tool_use("e", "Edit", {"file_path": "/e"})],
            },
        },
    ]
    assert recorder.count_dispatch(rows)["no_change_turns"] == 0


def test_split_rows_of_a_no_edit_request_count_once():
    rows = [
        {"type": "assistant", "requestId": "req_1", "message": {"content": []}},
        {"type": "assistant", "requestId": "req_1", "message": {"content": []}},
    ]
    assert recorder.count_dispatch(rows)["no_change_turns"] == 1


def _write_transcript(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_the_row_lands_under_the_git_toplevel_when_the_payload_cwd_is_a_subdir(
    tmp_path,
):
    repo = tmp_path / "repo"
    subdir = repo / "pkg" / "inner"
    subdir.mkdir(parents=True)
    subprocess.run(
        ["git", "init", "-q"],
        cwd=repo,
        env=hermetic_git_env(home=tmp_path),
        check=True,
        capture_output=True,
    )
    transcript = tmp_path / "agent.jsonl"
    _write_transcript(transcript, [_dispatch_row(), _read("r")])

    _invoke(repo, str(transcript), cwd=subdir)

    assert (repo / _LOG_REL).is_file()
    assert not (subdir / _LOG_REL).exists()


def test_a_cwd_outside_any_repo_falls_back_to_the_cwd(tmp_path):
    transcript = tmp_path / "agent.jsonl"
    _write_transcript(transcript, [_dispatch_row(), _read("r")])
    assert _invoke(tmp_path, str(transcript))["dispatch_key"] == _KEY


def test_the_real_subagent_stop_shape_finds_the_subagent_transcript(tmp_path):
    parent = tmp_path / "session-1.jsonl"
    _write_transcript(parent, [_user_row("parent turn")])
    child = tmp_path / "session-1" / "subagents" / "agent-abc123.jsonl"
    _write_transcript(child, [_dispatch_row(), _edit("e", "/src/a.py")])

    record = _invoke(tmp_path, str(parent), agent_id="abc123")

    assert record["dispatch_key"] == _KEY
    assert record["edits_by_file"] == {"/src/a.py": 1}


def test_a_transcript_with_no_marker_is_not_loaded_in_full(tmp_path, monkeypatch):
    transcript = tmp_path / "agent.jsonl"
    _write_transcript(transcript, [_dispatch_row(key=None), _read("r")])

    def fail_on_full_load(path):
        raise AssertionError("the whole transcript was loaded")

    monkeypatch.setattr(
        recorder.subagent_transcript, "read_transcript_records", fail_on_full_load
    )
    recorder.record_dispatch({"transcript_path": str(transcript), "cwd": str(tmp_path)})
    assert not (tmp_path / _LOG_REL).exists()
