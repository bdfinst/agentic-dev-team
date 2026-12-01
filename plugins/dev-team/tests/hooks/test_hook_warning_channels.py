"""Warning-channel gate for the `PreToolUse` and `PostToolUse` hooks.

On exit 0 the model never sees plain text, so a warning that should reach it is
one JSON object on stdout: the firing event, the warning in `additionalContext`,
and `systemMessage` only when the developer should see it too. Every registered
`PreToolUse` and `PostToolUse` hook declares at least one non-block run in
`hook_cases.NON_BLOCK_CASES`; each run must write exactly its declared warning,
or nothing, and what it writes is empty or one valid hook JSON object. The
helper tests pin the cap, the once-per-key suppression and the fail-open state;
the hook tests pin each row's frequency.

The source scan of the output gate parses each registered hook with `ast` and
lists every `print`, `sys.stdout.write`, `sys.stderr.write` and `os.write` to
descriptor 1 or 2 by hook, function, line and the literal the written text
starts with. Every write needs a row in `_EXEMPT_WRITES` that matches its hook,
function, stream and text, every row needs a write, and a write to stdout needs
an entry in `_STDOUT_ALLOWED`. The disposition table rows are held in
`_DISPOSITION_ROWS`.

What the scan does not see:

- A write to descriptor 1 or 2 through a name it cannot resolve: an alias such
  as `out = sys.stdout`, `json.dump(obj, sys.stdout)`, a stream held in a
  variable, `os.write(fd, ...)` with a computed descriptor, or `os.dup2`.
- A string handed to `emit_json`: the scan sees stream writes, not the helper.
  `mutation_gate` and `post_lint` deliver their PostToolUse notices that way, so
  they are listed in `_PROTOCOL_JSON_HOOKS` and covered by the runtime cases.
- Output of code a hook imports or starts: the library modules under
  `hooks/lib`, `mutation_adapters`, and every subprocess the hook runs.
- A hook that is not registered in `hooks.json` or `settings.json`.

The runtime check over `NON_BLOCK_CASES` covers the first two for the paths the
cases reach, and only those paths.
"""

from __future__ import annotations

import ast
import json
import sys
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))
_LIB_DIR = _TESTS_DIR.parents[1] / "hooks" / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

import hook_output  # type: ignore[import-not-found]
from hook_cases import (  # type: ignore[import-not-found]
    _LEDGER,
    HOOKS_DIR,
    NON_BLOCK_CASES,
    PLUGIN_ROOT,
    REGISTRY,
    HookResult,
    Invocation,
    NonBlockCase,
    Sandbox,
    _bash_call,
    _destructive_outside_careful_mode,
    _grep_in_a_codegraph_project,
    _implementation_edit_without_a_test,
    _js_file_with_an_array_mutation,
    _long_source_file,
    _plan_write_with_check_off,
    _plugin_install_behind_upstream,
    _protected_config_write,
    _repeated_command,
    _test_file_edited_during_refactor,
    _untracked_directory_over_the_scan_cap,
    _verify_command_with_threshold_zero,
    agent_without_scope_boundaries,
    weaken_the_baseline_test,
)

_CAP = 10_000
# Literal on purpose, like the baselines: never imported from the hooks.
_USER_REMEDY_LINE = "Ask the user. Do not lift this guard yourself."
_REGISTRATION_FILES = (
    PLUGIN_ROOT / "hooks" / "hooks.json",
    PLUGIN_ROOT / "settings.json",
)


@pytest.fixture(autouse=True)
def _no_pending_findings():
    hook_output._pending.clear()
    yield
    hook_output._pending.clear()


def _hooks_on(registration: Path, *events: str) -> set[str]:
    registered = json.loads(registration.read_text(encoding="utf-8"))["hooks"]
    return {
        Path(part).name
        for event in events
        for group in registered.get(event, ())
        for hook in group["hooks"]
        for part in hook["command"].replace('"', "").split()
        if part.endswith(".py")
    }


def _pre_tool_use_hooks(registration: Path) -> set[str]:
    return _hooks_on(registration, "PreToolUse")


def _post_tool_use_hooks(registration: Path) -> set[str]:
    return _hooks_on(registration, "PostToolUse")


_TOOL_EVENT_HOOKS = sorted(
    {
        hook
        for registration in _REGISTRATION_FILES
        for hook in _hooks_on(registration, "PreToolUse", "PostToolUse")
    }
)

# What Claude Code reads from the top level of a hook's JSON output.
_HOOK_JSON_FIELDS = frozenset(
    {
        "continue",
        "decision",
        "hookSpecificOutput",
        "reason",
        "stopReason",
        "suppressOutput",
        "systemMessage",
    }
)


def _hook_json_problem(stdout: str) -> str | None:
    """Why `stdout` is not empty or exactly one hook JSON object; None when it
    is one of the two."""
    if stdout == "":
        return None
    try:
        output = json.loads(stdout)
    except ValueError:
        return f"not one JSON document: {stdout!r}"
    if not isinstance(output, dict):
        return f"JSON but not an object: {stdout!r}"
    unknown = sorted(set(output) - _HOOK_JSON_FIELDS)
    if unknown:
        return f"fields Claude Code does not read: {unknown}"
    if "hookSpecificOutput" in output:
        specific = output["hookSpecificOutput"]
        if not isinstance(specific, dict) or not isinstance(
            specific.get("hookEventName"), str
        ):
            return "hookSpecificOutput is not an object with a string hookEventName"
    return None


def _delivered(result: HookResult) -> dict:
    """The one JSON object a hook wrote to stdout."""
    assert result.stdout.endswith("\n") and result.stdout.count("\n") == 1, (
        result.stdout
    )
    return json.loads(result.stdout)


def _warning_of(result: HookResult) -> str:
    return _delivered(result)["hookSpecificOutput"]["additionalContext"]


def _as(invocation: Invocation, **payload: object) -> Invocation:
    return replace(invocation, payload={**invocation.payload, **payload})


# ---------------------------------------------------------------------------
# Every PreToolUse hook declares a non-block run, and each run is as declared
# ---------------------------------------------------------------------------


def _registered(event: str) -> set[str]:
    return {hook for r in _REGISTRATION_FILES for hook in _hooks_on(r, event)}


def _hooks_with_a_warning_on(event: str) -> set[str]:
    """Hooks in `NON_BLOCK_CASES` with a case that warns on `event`. Quiet runs
    carry the default event, so only a run that warns names a real one."""
    return {
        hook
        for hook, cases in NON_BLOCK_CASES.items()
        if any(case.event == event and case.warning is not None for case in cases)
    }


@pytest.mark.parametrize("registration", _REGISTRATION_FILES, ids=lambda p: p.name)
def test_every_pre_tool_use_hook_declares_a_non_block_case(registration: Path) -> None:
    hooks = _pre_tool_use_hooks(registration)

    assert hooks
    assert sorted(hooks - NON_BLOCK_CASES.keys()) == []
    assert (
        sorted(_hooks_with_a_warning_on("PreToolUse") - _registered("PreToolUse")) == []
    )


@pytest.mark.parametrize("registration", _REGISTRATION_FILES, ids=lambda p: p.name)
def test_every_post_tool_use_hook_declares_a_non_block_case(
    registration: Path,
) -> None:
    hooks = _post_tool_use_hooks(registration)

    assert hooks
    assert sorted(hooks - NON_BLOCK_CASES.keys()) == []
    assert (
        sorted(_hooks_with_a_warning_on("PostToolUse") - _registered("PostToolUse"))
        == []
    )


@pytest.mark.parametrize(
    ("stdout", "problem"),
    [
        ("", None),
        ('{"systemMessage": "x"}\n', None),
        (
            json.dumps(
                {"hookSpecificOutput": {"hookEventName": "PostToolUse"}}, indent=2
            ),
            None,
        ),
        ('{"decision": "block", "reason": "r"}\n{"systemMessage": "x"}\n', "not one"),
        ("MUTATION GATE ADVISORY: plain text\n", "not one"),
        ('["systemMessage"]\n', "not an object"),
        ('{"additionalContext": "x"}\n', "additionalContext"),
        ('{"hookSpecificOutput": "x"}\n', "hookEventName"),
        ('{"hookSpecificOutput": {"additionalContext": "x"}}\n', "hookEventName"),
        ('{"hookSpecificOutput": {"hookEventName": 5}}\n', "hookEventName"),
    ],
    ids=[
        "silent",
        "one-line-object",
        "pretty-object",
        "two-objects",
        "plain-text",
        "array",
        "misplaced-field",
        "malformed-specific-output",
        "missing-event-name",
        "non-string-event-name",
    ],
)
def test_the_output_check_accepts_nothing_or_one_hook_object_only(
    stdout: str, problem: str | None
) -> None:
    found = _hook_json_problem(stdout)

    assert (found is None) if problem is None else (problem in found)


def _imports_helper(hook: str, name: str) -> bool:
    """Whether the hook's source imports `name` from `hook_output`, at any
    depth, or calls it as `hook_output.<name>`."""
    tree = ast.parse((HOOKS_DIR / hook).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.ImportFrom)
            and node.module == "hook_output"
            and any(alias.name == name for alias in node.names)
        ):
            return True
        if (
            isinstance(node, ast.Attribute)
            and node.attr == name
            and isinstance(node.value, ast.Name)
            and node.value.id == "hook_output"
        ):
            return True
    return False


def _imports_advise(hook: str) -> bool:
    return _imports_helper(hook, "advise")


# Hooks that deliver their PostToolUse notices as protocol JSON through
# `emit_json` rather than `advise`. The source scan cannot see those strings.
_PROTOCOL_JSON_HOOKS = {"mutation_gate.py", "post_lint.py"}


def test_a_hook_that_advises_has_a_warning_case_and_the_reverse() -> None:
    hooks = {
        hook
        for registration in _REGISTRATION_FILES
        for hook in _hooks_on(registration, "PreToolUse", "PostToolUse")
    }
    advising = {hook for hook in hooks if _imports_advise(hook)}
    with_a_warning = {
        hook
        for hook, cases in NON_BLOCK_CASES.items()
        if any(case.warning is not None for case in cases)
    }

    assert sorted(advising - with_a_warning) == []
    assert sorted(with_a_warning - advising - _PROTOCOL_JSON_HOOKS) == []


@pytest.mark.parametrize(
    ("hook", "case"),
    [
        pytest.param(hook, case, id=f"{hook.removesuffix('.py')}:{case.rule}")
        for hook, cases in NON_BLOCK_CASES.items()
        for case in cases
    ],
)
def test_a_non_block_run_writes_its_declared_warning_or_nothing(
    hook: str, case: NonBlockCase, tmp_path: Path
) -> None:
    sandbox = Sandbox(tmp_path)

    invocation = case.arrange(sandbox)

    runs = [sandbox.run(hook, invocation) for _ in range(case.repeats)]

    label = f"{hook} [{case.rule}]"
    result = runs[0]
    assert all(run == result for run in runs), label
    assert result.returncode == 0, label
    problem = _hook_json_problem(result.stdout)
    assert problem is None, f"{label}: {problem}"
    assert result.stderr == "", label
    if case.warning is None:
        assert result.stdout == "", label
        return
    output = _delivered(result)
    context = output["hookSpecificOutput"]
    assert set(output) == (
        {"hookSpecificOutput", "systemMessage"} if case.user else {"hookSpecificOutput"}
    ), label
    assert set(context) == {"hookEventName", "additionalContext"}, label
    assert context["hookEventName"] == case.event, label
    assert context["additionalContext"] == case.warning, label
    if case.user:
        assert output["systemMessage"] == case.warning, label


# ---------------------------------------------------------------------------
# Output gate: every write a registered hook makes is a row or an exempt class
# ---------------------------------------------------------------------------

_STREAMS = {
    "sys.stdout": "stdout",
    "sys.stdout.buffer": "stdout",
    "sys.stderr": "stderr",
    "sys.stderr.buffer": "stderr",
}


@dataclass(frozen=True)
class _Write:
    function: str
    line: int
    stream: str
    # The literal the written string starts with; "" when it starts with a
    # placeholder or is not a literal at all.
    text: str


def _stream_written(call: ast.Call) -> str | None:
    """The stream a call writes to, or None when it writes to neither. A
    `print` whose stream cannot be resolved counts as stdout."""
    callee = ast.unparse(call.func)
    if callee == "print":
        target = next(
            (ast.unparse(k.value) for k in call.keywords if k.arg == "file"),
            "sys.stdout",
        )
        return _STREAMS.get(target, "stdout")
    stream = _STREAMS.get(callee.removesuffix(".write"))
    if callee.endswith(".write") and stream:
        return stream
    if (
        callee == "os.write"
        and call.args
        and isinstance(call.args[0], ast.Constant)
        and call.args[0].value in (1, 2)
    ):
        return "stdout" if call.args[0].value == 1 else "stderr"
    return None


def _leading_literal(node: ast.expr) -> str:
    """The string literal `node` starts with: the whole of a constant, the text
    before the first placeholder of an f-string, or the left side of a `+`."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        leading = ""
        for part in node.values:
            if not (isinstance(part, ast.Constant) and isinstance(part.value, str)):
                break
            leading += part.value
        return leading
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _leading_literal(node.left)
    return ""


def _written_text(call: ast.Call) -> str:
    position = 1 if ast.unparse(call.func) == "os.write" else 0
    return _leading_literal(call.args[position]) if len(call.args) > position else ""


class _WriteFinder(ast.NodeVisitor):
    def __init__(self) -> None:
        self.writes: list[_Write] = []
        self._scope = ["<module>"]

    def _enter(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self._scope.append(node.name)
        self.generic_visit(node)
        self._scope.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = _enter

    def visit_Call(self, node: ast.Call) -> None:
        stream = _stream_written(node)
        if stream:
            self.writes.append(
                _Write(self._scope[-1], node.lineno, stream, _written_text(node))
            )
        self.generic_visit(node)


def _writes_in(source: str) -> list[_Write]:
    finder = _WriteFinder()
    finder.visit(ast.parse(source))
    return finder.writes


def _hook_writes(hook: str) -> list[_Write]:
    return _writes_in((HOOKS_DIR / hook).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("source", "text"),
    [
        ("print('plain')", "plain"),
        ("print(f'lead {x} tail')", "lead "),
        ("print(f'{x} tail')", ""),
        ("sys.stderr.write('a' + b)", "a"),
        ("sys.stdout.write(message)", ""),
        ("os.write(2, 'x')", "x"),
        ("print()", ""),
    ],
    ids=[
        "constant",
        "fstring-prefix",
        "fstring-placeholder-first",
        "concatenation",
        "variable",
        "os-write-data-argument",
        "no-argument",
    ],
)
def test_the_source_scan_records_the_literal_a_write_starts_with(
    source: str, text: str
) -> None:
    assert [w.text for w in _writes_in(source)] == [text]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("print('x')", [("<module>", "stdout")]),
        ("print('x', file=sys.stderr)", [("<module>", "stderr")]),
        ("print('x', file=out)", [("<module>", "stdout")]),
        ("sys.stdout.write('x')", [("<module>", "stdout")]),
        ("sys.stderr.write('x')", [("<module>", "stderr")]),
        ("sys.stdout.buffer.write(b'x')", [("<module>", "stdout")]),
        ("os.write(1, b'x')", [("<module>", "stdout")]),
        ("os.write(2, b'x')", [("<module>", "stderr")]),
        ("def f():\n    def g():\n        print(1)", [("g", "stdout")]),
        ("emit_json({})\nsys.stdout.flush()\nos.write(fd, b'x')", []),
    ],
    ids=[
        "print",
        "print-to-stderr",
        "print-to-an-unresolved-stream",
        "stdout-write",
        "stderr-write",
        "stdout-buffer-write",
        "os-write-1",
        "os-write-2",
        "innermost-function",
        "helper-flush-and-computed-descriptor",
    ],
)
def test_the_source_scan_lists_each_stream_write(
    source: str, expected: list[tuple[str, str]]
) -> None:
    assert [(w.function, w.stream) for w in _writes_in(source)] == expected


_EXPLAIN = "bash_regulator explain line"
_OWN_FAILURE = "stderr note about the hook's own failure"
_CONSENT = "telemetry consent notice"
_BLOCK_FALLBACK = "block message of a local fallback for `block()`"

# The streams each exempt class may write to. Protocol JSON is the fourth exempt
# class of the plan; it goes through `emit_json`, so it has no direct write.
_CLASS_STREAMS = {
    _EXPLAIN: {"stdout"},
    _OWN_FAILURE: {"stderr"},
    _CONSENT: {"stderr"},
    _BLOCK_FALLBACK: {"stdout", "stderr"},
}


@dataclass(frozen=True)
class _Exempt:
    """One exempt write: the hook and function that make it, and the literal its
    text starts with. An empty `text` exempts a write whose text is not a
    literal, such as a message built by the caller."""

    hook: str
    function: str
    kind: str
    text: str


# Every direct stream write left in a registered hook, by the literal it starts
# with. The fallback `block()` writes only on a run that blocks, so the inventory
# of warnings (runs that do not block) does not need it; it is listed so that no
# stdout write is unaccounted for.
_EXEMPT_WRITES = (
    _Exempt("bash_regulator.py", "_explain", _EXPLAIN, ""),
    _Exempt("bash_regulator.py", "_explain", _EXPLAIN, "=> "),
    _Exempt(
        "internal_double_gate.py",
        "_record_bypass_audit",
        _OWN_FAILURE,
        "[internal_double_gate] failed to record bypass audit",
    ),
    _Exempt(
        "mutation_testing_smoke_gate.py",
        "log_bypass_audit",
        _OWN_FAILURE,
        "mutation-testing-smoke-gate: cannot create ",
    ),
    _Exempt(
        "mutation_testing_smoke_gate.py",
        "log_bypass_audit",
        _OWN_FAILURE,
        "mutation-testing-smoke-gate: cannot write to ",
    ),
    _Exempt(
        "pre_pr_review.py",
        "_record_bypass_audit",
        _OWN_FAILURE,
        "[pre_pr_review] failed to record bypass audit",
    ),
    _Exempt(
        "refactor_test_freeze_guard.py",
        "audit",
        _OWN_FAILURE,
        "[refactor_test_freeze_guard] failed to write audit line",
    ),
    _Exempt("stryker_xunit_shim_guard.py", "block", _BLOCK_FALLBACK, ""),
    _Exempt(
        "telemetry.py",
        "_notice_legacy_signal_once",
        _CONSENT,
        "NOTE: dev-team telemetry consent now lives only in",
    ),
    _Exempt("telemetry.py", "_emit", _OWN_FAILURE, "WARN: could not create "),
    _Exempt("telemetry.py", "_emit", _OWN_FAILURE, "WARN: could not write "),
    _Exempt(
        "telemetry.py",
        "_upsert_artifact_usage",
        _OWN_FAILURE,
        "WARN: could not create ",
    ),
    _Exempt(
        "telemetry.py",
        "_upsert_artifact_usage",
        _OWN_FAILURE,
        "WARN: ~/.claude/metrics/artifact-usage.json contained malformed JSON",
    ),
    _Exempt(
        "telemetry.py",
        "_upsert_artifact_usage",
        _OWN_FAILURE,
        "WARN: could not create temp file in ",
    ),
    _Exempt(
        "telemetry.py",
        "_upsert_artifact_usage",
        _OWN_FAILURE,
        "WARN: could not write ",
    ),
)

# The only writes that may go to stdout, by hook, function and the literal the
# write starts with: the `bash_regulator` explain command lines, and the fallback
# `block()` that stands in for the helper's.
_STDOUT_ALLOWED = (
    ("bash_regulator.py", "_explain", ""),
    ("bash_regulator.py", "_explain", "=> "),
    ("stryker_xunit_shim_guard.py", "block", ""),
)


def _starts_with(written: str, literal: str) -> bool:
    """Whether a write that starts with `written` matches an entry that starts
    with `literal`: equal, or `written` begins with a non-empty `literal`."""
    return written == literal or (literal != "" and written.startswith(literal))


def _exempt_for(hook: str, write: _Write, exempts) -> list[_Exempt]:
    return [
        e
        for e in exempts
        if (e.hook, e.function) == (hook, write.function)
        and write.stream in _CLASS_STREAMS[e.kind]
        and _starts_with(write.text, e.text)
    ]


def _writes_without_an_exempt_class(hook: str, writes, exempts) -> list[str]:
    return [
        f"{hook}:{w.line} {w.function}() writes {w.text!r} to {w.stream} with no "
        "exempt class"
        for w in writes
        if not _exempt_for(hook, w, exempts)
    ]


def _exempt_rows_without_a_write(hook: str, writes, exempts) -> list[str]:
    return [
        f"{hook}: {e.function}() has no {e.kind} write starting with {e.text!r}"
        for e in exempts
        if e.hook == hook and not any(e in _exempt_for(hook, w, [e]) for w in writes)
    ]


def _stdout_writes_not_allowed(hook: str, writes, stdout_allowed) -> list[str]:
    return [
        f"{hook}:{w.line} {w.function}() writes {w.text!r} to stdout; call "
        "emit_json, emit_advice or block"
        for w in writes
        if w.stream == "stdout"
        and not any(
            (h, f) == (hook, w.function) and _starts_with(w.text, literal)
            for h, f, literal in stdout_allowed
        )
    ]


@pytest.mark.parametrize("hook", _TOOL_EVENT_HOOKS)
def test_every_write_in_a_tool_event_hook_has_an_exempt_class(hook: str) -> None:
    assert (
        _writes_without_an_exempt_class(hook, _hook_writes(hook), _EXEMPT_WRITES) == []
    )


@pytest.mark.parametrize(
    "exempt", _EXEMPT_WRITES, ids=lambda e: f"{e.hook}:{e.function}:{e.text[:24]}"
)
def test_every_exempt_write_still_exists_in_a_registered_hook(exempt: _Exempt) -> None:
    assert exempt.hook in _TOOL_EVENT_HOOKS
    assert (
        _exempt_rows_without_a_write(exempt.hook, _hook_writes(exempt.hook), [exempt])
        == []
    )


@pytest.mark.parametrize("hook", _TOOL_EVENT_HOOKS)
def test_a_tool_event_hook_does_not_print_or_write_to_stdout_directly(
    hook: str,
) -> None:
    assert _stdout_writes_not_allowed(hook, _hook_writes(hook), _STDOUT_ALLOWED) == []


_SYNTHETIC_EXEMPT = (_Exempt("h.py", "f", _OWN_FAILURE, "[h] failed to record"),)
_SYNTHETIC_STDOUT_ALLOWED = (("h.py", "f", "=> "),)


@pytest.mark.parametrize(
    ("gate", "source"),
    [
        pytest.param("exempt", "def f():\n    print('x')", id="unexempt-print"),
        pytest.param(
            "exempt",
            "def f():\n    sys.stdout.write('x')",
            id="unexempt-stdout-write",
        ),
        pytest.param(
            "exempt",
            "def f():\n    sys.stderr.write('a new, differently worded note')",
            id="exempt-function-with-a-new-write",
        ),
        pytest.param(
            "exempt",
            "def g():\n    sys.stderr.write('[h] failed to record')",
            id="exempt-text-in-another-function",
        ),
        pytest.param(
            "exempt",
            "def f():\n    print('[h] failed to record')",
            id="exempt-text-to-a-stream-its-class-does-not-allow",
        ),
        pytest.param(
            "stdout", "def f():\n    print('x')", id="stdout-print-outside-allowance"
        ),
        pytest.param(
            "stdout",
            "def f():\n    sys.stdout.write('x')",
            id="stdout-write-outside-allowance",
        ),
        pytest.param(
            "stdout",
            "def f():\n    sys.stdout.write('=> ok')\n    sys.stdout.write('new')",
            id="allowed-function-with-a-new-stdout-write",
        ),
        pytest.param("rows", "def f():\n    pass", id="exempt-row-with-no-write"),
        pytest.param(
            "rows",
            "def f():\n    sys.stderr.write('another note')",
            id="exempt-row-whose-write-was-reworded",
        ),
    ],
)
def test_the_gates_report_a_write_nobody_declared(gate: str, source: str) -> None:
    writes = _writes_in(source)

    problems = {
        "exempt": lambda: _writes_without_an_exempt_class(
            "h.py", writes, _SYNTHETIC_EXEMPT
        ),
        "stdout": lambda: _stdout_writes_not_allowed(
            "h.py", writes, _SYNTHETIC_STDOUT_ALLOWED
        ),
        "rows": lambda: _exempt_rows_without_a_write("h.py", writes, _SYNTHETIC_EXEMPT),
    }[gate]()

    assert problems != []


@pytest.mark.parametrize(
    "source",
    [
        "def f():\n    sys.stderr.write(f'[h] failed to record {x}')",
        "def f():\n    sys.stderr.write('[h] failed to record: ' + str(x))",
    ],
    ids=["fstring", "concatenation"],
)
def test_the_gates_accept_a_write_a_row_declares(source: str) -> None:
    writes = _writes_in(source)

    assert _writes_without_an_exempt_class("h.py", writes, _SYNTHETIC_EXEMPT) == []
    assert _exempt_rows_without_a_write("h.py", writes, _SYNTHETIC_EXEMPT) == []
    assert _stdout_writes_not_allowed("h.py", writes, _SYNTHETIC_STDOUT_ALLOWED) == []


# The disposition table of the plan: what each hook's warnings are. A "deliver"
# row goes through `advise`, or through `emit_json` for a hook in
# `_PROTOCOL_JSON_HOOKS`; a "delete" row writes nothing.
_DISPOSITION_ROWS = {
    "bash_retry_guard.py": ("deliver",),
    "code_intelligence_nudge.py": ("deliver",),
    "destructive_guard.py": ("deliver",),
    "eval_compliance_check.py": ("deliver", "delete"),
    "feature_record_guard.py": ("deliver",),
    "internal_double_gate.py": ("deliver",),
    "js_fp_review.py": ("deliver",),
    "knowledge_index.py": ("deliver", "delete"),
    "mutation_gate.py": ("deliver",),
    "mutation_testing_smoke_gate.py": ("deliver",),
    "post_lint.py": ("deliver",),
    "pre_tool_guard.py": ("deliver",),
    "refactor_test_revert_guard.py": ("deliver",),
    "scan_worktree_for_banned_scripts.py": ("deliver",),
    "skills_index.py": ("deliver", "delete"),
    "tdd_guard.py": ("delete",),
    "token_efficiency_review.py": ("deliver",),
    "verify_guard.py": ("delete",),
    "version_check.py": ("deliver", "delete"),
}


def test_a_hook_advises_exactly_when_the_disposition_table_says_deliver() -> None:
    advising = {hook for hook in _TOOL_EVENT_HOOKS if _imports_advise(hook)}
    delivering = {
        hook
        for hook, rows in _DISPOSITION_ROWS.items()
        if "deliver" in rows and hook not in _PROTOCOL_JSON_HOOKS
    }

    assert sorted(advising ^ delivering) == []
    assert sorted(_DISPOSITION_ROWS.keys() - set(_TOOL_EVENT_HOOKS)) == []


def test_a_protocol_json_hook_delivers_through_emit_json_and_has_a_row() -> None:
    assert sorted(_PROTOCOL_JSON_HOOKS - set(_TOOL_EVENT_HOOKS)) == []
    assert sorted(h for h in _PROTOCOL_JSON_HOOKS if _imports_advise(h)) == []
    assert (
        sorted(h for h in _PROTOCOL_JSON_HOOKS if not _imports_helper(h, "emit_json"))
        == []
    )
    assert all("deliver" in _DISPOSITION_ROWS[h] for h in _PROTOCOL_JSON_HOOKS)


def test_the_mutation_gate_advisories_are_declared_post_tool_use_warnings() -> None:
    warned = {
        case.rule: case.event
        for case in NON_BLOCK_CASES["mutation_gate.py"]
        if case.warning is not None
    }

    assert warned == {"jq-missing": "PostToolUse", "no-adapter": "PostToolUse"}


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "arrange", [_protected_config_write, _destructive_outside_careful_mode]
)
def test_a_confirm_warning_says_it_did_not_hold_the_action(
    arrange, tmp_path: Path
) -> None:
    sandbox = Sandbox(tmp_path)
    hook = (
        "pre_tool_guard.py"
        if arrange is _protected_config_write
        else "destructive_guard.py"
    )

    warning = _warning_of(sandbox.run(hook, arrange(sandbox)))

    assert "was not held" in warning
    assert "Tell the user what changed" in warning


def test_verify_guard_at_threshold_zero_is_silent_and_still_records_the_warn_event(
    tmp_path: Path,
) -> None:
    sandbox = Sandbox(tmp_path)

    result = sandbox.run(
        "verify_guard.py", _verify_command_with_threshold_zero(sandbox)
    )

    assert result == HookResult(0, "", "")
    rows = [
        json.loads(line)
        for line in (sandbox.project / _LEDGER).read_text(encoding="utf-8").splitlines()
    ]
    assert [(row["hook"], row["decision"]) for row in rows] == [
        ("verify_guard", "warn")
    ]


def _ledger_rows(sandbox: Sandbox) -> list[dict]:
    path = sandbox.project / _LEDGER
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_tdd_guard_is_silent_and_still_records_the_warn_event(tmp_path: Path) -> None:
    sandbox = Sandbox(tmp_path)

    result = sandbox.run("tdd_guard.py", _implementation_edit_without_a_test(sandbox))

    assert result == HookResult(0, "", "")
    assert [(row["hook"], row["decision"]) for row in _ledger_rows(sandbox)] == [
        ("tdd_guard", "warn")
    ]


def test_a_reverted_test_edit_is_delivered_to_the_user_every_time(
    tmp_path: Path,
) -> None:
    sandbox = Sandbox(tmp_path)
    invocation = _test_file_edited_during_refactor(sandbox)

    first = sandbox.run("refactor_test_revert_guard.py", invocation)
    weaken_the_baseline_test(sandbox)
    again = sandbox.run("refactor_test_revert_guard.py", invocation)

    assert "restored test file" in _warning_of(first)
    assert again == first
    assert _delivered(first)["systemMessage"] == _warning_of(first)


def _long_function(name: str) -> str:
    body = "\n".join(f"  console.log({i});" for i in range(60))
    return f"\nfunction {name}() {{\n{body}\n}}\n"


@pytest.mark.parametrize(
    ("hook", "arrange", "grow", "new_finding"),
    [
        pytest.param(
            "js_fp_review.py",
            _js_file_with_an_array_mutation,
            lambda text: text + "globalThis.flag = 1;\n",
            "FP: Global state mutation detected",
            id="js_fp_review",
        ),
        pytest.param(
            "token_efficiency_review.py",
            _long_source_file,
            lambda text: text + _long_function("bigOne"),
            "Token: Long functions detected",
            id="token_efficiency_review",
        ),
    ],
)
def test_a_review_finding_is_delivered_once_per_file_and_finding(
    hook: str, arrange, grow, new_finding: str, tmp_path: Path
) -> None:
    sandbox = Sandbox(tmp_path)
    invocation = arrange(sandbox)
    edited = Path(invocation.payload["tool_input"]["file_path"])
    first = sandbox.run(hook, invocation)
    repeated = sandbox.run(hook, invocation)
    other_agent = sandbox.run(hook, _as(invocation, agent_id="agent-b"))
    edited.write_text(grow(edited.read_text(encoding="utf-8")), encoding="utf-8")
    with_a_new_finding = sandbox.run(hook, invocation)

    assert _warning_of(first)
    assert repeated == HookResult(0, "", "")
    assert _warning_of(other_agent) == _warning_of(first)
    assert _warning_of(with_a_new_finding).startswith(new_finding)
    assert _warning_of(first) not in _warning_of(with_a_new_finding)


def test_an_agent_finding_is_delivered_once_per_file_and_finding(
    tmp_path: Path,
) -> None:
    sandbox = Sandbox(tmp_path)
    invocation = agent_without_scope_boundaries(sandbox)
    agent = Path(invocation.payload["tool_input"]["file_path"])
    sibling = _as(invocation, tool_input={"file_path": str(agent.with_name("b.md"))})
    agent.with_name("b.md").write_text(agent.read_text(encoding="utf-8"))
    first = sandbox.run("eval_compliance_check.py", invocation)
    repeated = sandbox.run("eval_compliance_check.py", invocation)
    other_agent = sandbox.run(
        "eval_compliance_check.py", _as(invocation, agent_id="agent-b")
    )
    other_file = sandbox.run("eval_compliance_check.py", sibling)
    agent.write_text(
        agent.read_text(encoding="utf-8").replace("## Skip", "## Elsewhere"),
        encoding="utf-8",
    )
    with_a_new_finding = sandbox.run("eval_compliance_check.py", invocation)

    assert "Missing scope boundaries" in _warning_of(first)
    assert repeated == HookResult(0, "", "")
    assert _warning_of(other_agent) == _warning_of(first)
    assert "Missing scope boundaries" in _warning_of(other_file)
    assert _warning_of(with_a_new_finding).startswith(
        "WARN: widget-review: Missing ## Skip"
    )
    assert "scope boundaries" not in _warning_of(with_a_new_finding)


def _utc_clock_frozen_at(directory: Path, moment: datetime) -> dict[str, str]:
    """Environment that makes a Python run read `moment` as the time: a
    `sitecustomize` on `PYTHONPATH` swaps in a `datetime` whose `now` is fixed,
    so a run cannot straddle midnight."""
    directory.mkdir()
    fixed = ", ".join(
        str(part)
        for part in (moment.year, moment.month, moment.day, moment.hour, moment.minute)
    )
    (directory / "sitecustomize.py").write_text(
        "import datetime as _d\n"
        f"_FIXED = _d.datetime({fixed}, tzinfo=_d.timezone.utc)\n"
        "class _Frozen(_d.datetime):\n"
        "    @classmethod\n"
        "    def now(cls, tz=None):\n"
        "        return _FIXED if tz is None else _FIXED.astimezone(tz)\n"
        "_d.datetime = _Frozen\n",
        encoding="utf-8",
    )
    return {"PYTHONPATH": str(directory)}


def test_an_update_notice_is_delivered_once_per_day_and_never_replayed(
    tmp_path: Path,
) -> None:
    sandbox = Sandbox(tmp_path)
    behind = _plugin_install_behind_upstream(sandbox)
    clock = _utc_clock_frozen_at(
        tmp_path / "clock", datetime(2020, 1, 2, 12, 0, tzinfo=timezone.utc)
    )
    invocation = replace(behind, env={**behind.env, **clock})
    first = sandbox.run("version_check.py", invocation)
    same_day_cache_hit = sandbox.run("version_check.py", invocation)
    caches = list((tmp_path / "tmp").glob("adt-version-check-*"))
    assert [cache.name for cache in caches] == ["adt-version-check-2020-01-02"]
    for cache in caches:
        cache.unlink()
    new_session_same_day = sandbox.run(
        "version_check.py", _as(invocation, session_id="another-session")
    )

    assert "1 update(s) available" in _warning_of(first)
    assert _delivered(first)["systemMessage"] == _warning_of(first)
    assert same_day_cache_hit == HookResult(0, "", "")
    assert new_session_same_day == HookResult(0, "", "")


def test_a_truncated_worktree_scan_is_reported_once_per_session(
    tmp_path: Path,
) -> None:
    sandbox = Sandbox(tmp_path)
    invocation = _untracked_directory_over_the_scan_cap(sandbox)

    first = sandbox.run("scan_worktree_for_banned_scripts.py", invocation)
    repeated = sandbox.run("scan_worktree_for_banned_scripts.py", invocation)
    new_session = sandbox.run(
        "scan_worktree_for_banned_scripts.py", _as(invocation, session_id="other")
    )

    assert "stopped after 5000 entries" in _warning_of(first)
    assert repeated == HookResult(0, "", "")
    assert _warning_of(new_session) == _warning_of(first)


def test_a_truncated_scan_of_another_directory_is_reported_again(
    tmp_path: Path,
) -> None:
    sandbox = Sandbox(tmp_path)
    invocation = _untracked_directory_over_the_scan_cap(sandbox)
    hooks = sandbox.project / "plugins" / "dev-team" / "hooks"

    first = sandbox.run("scan_worktree_for_banned_scripts.py", invocation)
    repeated = sandbox.run("scan_worktree_for_banned_scripts.py", invocation)
    (hooks / "crowded").rename(hooks / "other-crowded")
    another_directory = sandbox.run("scan_worktree_for_banned_scripts.py", invocation)

    assert "hooks/crowded/ stopped after" in _warning_of(first)
    assert repeated == HookResult(0, "", "")
    assert "hooks/other-crowded/ stopped after" in _warning_of(another_directory)


def test_a_successful_rebuild_that_warns_delivers_the_warning_and_no_rebuilt_notice(
    tmp_path: Path,
) -> None:
    sandbox = Sandbox(tmp_path)
    arrange = next(
        case.arrange
        for case in NON_BLOCK_CASES["knowledge_index.py"]
        if case.rule == "builder-warning"
    )

    result = sandbox.run("knowledge_index.py", arrange(sandbox))

    assert result.returncode == 0
    assert "refusing include target foo" in _warning_of(result)
    assert "rebuilt" not in _warning_of(result)
    assert result.stderr == ""


def test_bash_retry_guard_warns_once_per_command_per_session(tmp_path: Path) -> None:
    sandbox = Sandbox(tmp_path)
    first = _repeated_command(sandbox)

    delivered = sandbox.run("bash_retry_guard.py", first)
    repeated = sandbox.run("bash_retry_guard.py", first)
    other_command = sandbox.run(
        "bash_retry_guard.py",
        _bash_call("npm ci", env={"DEV_TEAM_BASH_RETRY_THRESHOLD": "1"}),
    )
    other_session = sandbox.run("bash_retry_guard.py", _as(first, session_id="other"))

    assert "bash-retry-guard" in _warning_of(delivered)
    assert repeated == HookResult(0, "", "")
    assert "bash-retry-guard" in _warning_of(other_command)
    assert "bash-retry-guard" in _warning_of(other_session)


def test_a_second_agent_is_still_warned(tmp_path: Path) -> None:
    sandbox = Sandbox(tmp_path)
    first = _as(_repeated_command(sandbox), agent_id="agent-a")

    one = sandbox.run("bash_retry_guard.py", first)
    same_agent_again = sandbox.run("bash_retry_guard.py", first)
    another = sandbox.run("bash_retry_guard.py", _as(first, agent_id="agent-b"))

    assert "bash-retry-guard" in _warning_of(one)
    assert same_agent_again.stdout == ""
    assert "bash-retry-guard" in _warning_of(another)


@pytest.mark.parametrize(
    ("hook", "arrange"),
    [
        ("code_intelligence_nudge.py", _grep_in_a_codegraph_project),
        ("feature_record_guard.py", _plan_write_with_check_off),
    ],
)
def test_a_once_per_session_warning_repeats_only_in_a_new_session(
    hook: str, arrange, tmp_path: Path
) -> None:
    sandbox = Sandbox(tmp_path)
    invocation = arrange(sandbox)

    first = sandbox.run(hook, invocation)
    repeated = sandbox.run(hook, invocation)
    new_session = sandbox.run(hook, _as(invocation, session_id="another-session"))

    assert _warning_of(first)
    assert repeated == HookResult(0, "", "")
    assert _warning_of(new_session) == _warning_of(first)


def test_the_smoke_gate_blocks_a_whole_scope_run_without_jq_on_path(
    tmp_path: Path,
) -> None:
    sandbox = Sandbox(tmp_path)
    no_tools = tmp_path / "empty-bin"
    no_tools.mkdir()
    case = next(
        case
        for case in REGISTRY["mutation_testing_smoke_gate.py"]
        if case.rule == "mutation-smoke-report-missing"
    )
    baseline = sandbox.run("mutation_testing_smoke_gate.py", case.arrange(sandbox))

    without_jq = sandbox.run(
        "mutation_testing_smoke_gate.py",
        replace(case.arrange(sandbox), env={"PATH": str(no_tools)}),
    )

    assert without_jq.returncode == 2
    assert without_jq.stdout == case.message
    assert without_jq.stderr == case.message + _USER_REMEDY_LINE + "\n"
    assert without_jq == baseline


# ---------------------------------------------------------------------------
# The helper
# ---------------------------------------------------------------------------


def _payload(cwd: Path, session_id: str = "s1", agent_id: str = "") -> dict:
    return {"cwd": str(cwd), "session_id": session_id, "agent_id": agent_id}


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A directory outside any git repository, so state lands under it."""
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    return tmp_path


def _emitted(capsys: pytest.CaptureFixture[str]) -> dict | None:
    out = capsys.readouterr().out
    return json.loads(out) if out else None


def test_one_advice_is_one_json_object_naming_the_event(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.advise("PostToolUse", ["first", "second"])
    hook_output.emit_advice()

    assert _emitted(capsys) == {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": "first\nsecond",
        }
    }


def test_nothing_queued_writes_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    hook_output.emit_advice()

    assert capsys.readouterr().out == ""


def test_only_a_finding_for_the_user_sets_the_system_message(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.advise("PreToolUse", ["for the model"])
    hook_output.advise("PreToolUse", ["for both"], notify_user=True)
    hook_output.emit_advice()

    output = _emitted(capsys)
    assert (
        output["hookSpecificOutput"]["additionalContext"] == "for the model\nfor both"
    )
    assert output["systemMessage"] == "for both"


def test_emit_json_writes_one_object_on_one_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.emit_json({"systemMessage": "x"})

    assert capsys.readouterr().out == '{"systemMessage": "x"}\n'


@pytest.mark.parametrize("length", [1, 9_999])
def test_a_warning_under_the_cap_is_delivered_whole(
    length: int, capsys: pytest.CaptureFixture[str]
) -> None:
    text = "x" * length

    hook_output.advise("PreToolUse", [text])
    hook_output.emit_advice()

    assert _emitted(capsys)["hookSpecificOutput"]["additionalContext"] == text


def test_a_warning_of_exactly_the_cap_is_cut_and_says_so(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.advise("PreToolUse", ["x" * _CAP])
    hook_output.emit_advice()

    context = _emitted(capsys)["hookSpecificOutput"]["additionalContext"]
    assert len(context) < _CAP
    assert context.startswith("x" * 9_000)
    assert "cut" in context.splitlines()[-1]


def test_a_cut_keeps_the_first_finding_whole_and_drops_the_later_one(
    capsys: pytest.CaptureFixture[str],
) -> None:
    first, later = "a" * 5_000, "b" * 6_000
    hook_output.advise("PreToolUse", [first])
    hook_output.advise("PreToolUse", [later])
    hook_output.emit_advice()

    context = _emitted(capsys)["hookSpecificOutput"]["additionalContext"]
    assert len(context) < _CAP
    assert context.startswith(first + "\n")
    assert "b" not in context.split("\n", 1)[1].split("[")[0]
    assert "1 finding(s) removed or shortened" in context


def test_the_cap_also_bounds_what_the_user_sees(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.advise("PreToolUse", ["x" * _CAP], notify_user=True)
    hook_output.emit_advice()

    assert len(_emitted(capsys)["systemMessage"]) < _CAP


def test_a_second_agent_and_a_new_key_are_still_warned(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = hook_output.advise(
        "PreToolUse",
        ["w"],
        once_key="file.py:finding-1",
        payload=_payload(project, agent_id="a"),
    )
    repeat = hook_output.advise(
        "PreToolUse",
        ["w"],
        once_key="file.py:finding-1",
        payload=_payload(project, agent_id="a"),
    )
    other_agent = hook_output.advise(
        "PreToolUse",
        ["w"],
        once_key="file.py:finding-1",
        payload=_payload(project, agent_id="b"),
    )
    new_finding = hook_output.advise(
        "PreToolUse",
        ["w"],
        once_key="file.py:finding-2",
        payload=_payload(project, agent_id="a"),
    )
    other_session = hook_output.advise(
        "PreToolUse",
        ["w"],
        once_key="file.py:finding-1",
        payload=_payload(project, session_id="s2", agent_id="a"),
    )

    assert [first, repeat, other_agent, new_finding, other_session] == [
        True,
        False,
        True,
        True,
        True,
    ]


def _clock_at(monkeypatch: pytest.MonkeyPatch, moment: datetime) -> None:
    """Make `hook_output` read `moment` as the current time."""

    class _Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment

    monkeypatch.setattr(hook_output, "datetime", _Frozen)


def _advise_daily(project: Path, session_id: str, agent_id: str) -> bool:
    return hook_output.advise(
        "PostToolUse",
        ["w"],
        once_key="update",
        daily=True,
        payload=_payload(project, session_id=session_id, agent_id=agent_id),
    )


def test_a_daily_key_ignores_session_and_agent(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clock_at(monkeypatch, datetime(2026, 12, 1, 23, 59, tzinfo=timezone.utc))

    assert [
        _advise_daily(project, "s1", "a"),
        _advise_daily(project, "s2", "b"),
        _advise_daily(project, "s1", "a"),
    ] == [True, False, False]


def test_a_daily_key_is_delivered_again_the_next_day(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    today = datetime(2026, 12, 1, 23, 59, tzinfo=timezone.utc)
    _clock_at(monkeypatch, today)
    first = _advise_daily(project, "s1", "a")
    same_day = _advise_daily(project, "s1", "a")

    _clock_at(monkeypatch, today + timedelta(minutes=2))
    next_day = _advise_daily(project, "s1", "a")
    next_day_again = _advise_daily(project, "s1", "a")

    assert [first, same_day, next_day, next_day_again] == [True, False, True, False]


def test_without_a_once_key_a_finding_always_repeats(project: Path) -> None:
    results = [
        hook_output.advise("PreToolUse", ["w"], payload=_payload(project))
        for _ in range(2)
    ]

    assert results == [True, True]


def test_state_that_cannot_be_written_never_loses_the_warning(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state_dir = project / ".claude" / "memory" / "hook-advice"
    state_dir.parent.mkdir(parents=True)
    state_dir.write_text("a file where the directory should be", encoding="utf-8")

    results = [
        hook_output.advise("PreToolUse", ["w"], once_key="k", payload=_payload(project))
        for _ in range(2)
    ]

    assert results == [True, True]
    assert capsys.readouterr().err == ""


def test_state_that_cannot_be_read_never_loses_the_warning(project: Path) -> None:
    payload = _payload(project)
    assert hook_output.advise("PreToolUse", ["w"], once_key="k", payload=payload)
    state_file = next((project / ".claude" / "memory" / "hook-advice").glob("*.json"))
    state_file.write_text("{not json", encoding="utf-8")

    assert hook_output.advise("PreToolUse", ["w"], once_key="k", payload=payload)
    assert not hook_output.advise("PreToolUse", ["w"], once_key="k", payload=payload)


def test_a_run_that_blocks_appends_pending_warnings_to_stderr_only(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.advise("PreToolUse", ["WARNING: heads up."])

    exit_code = hook_output.block(["BLOCKED: no."], user_remedy=True)

    captured = capsys.readouterr()
    assert exit_code == 2
    assert captured.out == "BLOCKED: no.\n"
    assert captured.err == (
        "BLOCKED: no.\nAsk the user. Do not lift this guard yourself.\nWARNING: heads up.\n"
    )


def test_a_suppressed_warning_is_not_added_to_a_block(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = _payload(project)
    hook_output.advise(
        "PreToolUse", ["WARNING: heads up."], once_key="k", payload=payload
    )
    hook_output.emit_advice()
    capsys.readouterr()

    hook_output.advise(
        "PreToolUse", ["WARNING: heads up."], once_key="k", payload=payload
    )
    hook_output.block(["BLOCKED: no."])

    assert capsys.readouterr().err == "BLOCKED: no.\n"


def test_a_block_clears_the_pending_warnings(
    capsys: pytest.CaptureFixture[str],
) -> None:
    hook_output.advise("PreToolUse", ["WARNING: heads up."])
    hook_output.block(["BLOCKED: no."])
    capsys.readouterr()

    hook_output.emit_advice()

    assert capsys.readouterr().out == ""
