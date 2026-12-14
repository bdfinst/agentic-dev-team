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
# runs through `guarded`. `echo`, `text`, `readline`, and `json` print what it
# read from stdin, each by a different read path. `STDIN_STATE` replaces or
# closes `sys.stdin` before the hook starts.
_DRIVER = textwrap.dedent(
    """
    import json, os, sys
    sys.path.insert(0, {lib!r})
    if os.environ.get("BLOCK_EVENT_LIBRARY") == "1":
        sys.modules["boundary_events"] = None  # import now raises ImportError
    if os.environ.get("BLOCK_STDIN_JSON") == "1":
        sys.modules["stdin_json"] = None
    import hook_runner

    class {custom_name}(Exception):
        pass

    def main():
        mode = os.environ["MODE"]
        if mode == "text":
            sys.stdout.write(repr(sys.stdin.read()))
            return 0
        if mode == "readline":
            sys.stdout.write(repr(sys.stdin.readline()))
            return 0
        if mode == "json":
            sys.stdout.write(repr(json.load(sys.stdin)))
            return 0
        if mode == "echo":
            sys.stdout.write(repr(sys.stdin.buffer.read()))
            return 0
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
        if mode == "interrupt":
            raise KeyboardInterrupt
        if mode.startswith("queue"):
            hook_runner.queue_fail_open(os.environ["QUEUED"])
            if mode == "queue_crash":
                1 / 0
            if mode == "queue_exit0":
                sys.exit(0)
            if mode == "queue_exit2":
                sys.exit(2)
        return 0

    if os.environ.get("STDIN_STATE") == "none":
        sys.stdin = None
    elif os.environ.get("STDIN_STATE") == "closed":
        sys.stdin.close()

    if os.environ["RUNNER"] == "1":
        on_error = 0 if os.environ.get("ON_ERROR") == "1" else None
        sys.exit(hook_runner.guarded(main, {hook!r}, on_error=on_error))
    sys.exit(main())
    """
)

_CUSTOM_NAME = "ValueErrorLeakyCustomClassName"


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


def _log_path(project: Path) -> Path:
    return project / ".claude" / "metrics" / "boundary-events.jsonl"


def _events(project: Path) -> list[dict]:
    log = _log_path(project)
    return read_jsonl(log) if log.exists() else []


def _log_text(project: Path) -> str:
    log = _log_path(project)
    return log.read_text() if log.exists() else ""


# Every event the runner writes has these keys; `session_id` is added when the
# payload carries a usable one.
_EVENT_KEYS = {"ts", "hook", "tool", "decision", "matched_rule", "plugin_version"}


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
    assert wrapped.stdout == bare.stdout == b"partial output\n"
    assert _final_line(wrapped.stderr) == _final_line(bare.stderr)
    assert _final_line(wrapped.stderr) == b"ZeroDivisionError: division by zero"
    (event,) = _events(tmp_path)
    assert set(event) == _EVENT_KEYS | {"session_id"}
    assert (
        event["hook"],
        event["tool"],
        event["session_id"],
        event["decision"],
        event["matched_rule"],
    ) == (_HOOK, "Write", "sess-1", "fail-open", "ZeroDivisionError")


_NOT_UTF8 = b'{"tool_name": "Bash", "x": "\xff\xfe"}\r\n'

_READ_MODES = ["echo", "text", "readline", "json"]

# What each read path must hand the hook, byte for byte, through the runner.
_PASSTHROUGH = [
    ("echo", b'{"tool_name": "Bash"}\n', repr(b'{"tool_name": "Bash"}\n')),
    ("text", b"one\ntwo\n", repr("one\ntwo\n")),
    ("readline", b"first\nsecond\n", repr("first\n")),
    ("json", b'{"a": [1, 2]}', repr({"a": [1, 2]})),
]


@pytest.mark.parametrize(
    ("mode", "stdin", "expected"), _PASSTHROUGH, ids=[p[0] for p in _PASSTHROUGH]
)
def test_hook_reads_exactly_what_was_sent_through_every_read_path(
    tmp_path: Path, mode: str, stdin: bytes, expected: str
) -> None:
    result = _run(tmp_path, mode, stdin, runner=True)

    assert (result.returncode, result.stdout, result.stderr) == (
        0,
        expected.encode(),
        b"",
    )
    assert _events(tmp_path) == []


@pytest.mark.parametrize("mode", _READ_MODES)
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
    assert "secret detail" not in _log_text(tmp_path)
    assert _CUSTOM_NAME not in _log_text(tmp_path)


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


def _break_stdin_json_library(project: Path) -> dict[str, str]:
    return {"BLOCK_STDIN_JSON": "1"}


def _break_legacy_log_migration(project: Path) -> dict[str, str]:
    # An untracked legacy log that the event library tries to move into
    # `.claude/metrics/`, which it cannot write: the library prints a
    # "failed to migrate" line for that.
    legacy = project / "metrics"
    legacy.mkdir()
    (legacy / "boundary-events.jsonl").write_text("{}\n")
    claude = project / ".claude"
    claude.mkdir()
    claude.chmod(0o500)
    return {}


def _restore_permissions(project: Path) -> None:
    for directory in (project / ".claude", project / ".claude" / "metrics"):
        with contextlib.suppress(FileNotFoundError):
            directory.chmod(0o700)


_NEEDS_POSIX_NON_ROOT = pytest.mark.skipif(
    os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs POSIX permissions as non-root",
)

# The runner's three recording paths: a crash, a crash that returns `on_error`,
# and a rule ID queued by an inner catch.
_FAILURE_MODES = [
    pytest.param("crash", {}, id="crash"),
    pytest.param("crash", {"ON_ERROR": "1"}, id="crash-on-error"),
    pytest.param("queue", {"QUEUED": "gate-state-unreadable"}, id="queue"),
]


# (mode, on_error) -> (exit code, stdout, last stderr line) of the hook itself.
_EXPECTED_FAILURE_OUTPUT = {
    ("crash", False): (1, b"partial output\n", b"ZeroDivisionError: division by zero"),
    ("crash", True): (0, b"partial output\n", b""),
    ("queue", False): (0, b"", b""),
}


@pytest.mark.parametrize(("mode", "mode_env"), _FAILURE_MODES)
@pytest.mark.parametrize(
    ("break_recording", "still_recorded"),
    [
        pytest.param(
            _break_unwritable_metrics_dir,
            False,
            id="unwritable-metrics-dir",
            marks=_NEEDS_POSIX_NON_ROOT,
        ),
        # The lock is advisory: without it the append still happens.
        pytest.param(_break_lock_file, True, id="unopenable-lock-file"),
        pytest.param(_break_event_library, False, id="event-library-import-fails"),
        # The runner resolves the event's directory itself, so a hook whose own
        # stdin helper cannot be imported is still recorded.
        pytest.param(_break_stdin_json_library, True, id="stdin-helper-import-fails"),
        pytest.param(
            _break_legacy_log_migration,
            False,
            id="legacy-log-cannot-be-migrated",
            marks=_NEEDS_POSIX_NON_ROOT,
        ),
    ],
)
def test_recording_problem_changes_no_output_or_exit_code(
    tmp_path: Path,
    mode: str,
    mode_env: dict[str, str],
    break_recording,
    still_recorded: bool,
) -> None:
    ok_project, bad_project = tmp_path / "ok", tmp_path / "bad"
    ok_project.mkdir()
    bad_project.mkdir()
    env = {**mode_env, **break_recording(bad_project)}

    try:
        baseline = _run(tmp_path, mode, _payload(ok_project), runner=True, **mode_env)
        problem = _run(tmp_path, mode, _payload(bad_project), runner=True, **env)
    finally:
        _restore_permissions(bad_project)

    assert len(_events(ok_project)) == 1
    assert len(_events(bad_project)) == (1 if still_recorded else 0)
    # Pinned independently of the run it is compared with.
    returncode, stdout, last_line = _EXPECTED_FAILURE_OUTPUT[
        (mode, bool(mode_env.get("ON_ERROR")))
    ]
    assert problem.returncode == returncode
    assert problem.stdout == stdout
    assert _final_line_or_empty(problem.stderr) == last_line
    assert (problem.returncode, problem.stdout, problem.stderr) == (
        baseline.returncode,
        baseline.stdout,
        baseline.stderr,
    )
    if not mode_env.get("ON_ERROR"):
        # The same run with the runner off: only the traceback frames differ.
        bare = _run(tmp_path, mode, _payload(bad_project), runner=False, **mode_env)
        assert (bare.returncode, bare.stdout, _final_line_or_empty(bare.stderr)) == (
            problem.returncode,
            problem.stdout,
            _final_line_or_empty(problem.stderr),
        )


@pytest.mark.parametrize(
    ("mode", "exit_code", "stdout", "stderr"),
    [
        ("echo", 0, None, b""),
        ("block", 2, b"", b"blocked\n"),
        ("queue_exit0", 0, b"", b""),
        ("queue_exit2", 2, b"", b""),
    ],
    ids=["allow", "block", "queue-then-allow", "queue-then-block"],
)
def test_deliberate_allow_or_block_passes_through(
    tmp_path: Path, mode: str, exit_code: int, stdout: bytes | None, stderr: bytes
) -> None:
    payload = _payload(tmp_path)
    queued = {"QUEUED": "gate-state-unreadable"}
    bare = _run(tmp_path, mode, payload, runner=False, **queued)
    wrapped = _run(tmp_path, mode, payload, runner=True, **queued)

    assert wrapped.returncode == bare.returncode == exit_code
    assert (wrapped.stdout, wrapped.stderr) == (bare.stdout, bare.stderr)
    assert wrapped.stderr == stderr
    assert wrapped.stdout == (stdout if stdout is not None else repr(payload).encode())
    # An exit does not discard what an inner catch queued; a bare allow or
    # block queued nothing.
    expected = ["gate-state-unreadable"] if mode.startswith("queue") else []
    assert [e["matched_rule"] for e in _events(tmp_path)] == expected


def test_keyboard_interrupt_passes_through_unrecorded(tmp_path: Path) -> None:
    payload = _payload(tmp_path)
    bare = _run(tmp_path, "interrupt", payload, runner=False)
    wrapped = _run(tmp_path, "interrupt", payload, runner=True)

    assert wrapped.returncode == bare.returncode != 0
    assert _final_line(wrapped.stderr) == _final_line(bare.stderr)
    assert _final_line(wrapped.stderr) == b"KeyboardInterrupt"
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


@pytest.mark.parametrize("state", ["none", "closed"])
def test_missing_or_closed_stdin_records_tool_unknown_and_changes_nothing(
    tmp_path: Path, state: str
) -> None:
    bare = _run(tmp_path, "crash", b"", runner=False, STDIN_STATE=state)
    wrapped = _run(tmp_path, "crash", b"", runner=True, STDIN_STATE=state)

    assert wrapped.returncode == bare.returncode == 1
    assert wrapped.stdout == bare.stdout == b"partial output\n"
    assert _final_line(wrapped.stderr) == _final_line(bare.stderr)
    (event,) = _events(tmp_path)
    assert event["tool"] == "unknown"
    assert "session_id" not in event
    assert set(event) == _EVENT_KEYS


def test_on_error_is_returned_instead_of_raising_and_still_records(
    tmp_path: Path,
) -> None:
    result = _run(tmp_path, "crash", _payload(tmp_path), runner=True, ON_ERROR="1")

    assert result.returncode == 0
    assert result.stdout == b"partial output\n"
    assert result.stderr == b""
    assert [e["matched_rule"] for e in _events(tmp_path)] == ["ZeroDivisionError"]


@pytest.mark.parametrize("on_error", ["0", "1"], ids=["raises", "on-error"])
def test_queued_rule_id_and_crash_are_both_recorded_in_order(
    tmp_path: Path, on_error: str
) -> None:
    result = _run(
        tmp_path,
        "queue_crash",
        _payload(tmp_path),
        runner=True,
        QUEUED="gate-state-unreadable",
        ON_ERROR=on_error,
    )

    assert result.returncode == (0 if on_error == "1" else 1)
    assert [e["matched_rule"] for e in _events(tmp_path)] == [
        "gate-state-unreadable",
        "ZeroDivisionError",
    ]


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
    assert set(event) == _EVENT_KEYS | {"session_id"}
    assert (
        event["hook"],
        event["tool"],
        event["session_id"],
        event["decision"],
        event["matched_rule"],
    ) == (
        _HOOK,
        "Bash",
        "sess-9",
        "fail-open",
        "gate-state-unreadable",
    )


@pytest.mark.parametrize("queued", ["/tmp/leaky/secret.py", "ls -la", "Has Spaces", ""])
def test_queued_rule_id_that_is_not_a_plain_token_is_recorded_as_other(
    tmp_path: Path, queued: str
) -> None:
    _run(tmp_path, "queue", _payload(tmp_path), runner=True, QUEUED=queued)

    assert [e["matched_rule"] for e in _events(tmp_path)] == ["other"]
    if queued:
        assert queued not in _log_text(tmp_path)


@pytest.fixture
def empty_queue():
    import hook_runner  # type: ignore[import-not-found]

    hook_runner._queued.clear()
    yield hook_runner
    hook_runner._queued.clear()


@pytest.mark.parametrize(
    "rule_id",
    ["a" * 48, "a", "ab", "a-b", "gate-state-unreadable", "a1-2b"],
    ids=["48-chars", "1-char", "2-chars", "dash", "typical", "digits"],
)
def test_queue_fail_open_keeps_a_valid_token(empty_queue, rule_id: str) -> None:
    empty_queue.queue_fail_open(rule_id)

    assert empty_queue._queued == [rule_id]


@pytest.mark.parametrize(
    "rule_id",
    ["a" * 49, "Upper", "-lead", "trail-", "a--b", "a_b", "a.b", "", None, 7, b"abc"],
    ids=[
        "49-chars",
        "upper",
        "leading-dash",
        "trailing-dash",
        "double-dash",
        "underscore",
        "dot",
        "empty",
        "none",
        "int",
        "bytes",
    ],
)
def test_queue_fail_open_records_anything_else_as_other(
    empty_queue, rule_id: object
) -> None:
    empty_queue.queue_fail_open(rule_id)  # type: ignore[arg-type]

    assert empty_queue._queued == ["other"]


def test_payload_fields_that_are_not_names_are_not_recorded(tmp_path: Path) -> None:
    payload = json.dumps(
        {
            "tool_name": "rm -rf /tmp/leaky-dir",
            "session_id": "/tmp/leaky/session.py",
            "cwd": str(tmp_path),
        }
    ).encode()

    _run(tmp_path, "crash", payload, runner=True)

    (event,) = _events(tmp_path)
    assert event["tool"] == "unknown"
    assert "session_id" not in event
    assert "leaky" not in _log_text(tmp_path)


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
    # The decision enum row lists `fail-open` last.
    assert "`dispatch-failure` \\| `fail-open` |" in schema
    # The rule-ID rule: a builtin class name, `other`, or a queued token.
    assert (
        "a builtin exception class name such as `ZeroDivisionError`, "
        "`other` for any other class, or a lowercase dash-separated token"
    ) in schema
    doc = boundary_events.emit_boundary_event.__doc__
    assert "fail-open" in doc
    assert "exception class name" in doc
