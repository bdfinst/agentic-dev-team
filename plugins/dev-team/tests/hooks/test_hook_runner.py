"""Tests for hooks/lib/hook_runner.py.

Each test runs a tiny stand-in hook as a subprocess, once through `guarded`
and once bare, and compares what the process did. The stand-in is the only
fake: the runner, the event library, and the lock helpers are the real ones.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_LIB_DIR = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
_TESTS_LIB = _REPO_ROOT / "plugins" / "dev-team" / "tests" / "lib"
for _p in (_LIB_DIR, _TESTS_LIB):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from jsonl import read_jsonl  # type: ignore[import-not-found]

_HOOK = "demo_hook"

# The stand-in hook. `MODE` picks its behavior; `RUNNER` picks whether it
# runs through `guarded`. `echo` and `text` print what it read from stdin.
_DRIVER = textwrap.dedent(
    """
    import os, sys
    sys.path.insert(0, {lib!r})
    if os.environ.get("BLOCK_EVENT_LIBRARY") == "1":
        sys.modules["boundary_events"] = None  # import now raises ImportError
    import hook_runner

    class {custom_name}(Exception):
        pass

    def main():
        mode = os.environ["MODE"]
        if mode == "text":
            sys.stdout.write(repr(sys.stdin.read()))
            return 0
        data = sys.stdin.buffer.read()
        if mode == "crash":
            print("partial output")
            1 / 0
        if mode == "custom":
            raise {custom_name}("secret detail")
        if mode == "shadow":
            class ValueError(Exception):
                pass
            raise ValueError("secret detail")
        if mode == "subclass":
            class Sub(KeyError):
                pass
            raise Sub("secret detail")
        if mode == "block":
            sys.stderr.write("blocked\\n")
            sys.exit(2)
        if mode == "echo":
            sys.stdout.write(repr(data))
        if mode == "queue":
            hook_runner.queue_fail_open(os.environ["QUEUED"])
        return 0

    if os.environ["RUNNER"] == "1":
        on_error = 0 if os.environ.get("ON_ERROR") == "1" else None
        sys.exit(hook_runner.guarded(main, {hook!r}, on_error=on_error))
    sys.exit(main())
    """
)

_CUSTOM_NAME = "ValueErrorUsers_bryan_secret_file_py"


def _run(tmp_path: Path, mode: str, stdin: bytes, *, runner: bool, **env: str):
    driver = tmp_path / "driver.py"
    driver.write_text(
        _DRIVER.format(lib=str(_LIB_DIR), hook=_HOOK, custom_name=_CUSTOM_NAME)
    )
    full_env = {**os.environ, "MODE": mode, "RUNNER": "1" if runner else "0", **env}
    return subprocess.run(
        [sys.executable, str(driver)],
        input=stdin,
        capture_output=True,
        check=False,
        cwd=tmp_path,
        env=full_env,
        timeout=60,
    )


def _events(project: Path) -> list[dict]:
    log = project / ".claude" / "metrics" / "boundary-events.jsonl"
    return read_jsonl(log) if log.exists() else []


def _payload(project: Path, tool: str = "Write", session: str = "sess-1") -> bytes:
    return json.dumps(
        {"tool_name": tool, "session_id": session, "cwd": str(project)}
    ).encode()


def _final_line(stderr: bytes) -> bytes:
    return stderr.strip().splitlines()[-1]


def _final_line_or_empty(stderr: bytes) -> bytes:
    return _final_line(stderr) if stderr.strip() else b""


def test_crash_is_recorded_and_the_run_is_unchanged(tmp_path: Path) -> None:
    stdin = _payload(tmp_path)
    bare = _run(tmp_path, "crash", stdin, runner=False)
    assert _events(tmp_path) == []

    wrapped = _run(tmp_path, "crash", stdin, runner=True)

    assert wrapped.returncode == bare.returncode == 1
    assert wrapped.stdout == bare.stdout
    assert _final_line(wrapped.stderr) == _final_line(bare.stderr)
    (event,) = _events(tmp_path)
    assert (
        event["hook"],
        event["tool"],
        event["session_id"],
        event["decision"],
        event["matched_rule"],
    ) == (_HOOK, "Write", "sess-1", "fail-open", "ZeroDivisionError")


_NOT_UTF8 = b'{"tool_name": "Bash", "x": "\xff\xfe"}\r\n'


@pytest.mark.parametrize("mode", ["echo", "text"])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8:surrogateescape"])
@pytest.mark.parametrize(
    "stdin",
    [b"", b'{"tool_name": "Bash"}\n', b"not json\r\n", _NOT_UTF8],
    ids=["empty", "json", "crlf-text", "not-utf8"],
)
def test_hook_receives_the_same_input_as_without_the_runner(
    tmp_path: Path, mode: str, encoding: str, stdin: bytes
) -> None:
    env = {"PYTHONIOENCODING": encoding}
    bare = _run(tmp_path, mode, stdin, runner=False, **env)
    wrapped = _run(tmp_path, mode, stdin, runner=True, **env)

    assert (
        wrapped.returncode,
        wrapped.stdout,
        _final_line_or_empty(wrapped.stderr),
    ) == (
        bare.returncode,
        bare.stdout,
        _final_line_or_empty(bare.stderr),
    )
    # A strict text read of invalid UTF-8 crashes with and without the runner;
    # that crash is the only run here that may record.
    assert len(_events(tmp_path)) == (1 if bare.returncode else 0)


@pytest.mark.parametrize("mode", ["custom", "shadow"])
def test_exception_class_that_is_not_a_builtin_is_recorded_as_other(
    tmp_path: Path, mode: str
) -> None:
    result = _run(tmp_path, mode, _payload(tmp_path), runner=True)

    assert result.returncode == 1
    (event,) = _events(tmp_path)
    assert event["matched_rule"] == "other"
    log = (tmp_path / ".claude" / "metrics" / "boundary-events.jsonl").read_text()
    assert "secret" not in log and "bryan" not in log


def test_builtin_subclass_is_recorded_as_other(tmp_path: Path) -> None:
    result = _run(tmp_path, "subclass", _payload(tmp_path), runner=True)

    assert result.returncode == 1
    assert [e["matched_rule"] for e in _events(tmp_path)] == ["other"]


def _break_unwritable_metrics_dir(project: Path) -> dict[str, str]:
    metrics = project / ".claude" / "metrics"
    metrics.mkdir(parents=True)
    metrics.chmod(0o500)
    return {}


def _break_lock_file(project: Path) -> dict[str, str]:
    metrics = project / ".claude" / "metrics"
    metrics.mkdir(parents=True)
    # A directory cannot be opened as a lock file.
    (metrics / "boundary-events.jsonl.lock").mkdir()
    return {}


def _break_event_library(project: Path) -> dict[str, str]:
    return {"BLOCK_EVENT_LIBRARY": "1"}


@pytest.mark.skipif(
    os.name == "nt" or os.geteuid() == 0, reason="needs POSIX permissions as non-root"
)
@pytest.mark.parametrize(
    ("break_recording", "still_recorded"),
    [
        (_break_unwritable_metrics_dir, False),
        # The lock is advisory: without it the append still happens.
        (_break_lock_file, True),
        (_break_event_library, False),
    ],
    ids=[
        "unwritable-metrics-dir",
        "unopenable-lock-file",
        "event-library-import-fails",
    ],
)
def test_recording_problem_changes_no_output_or_exit_code(
    tmp_path: Path, break_recording, still_recorded: bool
) -> None:
    ok_project, bad_project = tmp_path / "ok", tmp_path / "bad"
    ok_project.mkdir()
    bad_project.mkdir()
    env = break_recording(bad_project)

    try:
        baseline = _run(tmp_path, "crash", _payload(ok_project), runner=True)
        problem = _run(tmp_path, "crash", _payload(bad_project), runner=True, **env)
    finally:
        with contextlib.suppress(FileNotFoundError):
            (bad_project / ".claude" / "metrics").chmod(0o700)

    assert len(_events(ok_project)) == 1
    assert len(_events(bad_project)) == (1 if still_recorded else 0)
    assert (problem.returncode, problem.stdout, problem.stderr) == (
        baseline.returncode,
        baseline.stdout,
        baseline.stderr,
    )


@pytest.mark.parametrize(
    ("mode", "exit_code"), [("echo", 0), ("block", 2)], ids=["allow", "block"]
)
def test_deliberate_allow_or_block_records_nothing(
    tmp_path: Path, mode: str, exit_code: int
) -> None:
    bare = _run(tmp_path, mode, _payload(tmp_path), runner=False)
    wrapped = _run(tmp_path, mode, _payload(tmp_path), runner=True)

    assert wrapped.returncode == bare.returncode == exit_code
    assert (wrapped.stdout, wrapped.stderr) == (bare.stdout, bare.stderr)
    assert _events(tmp_path) == []


@pytest.mark.parametrize(
    "stdin",
    [b"", b"not json", b"[1, 2]", _NOT_UTF8],
    ids=["empty", "text", "list", "bytes"],
)
def test_unreadable_input_records_tool_unknown_in_the_process_directory(
    tmp_path: Path, stdin: bytes
) -> None:
    result = _run(tmp_path, "crash", stdin, runner=True)

    assert result.returncode == 1
    (event,) = _events(tmp_path)  # tmp_path is the process directory
    assert event["tool"] == "unknown"
    assert "session_id" not in event


def test_on_error_is_returned_instead_of_raising_and_still_records(
    tmp_path: Path,
) -> None:
    result = _run(tmp_path, "crash", _payload(tmp_path), runner=True, ON_ERROR="1")

    assert result.returncode == 0
    assert result.stderr == b""
    assert [e["matched_rule"] for e in _events(tmp_path)] == ["ZeroDivisionError"]


def test_queued_rule_id_is_recorded_with_the_payload_context(tmp_path: Path) -> None:
    result = _run(
        tmp_path,
        "queue",
        _payload(tmp_path, "Bash", "sess-9"),
        runner=True,
        QUEUED="gate-state-unreadable",
    )

    assert result.returncode == 0
    (event,) = _events(tmp_path)
    assert (
        event["hook"],
        event["tool"],
        event["session_id"],
        event["matched_rule"],
    ) == (
        _HOOK,
        "Bash",
        "sess-9",
        "gate-state-unreadable",
    )


@pytest.mark.parametrize(
    "queued", ["/Users/bryan/secret.py", "ls -la", "Has Spaces", ""]
)
def test_queued_rule_id_that_is_not_a_plain_token_is_recorded_as_other(
    tmp_path: Path, queued: str
) -> None:
    _run(tmp_path, "queue", _payload(tmp_path), runner=True, QUEUED=queued)

    assert [e["matched_rule"] for e in _events(tmp_path)] == ["other"]


def test_payload_fields_that_are_not_names_are_not_recorded(tmp_path: Path) -> None:
    payload = json.dumps(
        {
            "tool_name": "rm -rf /Users/bryan/secret",
            "session_id": "/Users/bryan/secret.py",
            "cwd": str(tmp_path),
        }
    ).encode()

    _run(tmp_path, "crash", payload, runner=True)

    (event,) = _events(tmp_path)
    assert event["tool"] == "unknown"
    assert "session_id" not in event


def test_event_name_stands_in_when_the_payload_has_no_tool(tmp_path: Path) -> None:
    payload = json.dumps(
        {"hook_event_name": "UserPromptSubmit", "cwd": str(tmp_path)}
    ).encode()

    _run(tmp_path, "crash", payload, runner=True)

    assert [e["tool"] for e in _events(tmp_path)] == ["UserPromptSubmit"]


def test_lock_notice_is_suppressed_only_inside_the_quiet_block(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import atomic_state  # type: ignore[import-not-found]

    state = tmp_path / "state.json"
    (
        tmp_path / "state.json.lock"
    ).mkdir()  # a directory cannot be opened as a lock file

    with atomic_state.quiet_lock_notices(), atomic_state.locked_state(state):
        pass
    assert capsys.readouterr().err == ""

    with atomic_state.locked_state(state):
        pass
    assert "proceeding WITHOUT lock" in capsys.readouterr().err


def test_quiet_lock_notices_does_not_weaken_strict_mode(tmp_path: Path) -> None:
    import atomic_state  # type: ignore[import-not-found]

    state = tmp_path / "state.json"
    (tmp_path / "state.json.lock").mkdir()

    with (
        pytest.raises(atomic_state.LockAcquisitionError),
        atomic_state.quiet_lock_notices(),
        atomic_state.locked_state(state, strict=True),
    ):
        pass


def test_schema_and_event_library_document_the_fail_open_decision() -> None:
    import boundary_events  # type: ignore[import-not-found]

    schema = (
        _REPO_ROOT / "plugins" / "dev-team" / "knowledge" / "telemetry-schema.md"
    ).read_text()
    for text in (schema, boundary_events.emit_boundary_event.__doc__):
        assert "fail-open" in text
        assert "exception class name" in text
