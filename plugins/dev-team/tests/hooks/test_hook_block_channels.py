"""Block-channel gate for the registered hooks.

Every hook in either registration file must be declared in
`hook_cases.REGISTRY`. Every declared block case must exit 2 with exactly its
block message on stderr, keep any stdout message unchanged, and address a guard
lifting remedy to the user. Every hook that can block also has an allowed call
that writes nothing to stderr.

A hook declared `NEVER_BLOCKS` must not import the block writer from `hook_output`:
`block`, `BLOCK_EXIT_CODE`, a star import, or the module itself. Importing the warning
helpers `advise` and `emit_advice` is fine. It also must not write a literal 2 where an exit code goes: a return value, the
first item of a returned tuple, a value assigned to an exit-code name, or the
argument of `sys.exit`, `exit`, `os._exit` or `SystemExit`. Each side of a
conditional expression and each operand of `and` or `or` counts as such a value.
An exit-code name has `code`, `exit`, `rc` or `returncode` among its
`_`-separated words. A literal 2 anywhere else, such as `indent=2` or
`argv[2:]`, passes.

A hook with block cases must not return a bare literal 2 or `BLOCK_EXIT_CODE`, or
pass either to an exit function, so that it blocks through `hook_output.block()`. The one exception is
the `block` function that `stryker_xunit_shim_guard.py` defines for when
`hooks/lib` cannot be imported. This second check allows a 2 inside a returned
tuple and a 2 assigned to an exit-code name.

Computed values escape both source checks: another name, arithmetic, or the result of a
call. So do an exit function under another name, and any module other than
`hook_output` that the hook imports, because each check reads only the hook's own
file. A blocking hook can therefore still exit 2 without writing a reason, through
a tuple or a name that holds 2, on a path that has no block case.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import sys
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from hook_cases import (  # type: ignore[import-not-found]
    ALLOW_STATES,
    HOOKS_DIR,
    PLUGIN_ROOT,
    REGISTRY,
    BlockCase,
    HookResult,
    Invocation,
    Sandbox,
)

# Literal on purpose, like the baselines: never imported from the hooks.
_USER_REMEDY_LINE = "Ask the user. Do not lift this guard yourself."

_REGISTRATION_FILES = (
    PLUGIN_ROOT / "hooks" / "hooks.json",
    PLUGIN_ROOT / "settings.json",
)
_HOOKS_PATH_RE = re.compile(r"hooks/([\w./-]+\.(?:py|sh))")
_LAUNCHER = "py.sh"

# Literal on purpose too: the gate's own statement of the blocking exit code.
BLOCK_EXIT_CODE = 2
_BLOCK_WRITER_MODULE = "hook_output"
_BLOCK_WRITER_NAMES = frozenset({"block", "BLOCK_EXIT_CODE", "*"})
_EXIT_CALLS = frozenset({"SystemExit", "exit", "os._exit", "sys.exit"})
_EXIT_CODE_NAME_WORDS = frozenset({"code", "exit", "rc", "returncode"})
_NEVER_BLOCKING_HOOKS = sorted(hook for hook, cases in REGISTRY.items() if not cases)
_BLOCKING_HOOKS = sorted(hook for hook, cases in REGISTRY.items() if cases)
# This hook defines its own `block()` for when `hooks/lib` cannot be imported.
_FALLBACK_BLOCK_HOOK = "stryker_xunit_shim_guard.py"


def _hook_script(command: str) -> str:
    """The one hook a registration command runs, as a path under `hooks/`."""
    scripts = [s for s in _HOOKS_PATH_RE.findall(command) if s != _LAUNCHER]
    if len(scripts) != 1:
        raise ValueError(f"expected one hook script in command: {command!r}")
    return scripts[0]


def _registered_hooks(registration: Path) -> set[str]:
    events = json.loads(registration.read_text(encoding="utf-8"))["hooks"]
    return {
        _hook_script(hook["command"])
        for groups in events.values()
        for group in groups
        for hook in group["hooks"]
    }


def _undeclared_hooks(registration: Path) -> list[str]:
    return sorted(_registered_hooks(registration) - REGISTRY.keys())


def _expected_stderr(case: BlockCase) -> str:
    """The case message as whole lines, then the ask-the-user line when the
    case is a user remedy."""
    ending = "" if case.message.endswith("\n") else "\n"
    remedy = f"{_USER_REMEDY_LINE}\n" if case.user_remedy else ""
    return f"{case.message}{ending}{remedy}"


def _assert_block_channels(hook: str, case: BlockCase, result: HookResult) -> None:
    label = f"{hook} [{case.name}]"

    assert result.returncode == BLOCK_EXIT_CODE, f"{label}: {result.stderr}"
    assert result.stdout == (case.message if case.on_stdout else ""), label
    assert result.stderr == _expected_stderr(case), (
        f"{label}: stderr is not exactly the block reason"
    )


def _branches(expression: ast.expr) -> Iterator[ast.expr]:
    """Each value a conditional or boolean expression can yield; any other
    expression is its own only branch."""
    if isinstance(expression, ast.IfExp):
        yield from _branches(expression.body)
        yield from _branches(expression.orelse)
    elif isinstance(expression, ast.BoolOp):
        for operand in expression.values:
            yield from _branches(operand)
    else:
        yield expression


def _returned_codes(value: ast.expr) -> Iterator[ast.expr]:
    """A returned value, or the first item of a returned tuple."""
    for branch in _branches(value):
        if isinstance(branch, ast.Tuple) and branch.elts:
            yield from _branches(branch.elts[0])
        else:
            yield branch


def _names_an_exit_code(target: ast.expr) -> bool:
    if isinstance(target, ast.Name):
        name = target.id
    elif isinstance(target, ast.Attribute):
        name = target.attr
    else:
        return False
    return not _EXIT_CODE_NAME_WORDS.isdisjoint(name.lower().split("_"))


def _assigned_codes(target: ast.expr, value: ast.expr) -> Iterator[ast.expr]:
    """The values assigned to exit-code names, pairing tuples item by item."""
    for branch in _branches(value):
        if isinstance(target, ast.Tuple) and isinstance(branch, ast.Tuple):
            for item_target, item in zip(target.elts, branch.elts, strict=False):
                yield from _assigned_codes(item_target, item)
        elif _names_an_exit_code(target):
            yield branch


def _exit_code_expressions(node: ast.AST) -> Iterator[ast.expr]:
    """The expressions `node` uses as an exit code."""
    if isinstance(node, ast.Return) and node.value is not None:
        yield from _returned_codes(node.value)
    elif isinstance(node, ast.Assign):
        for target in node.targets:
            yield from _assigned_codes(target, node.value)
    elif isinstance(node, ast.AnnAssign) and node.value is not None:
        yield from _assigned_codes(node.target, node.value)
    else:
        yield from _exit_call_arguments(node)


def _exit_call_arguments(node: ast.AST) -> Iterator[ast.expr]:
    """The values `node` passes to an exit function."""
    if isinstance(node, ast.Call) and ast.unparse(node.func) in _EXIT_CALLS:
        for argument in node.args:
            yield from _branches(argument)


def _is_literal_blocking_code(expression: ast.expr) -> bool:
    # `2.0` equals 2 but does not exit 2, so the type must match too.
    return (
        isinstance(expression, ast.Constant)
        and type(expression.value) is int
        and expression.value == BLOCK_EXIT_CODE
    )


def _is_blocking_code_name(expression: ast.expr) -> bool:
    name = getattr(expression, "id", getattr(expression, "attr", None))
    return name == "BLOCK_EXIT_CODE"


def _literal_blocking_exit_lines(source: str) -> list[int]:
    return sorted(
        {
            expression.lineno
            for node in ast.walk(ast.parse(source))
            for expression in _exit_code_expressions(node)
            if _is_literal_blocking_code(expression)
        }
    )


def _bare_exit_codes(node: ast.AST) -> Iterator[ast.expr]:
    """The values `node` returns as they are, or passes to an exit function. A
    returned tuple stays whole, so its first item is not one of them."""
    if isinstance(node, ast.Return) and node.value is not None:
        yield from _branches(node.value)
    else:
        yield from _exit_call_arguments(node)


def _bare_blocking_exit_lines(source: str) -> set[int]:
    return {
        expression.lineno
        for node in ast.walk(ast.parse(source))
        for expression in _bare_exit_codes(node)
        if _is_literal_blocking_code(expression) or _is_blocking_code_name(expression)
    }


def _fallback_block_lines(source: str) -> set[int]:
    """The lines of each `block` function defined in an `except` handler."""
    return {
        line
        for handler in ast.walk(ast.parse(source))
        if isinstance(handler, ast.ExceptHandler)
        for statement in handler.body
        if isinstance(statement, ast.FunctionDef) and statement.name == "block"
        for line in range(statement.lineno, statement.end_lineno + 1)
    }


def _assert_no_bare_blocking_exit(hook: str, script: Path) -> None:
    source = script.read_text(encoding="utf-8")
    allowed = _fallback_block_lines(source) if hook == _FALLBACK_BLOCK_HOOK else set()
    lines = sorted(_bare_blocking_exit_lines(source) - allowed)
    assert lines == [], (
        f"{hook} blocks with a bare exit code on lines {lines}; return block() from "
        f"{_BLOCK_WRITER_MODULE} instead"
    )


def _imports_block_writer(node: ast.AST) -> bool:
    """Whether an import statement brings in the module `hook_output`, or the
    block writer's `block` or `BLOCK_EXIT_CODE` from it."""
    if isinstance(node, ast.Import):
        return any(
            _BLOCK_WRITER_MODULE in alias.name.split(".") for alias in node.names
        )
    if isinstance(node, ast.ImportFrom):
        names = {alias.name for alias in node.names}
        from_writer = _BLOCK_WRITER_MODULE in (node.module or "").split(".")
        return _BLOCK_WRITER_MODULE in names or (
            from_writer and not names.isdisjoint(_BLOCK_WRITER_NAMES)
        )
    return False


def _block_writer_import_lines(source: str) -> list[int]:
    return sorted(
        node.lineno
        for node in ast.walk(ast.parse(source))
        if _imports_block_writer(node)
    )


def _assert_never_blocks(hook: str, script: Path) -> None:
    source = script.read_text(encoding="utf-8")
    lines = _literal_blocking_exit_lines(source)
    assert lines == [], (
        f"{hook} is declared NEVER_BLOCKS but uses a literal 2 as an exit code "
        f"on lines {lines}"
    )
    imports = _block_writer_import_lines(source)
    assert imports == [], (
        f"{hook} is declared NEVER_BLOCKS but imports the block writer from "
        f"{_BLOCK_WRITER_MODULE} on lines {imports}"
    )


def _registration_with(tmp_path: Path, command: str) -> Path:
    registration = tmp_path / "hooks.json"
    group = {"matcher": "Bash", "hooks": [{"type": "command", "command": command}]}
    registration.write_text(
        json.dumps({"hooks": {"PreToolUse": [group]}}), encoding="utf-8"
    )
    return registration


@pytest.mark.parametrize("registration", _REGISTRATION_FILES, ids=lambda p: p.name)
def test_every_registered_hook_is_declared(registration: Path) -> None:
    assert _undeclared_hooks(registration) == [], (
        f"declare these hooks of {registration.name} in hook_cases.REGISTRY"
    )


def test_every_declared_hook_is_registered() -> None:
    registered = set().union(*map(_registered_hooks, _REGISTRATION_FILES))

    assert sorted(REGISTRY.keys() - registered) == []


@pytest.mark.parametrize(
    "command",
    [
        'sh "${CLAUDE_PLUGIN_ROOT}/hooks/py.sh" "${CLAUDE_PLUGIN_ROOT}/hooks/new_guard.py"',
        "sh hooks/py.sh hooks/new_guard.py",
    ],
    ids=["plugin-form", "settings-form"],
)
def test_an_undeclared_hook_is_named(tmp_path: Path, command: str) -> None:
    registration = _registration_with(tmp_path, command)

    assert _undeclared_hooks(registration) == ["new_guard.py"]


@pytest.mark.parametrize(
    "command",
    [
        "echo hello",
        "sh hooks/py.sh",
        "sh hooks/py.sh hooks/first.py hooks/second.py",
    ],
    ids=["no-hook-path", "launcher-only", "two-hooks"],
)
def test_a_command_without_exactly_one_hook_script_is_rejected(
    tmp_path: Path, command: str
) -> None:
    registration = _registration_with(tmp_path, command)

    with pytest.raises(ValueError, match=re.escape(repr(command))):
        _registered_hooks(registration)


@pytest.mark.parametrize(
    ("hook", "case"),
    [
        pytest.param(hook, case, id=f"{hook.removesuffix('.py')}:{case.name}")
        for hook, cases in REGISTRY.items()
        for case in cases
    ],
)
def test_block_case_explains_itself_on_its_channels(
    hook: str, case: BlockCase, tmp_path: Path
) -> None:
    sandbox = Sandbox(tmp_path)

    result = sandbox.run(hook, case.arrange(sandbox))

    _assert_block_channels(hook, case, result)
    assert sandbox.blocked_rules() == (
        [case.matched_rule] if case.matched_rule else []
    ), f"{hook} [{case.name}]: the ledger must match `matched_rule`"


def test_a_stdout_only_block_fails_the_gate_naming_hook_and_case(
    tmp_path: Path,
) -> None:
    hooks_dir = tmp_path / "hooks"
    hooks_dir.mkdir()
    (hooks_dir / "print_only.py").write_text(
        "import sys\nprint('BLOCKED: no.')\nsys.exit(2)\n", encoding="utf-8"
    )
    case = BlockCase(
        rule="print-only",
        arrange=lambda _sandbox: Invocation({}, hooks_dir=hooks_dir),
        message="BLOCKED: no.\n",
    )
    sandbox = Sandbox(tmp_path / "sandbox")
    result = sandbox.run("print_only.py", case.arrange(sandbox))

    with pytest.raises(AssertionError, match=r"print_only\.py \[print-only\]: stderr "):
        _assert_block_channels("print_only.py", case, result)


@pytest.mark.parametrize(
    "written",
    [
        "BLOCKED: no.\nWhy.\nTry again.\n",
        "Notice.\nBLOCKED: no.\nWhy.\n",
        "Why.\nBLOCKED: no.\n",
        "BLOCKED: no.\nWhy.\n\n",
        "BLOCKED: no.\nWhy.",
        f"BLOCKED: no.\nWhy.\n{_USER_REMEDY_LINE}\n",
    ],
    ids=[
        "line-after",
        "line-before",
        "reordered",
        "extra-newline",
        "no-final-newline",
        "unrequested-remedy",
    ],
)
def test_stderr_that_is_not_exactly_the_block_reason_fails_the_gate(
    written: str,
) -> None:
    case = BlockCase(
        rule="planted",
        arrange=lambda _sandbox: Invocation({}),
        message="BLOCKED: no.\nWhy.\n",
        on_stdout=False,
    )

    with pytest.raises(AssertionError, match=r"planted\.py \[planted\]: stderr "):
        _assert_block_channels("planted.py", case, HookResult(2, "", written))


@pytest.mark.parametrize("hook", _NEVER_BLOCKING_HOOKS)
def test_a_never_blocking_hook_writes_no_literal_blocking_exit_code(hook: str) -> None:
    _assert_never_blocks(hook, HOOKS_DIR / hook)


def test_a_literal_blocking_exit_code_fails_the_gate_naming_hook_and_line(
    tmp_path: Path,
) -> None:
    script = tmp_path / "planted.py"
    script.write_text("def main():\n    return 2\n", encoding="utf-8")

    with pytest.raises(AssertionError, match=r"planted\.py .* on lines \[2\]"):
        _assert_never_blocks("planted.py", script)


@pytest.mark.parametrize(
    "statement",
    [
        "return 2",
        "return 2, lines",
        "return 0 if ok else 2",
        "return (2, lines) if ok else (0, [])",
        "return (2 if ok else 0), lines",
        "exit_code = 2",
        "rc = 2",
        "returncode = 2",
        "self.exit_code = 2",
        "EXIT_BLOCK: int = 2",
        "status = exit_code = 2",
        "exit_code, lines = 2, []",
        "exit_code, lines = (2, lines) if ok else (0, [])",
        "sys.exit(2)",
        "sys.exit(0 if ok else 2)",
        "exit(2)",
        "os._exit(2)",
        "raise SystemExit(2)",
        "return rc or 2",
        "sys.exit(main() or 2)",
    ],
)
def test_the_source_check_reports_a_literal_blocking_exit_code(statement: str) -> None:
    source = f"def main(self, ok, lines):\n    {statement}\n"

    assert _literal_blocking_exit_lines(source) == [2]


@pytest.mark.parametrize(
    "statement",
    [
        "from hook_output import block",
        "import hook_output",
        "from lib import hook_output",
        "from lib.hook_output import block",
        "from hook_output import advise, BLOCK_EXIT_CODE",
        "from hook_output import *",
    ],
)
def test_a_never_blocking_hook_that_imports_the_block_writer_fails_the_gate(
    statement: str, tmp_path: Path
) -> None:
    script = tmp_path / "planted.py"
    script.write_text(
        f"{statement}\ndef main(lines):\n    return block(lines)\n", encoding="utf-8"
    )

    with pytest.raises(
        AssertionError, match=r"planted\.py .* imports the block writer .* \[1\]"
    ):
        _assert_never_blocks("planted.py", script)


@pytest.mark.parametrize(
    "statement",
    [
        "from hook_output import advise, emit_advice",
        "from lib.hook_output import emit_json",
    ],
)
def test_a_never_blocking_hook_may_import_the_warning_helpers(
    statement: str, tmp_path: Path
) -> None:
    script = tmp_path / "planted.py"
    script.write_text(f"{statement}\n", encoding="utf-8")

    _assert_never_blocks("planted.py", script)


@pytest.mark.parametrize(
    "statement",
    [
        "return 0",
        "return",
        "return lines, 2",
        "return 2.0",
        "return lines[2:]",
        "return len(lines) == 2",
        "count = 2",
        "decode_count = 2",
        "exit_code, retries = 0, 2",
        "index += 2",
        "dump(lines, indent=2)",
        "severity = {'deny': 2}",
    ],
)
def test_the_source_check_passes_a_two_that_is_not_an_exit_code(statement: str) -> None:
    source = f"def main(lines):\n    {statement}\n"

    assert _literal_blocking_exit_lines(source) == []


@pytest.mark.parametrize(
    "statement",
    [
        "return BLOCKED",
        "return 1 + 1",
        "return refuse(lines)",
        "exit_code = int('2')",
        "sys.exit(main())",
        "raise SystemExit(code)",
        "bail(2)",
    ],
)
def test_a_computed_blocking_exit_code_escapes_the_source_check(statement: str) -> None:
    source = f"def main(lines):\n    {statement}\n"

    assert _literal_blocking_exit_lines(source) == []


@pytest.mark.parametrize("hook", _BLOCKING_HOOKS)
def test_a_blocking_hook_writes_no_bare_blocking_exit_code(hook: str) -> None:
    _assert_no_bare_blocking_exit(hook, HOOKS_DIR / hook)


@pytest.mark.parametrize(
    "statement",
    [
        "return 2",
        "return 0 if ok else 2",
        "sys.exit(2)",
        "raise SystemExit(2)",
        "return BLOCK_EXIT_CODE",
        "return hook_output.BLOCK_EXIT_CODE",
    ],
)
def test_a_bare_blocking_exit_fails_the_gate_naming_hook_and_line(
    statement: str, tmp_path: Path
) -> None:
    script = tmp_path / "planted.py"
    script.write_text(f"def main(ok):\n    {statement}\n", encoding="utf-8")

    with pytest.raises(AssertionError, match=r"planted\.py .* on lines \[2\]"):
        _assert_no_bare_blocking_exit("planted.py", script)


@pytest.mark.parametrize(
    "statement",
    [
        "return 2, lines",
        "return (2, lines) if ok else (0, [])",
        "return block(lines)",
    ],
)
def test_a_tuple_or_writer_return_passes_the_blocking_hook_check(
    statement: str, tmp_path: Path
) -> None:
    script = tmp_path / "planted.py"
    script.write_text(f"def main(ok, lines):\n    {statement}\n", encoding="utf-8")

    _assert_no_bare_blocking_exit("planted.py", script)


_PLANTED_FALLBACK = """try:
    from hook_output import block
except ImportError:

    def block(lines):
        return 2
"""


def test_the_fallback_block_is_rejected_outside_the_shim_guard(
    tmp_path: Path,
) -> None:
    script = tmp_path / "planted.py"
    script.write_text(_PLANTED_FALLBACK, encoding="utf-8")

    with pytest.raises(AssertionError, match=r"planted\.py .* on lines \[6\]"):
        _assert_no_bare_blocking_exit("planted.py", script)


@pytest.mark.parametrize(
    "outside_the_fallback",
    [
        "def main():\n    return 2\n",
        "def block(lines):\n    return 2\n",
    ],
    ids=["another-function", "block-outside-the-import-fallback"],
)
def test_the_shim_guard_allows_only_its_fallback_block(
    outside_the_fallback: str, tmp_path: Path
) -> None:
    script = tmp_path / "planted.py"
    script.write_text(_PLANTED_FALLBACK + outside_the_fallback, encoding="utf-8")

    with pytest.raises(AssertionError, match=r"on lines \[8\]"):
        _assert_no_bare_blocking_exit(_FALLBACK_BLOCK_HOOK, script)


def test_every_blocking_hook_has_an_allow_state() -> None:
    blocking = {hook for hook, cases in REGISTRY.items() if cases}

    assert ALLOW_STATES.keys() == blocking


@pytest.mark.parametrize("hook", sorted(ALLOW_STATES))
def test_an_allowed_call_stays_quiet_on_stderr(hook: str, tmp_path: Path) -> None:
    sandbox = Sandbox(tmp_path)

    result = sandbox.run(hook, ALLOW_STATES[hook](sandbox))

    assert (result.returncode, result.stderr) == (0, "")


def _run_without_hooks_lib(hook: str, case: BlockCase, tmp_path: Path) -> HookResult:
    """Run `case` from a copy of the hooks directory that has no `lib/`."""
    sandbox = Sandbox(tmp_path)
    invocation = case.arrange(sandbox)
    hooks_dir = sandbox.copy_hooks(tmp_path / "plugin-without-lib")
    shutil.rmtree(hooks_dir / "lib")
    return sandbox.run(hook, replace(invocation, hooks_dir=hooks_dir))


@pytest.mark.parametrize("rule", ["shim-exists", "version-unknown"])
def test_shim_guard_without_hooks_lib_still_explains_its_block(
    rule: str, tmp_path: Path
) -> None:
    hook = "stryker_xunit_shim_guard.py"
    case = next(case for case in REGISTRY[hook] if case.rule == rule)

    result = _run_without_hooks_lib(hook, case, tmp_path)

    _assert_block_channels(hook, case, result)


@pytest.mark.parametrize(
    "hook",
    ["internal_double_gate.py", "pre_commit_knowledge_index.py", "pre_pr_review.py"],
)
def test_a_gate_without_hooks_lib_fails_open_silently(
    hook: str, tmp_path: Path
) -> None:
    result = _run_without_hooks_lib(hook, REGISTRY[hook][0], tmp_path)

    assert result == HookResult(0, "", "")


@pytest.mark.parametrize(
    "variable",
    ["PR_GATE_BYPASS_REASON", "DEV_TEAM_GUARD_OVERRIDE", "GIT_DIR"],
)
def test_sandbox_drops_ambient_variables_that_steer_hooks(
    variable: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(variable, "1")
    (tmp_path / "env_probe.py").write_text(
        "import json, os\nprint(json.dumps(sorted(os.environ)))\n", encoding="utf-8"
    )
    sandbox = Sandbox(tmp_path / "sandbox")

    result = sandbox.run("env_probe.py", Invocation({}, hooks_dir=tmp_path))

    child_variables = json.loads(result.stdout)
    assert "PATH" in child_variables
    assert variable not in child_variables
