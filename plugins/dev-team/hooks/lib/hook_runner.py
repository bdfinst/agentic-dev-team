"""hook_runner — records a hook that fails open, without changing what it does.

A hook that crashes, or that swallows an error and lets the action proceed,
weakens a gate with no trace. `guarded(main, hook)` runs a hook's entry point
and, on failure, appends one `fail-open` event to `boundary-events.jsonl`
(hook, tool, rule ID, and the session when the payload is readable). It then
re-raises, so the exit code and final exception line stay what they were, or
returns `on_error` for a hook that already exits 0 on failure.

Recording is best effort. A metrics directory that cannot be written, a lock
file that cannot be opened, or an event library that cannot be imported
changes no stdout, stderr, or exit code. A deliberate allow or block records
nothing: `SystemExit` passes through untouched.

The runner reads stdin once, then hands `main` an equivalent stream built from
the same bytes with the same encoding, so the hook's verdict matches a run
without the runner, including for input that is not valid UTF-8. That fidelity
covers Python-level `sys.stdin` only: the runner has consumed fd 0, so a child
process that inherits it sees EOF. The stream's newline handling follows
CPython's `create_stdio` (`Python/pylifecycle.c`): no translation on POSIX,
universal newlines on Windows. Only the POSIX branch is tested; the Windows
branch (`newline=None`) is not.

Rule IDs are the only free-form field of the event, so each is constrained:
a builtin exception class name or `other` for a crash (`exception_rule_id`),
and a lowercase dash-separated token or `other` for one queued by an inner
catch (`queue_fail_open`). No exception message, command text, or path reaches
the event.

Stdlib only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import builtins
import contextlib
import io
import json
import os
import re
import sys
from pathlib import Path

_LIB_DIR = Path(__file__).resolve().parent
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

#: `decision` value of the event this module writes.
DECISION = "fail-open"

#: Rule ID for an exception that is not an exact builtin class, and for a
#: queued rule ID that is not a plain token.
OTHER_RULE = "other"

#: `tool` value when the payload is unreadable or names no tool.
UNKNOWN_TOOL = "unknown"

_TOOL_NAME = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
_SESSION_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_QUEUED_RULE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_QUEUED_RULE_MAX = 48

# Rule IDs queued by inner catches during the current `guarded` run.
_queued: list[str] = []


def exception_rule_id(exc: BaseException) -> str:
    """The rule ID for `exc`: its class name when that class is the builtin of
    the same name, else `other`. A custom class never reaches the event, even
    when it reuses a builtin's name or subclasses one."""
    cls = type(exc)
    return cls.__name__ if getattr(builtins, cls.__name__, None) is cls else OTHER_RULE


def queue_fail_open(rule_id: str) -> None:
    """Queue a rule ID for the enclosing `guarded` run to record with the
    payload context. For an inner catch that weakens a gate and carries on.
    A value that is not a lowercase dash-separated token records as `other`."""
    ok = (
        isinstance(rule_id, str)
        and len(rule_id) <= _QUEUED_RULE_MAX
        and _QUEUED_RULE.fullmatch(rule_id)
    )
    _queued.append(rule_id if ok else OTHER_RULE)


def _stdin_newline() -> str | None:
    # Matches the interpreter's own stdin: no newline translation on POSIX.
    return None if os.name == "nt" else "\n"


def _read_stdin() -> tuple[dict | None, io.TextIOBase | None]:
    """Read stdin once. Returns `(payload, replacement)`: the parsed payload
    when it is a JSON object, else None, and an equivalent stream for the hook,
    or None when stdin could not be read and must be left as it is."""
    stdin = sys.stdin
    buffer = getattr(stdin, "buffer", None)
    if buffer is None:
        return None, None
    try:
        raw = buffer.read()
    except (OSError, ValueError):
        return None, None
    replacement = io.TextIOWrapper(
        io.BytesIO(raw),
        encoding=stdin.encoding,
        errors=stdin.errors,
        newline=_stdin_newline(),
    )
    try:
        payload = json.loads(raw)
    except Exception:  # noqa: BLE001 - unreadable input is a normal case here
        payload = None
    return (payload if isinstance(payload, dict) else None), replacement


def _field(payload: dict | None, key: str, pattern: re.Pattern[str]) -> str | None:
    value = (payload or {}).get(key)
    if isinstance(value, str) and pattern.fullmatch(value):
        return value
    return None


def _tool(payload: dict | None) -> str:
    """The tool name, or the event name for a hook with no tool (the schema's
    `tool` field holds either), or `unknown`."""
    return (
        _field(payload, "tool_name", _TOOL_NAME)
        or _field(payload, "hook_event_name", _TOOL_NAME)
        or UNKNOWN_TOOL
    )


def _resolve_cwd(payload: dict | None) -> str:
    """The payload's `cwd` when it names a directory, else the process's.
    Same rule as `stdin_json.resolve_cwd`, kept here so recording does not
    depend on importing that module."""
    cwd = (payload or {}).get("cwd")
    if isinstance(cwd, str) and cwd and Path(cwd).is_dir():
        return cwd
    return os.getcwd()


def _record(hook: str, payload: dict | None, rule_ids: list[str]) -> None:
    """Append one `fail-open` event per rule ID. Never raises, never prints.

    `quiet_lock_notices` silences the lock helper's notice. `redirect_stderr`
    silences the one other diagnostic on this path: the event library's
    legacy-log migration prints a line when its move fails.
    """
    try:
        import atomic_state
        import boundary_events

        session_id = _field(payload, "session_id", _SESSION_ID)
        cwd = _resolve_cwd(payload)
        with (
            atomic_state.quiet_lock_notices(),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            for rule_id in rule_ids:
                boundary_events.emit_boundary_event(
                    cwd, hook, _tool(payload), DECISION, rule_id, session_id
                )
    except Exception:  # noqa: BLE001, S110 - recording must change nothing
        pass


def guarded(main, hook: str, on_error=None):
    """Run `main()` and record a failure of it as a `fail-open` event.

    Returns what `main` returns. When `main` raises an `Exception`, the failure
    is recorded and the exception re-raised, or `on_error` is returned when it
    is not None. `SystemExit` and `KeyboardInterrupt` pass through unrecorded.
    Rule IDs queued with `queue_fail_open` are recorded too, including any
    queued before `guarded` runs. A hook queues from inside a stand-in, when
    the stand-in takes effect, not at import time.
    """
    original_stdin = sys.stdin
    payload, replacement = _read_stdin()
    if replacement is not None:
        sys.stdin = replacement
    try:
        try:
            return main()
        except Exception as exc:
            _queued.append(exception_rule_id(exc))
            if on_error is None:
                raise
            return on_error
    finally:
        sys.stdin = original_stdin
        rule_ids = list(_queued)
        _queued.clear()
        if rule_ids:
            _record(hook, payload, rule_ids)
