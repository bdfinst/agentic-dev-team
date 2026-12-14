"""Validate a request to add a hook to the `dev-team` plugin, and scaffold it.

`check` reads the request and refuses it, before anything is written, when it
cannot be scaffolded. A refusal prints `REFUSED <cause code>: <detail>
[reason=<token>]` on stderr and exits 1. Every cause code is a key of `CAUSES`.
The token names the exact condition and stays the same when the wording of the
detail changes; read it, not the prose.

Registry rows go into dict literals: `prepare_rows` finds each assignment with
`ast`, places the row, and chains every row of one file on one in-memory buffer;
`verify_imports` imports the unmodified and the changed source of each file. For
a request `validate` runs the same steps `scaffold` does, without the write, so
every refusal fires before the first write.

`scaffold` writes an advisory or a blocking hook, its unit test, both
registrations, and its registry rows. A blocking hook gets a placeholder block
case, an allowed-state row, and a crash row; `--user-remedy` marks a block whose
reason names a way to lift the guard. It plans every file in memory first, so a refusal writes nothing,
then puts back a hook that a killed proof left broken, then writes. It holds the
original bytes of each file it replaces, and on any write failure restores them
and removes the files it created. A process that is killed part way through the
writes leaves the files it had written: there is no crash-recovery journal. A
failed restore is reported, with the files left changed, and exits non-zero.

The matcher is passed through to the registrations. `Bash` gets the plain-command
arrange helper (`_plain_command`) in its warning row; any other matcher gets the
file-write one (`_source_write`). An empty or blank matcher is refused.

`prove` shows that a hook's channel gate can fail. It checks the name and the
event, as `check` does, before it reads or writes anything. It breaks the hook
(an advisory hook's warning goes to a bare print; a blocking hook's block call
becomes a print that exits 0), runs the gate and requires it to fail, restores the hook's original bytes, runs
the gate again and requires it to pass, and only then prints `PROOF:`. A copy of
the original sits next to the hook while it is broken; `prove` and `scaffold` put
a leftover copy back before they write, so a killed proof is repaired by the
next run. A leftover copy goes back only when the hook is still the proof's
broken form of it; a hook that was edited, deleted, or already restored is left
alone and the stale copy is removed. A refused proof prints `NOT PROVEN:
<detail> [reason=<token>]` and exits 1. A proof or repair that cannot put a file
back prints `FAILED ...; these files were left changed: <paths>` and exits 1.

Known limitations:

- Nothing locks against a `prove` or `scaffold` that runs at the same time as
  another on one tree.
- The broken hook is live in the shared tree while a proof runs, so anything
  that runs the hook then sees the broken form.
- A process killed with SIGKILL can leave a `.<name>.<pid>.tmp` dotfile beside
  the file it was writing.

`registration_edits` adds the hook to both registration files: it appends to
the group with the request's matcher, or appends a group to the event's list. It
refuses when either file is not what `json.dumps(indent=2)` would write, so no
line is reformatted. The one line it changes is the previous last item of an
edited list, which gains a trailing comma.

Stdlib only. The contract a hook honors is `docs/python-hook-contract.md`.
"""

from __future__ import annotations

import argparse
import ast
import json
import keyword
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

PLUGIN = "dev-team"
PRE_TOOL_USE, POST_TOOL_USE = "PreToolUse", "PostToolUse"
EVENTS = (PRE_TOOL_USE, POST_TOOL_USE)
ADVISORY, BLOCKING = "advisory", "blocking"
PASSED, FAILED, ERROR = "PASSED", "FAILED", "ERROR"
_HOOK_NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]*")

SKILL_DIR = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = Path(__file__).resolve().parents[4]
TEMPLATES = SKILL_DIR / "templates"
HOOK_FILE_MODE = 0o755
IMPORT_TIMEOUT_SECONDS = 120
OUTPUT_TAIL_CHARS = 2000

Write = Callable[[Path, bytes], None]

CAUSES = {
    "invalid-name": "the hook name must be a snake_case identifier",
    "unknown-plugin": "no such plugin under plugins/",
    "no-shared-hook-library": (
        f"only {PLUGIN} has the shared hook library; other plugins cannot be scaffolded"
    ),
    "unsupported-event": f"the event must be one of {', '.join(EVENTS)}",
    "invalid-matcher": "the matcher must not be empty",
    "unsupported-filter": "an `if` filter needs probe evidence and is not supported",
    "duplicate-hook": "the hook already exists",
    "registry-unparseable": "a case registry or registration file cannot be edited safely",
}

# Each registry table: the test file that holds it, and how its keys spell a
# hook (`name.py` or the bare `name`). A row goes before the first key that
# sorts after its own, or last when none does. That is sorted order in a sorted
# table. `_WARNING_CASES` and `_POST_TOOL_USE_WARNING_CASES` are not sorted, so
# a row there lands before whichever existing key sorts after it, and may land
# first.
TABLES = {
    "REGISTRY": ("hook_cases.py", ".py"),
    "ALLOW_STATES": ("hook_cases.py", ".py"),
    "_WARNING_CASES": ("hook_cases.py", ".py"),
    "_POST_TOOL_USE_WARNING_CASES": ("hook_cases.py", ".py"),
    "_SILENT_HOOKS": ("hook_cases.py", ".py"),
    "_DISPOSITION_ROWS": ("test_hook_warning_channels.py", ".py"),
    "_CRASH_ROWS": ("test_hook_fail_open_wiring.py", ""),
}


class Refusal(Exception):
    """A request that cannot be scaffolded. `code` is a key of `CAUSES`;
    `reason` names the exact condition and is stable where `message` is prose."""

    def __init__(self, code: str, detail: str = "", reason: str = "") -> None:
        self.code = code
        self.reason = reason
        self.message = f"{CAUSES[code]}: {detail}" if detail else CAUSES[code]
        super().__init__(f"{code}: {self.message}")


class Unrestored(RuntimeError):
    """A write failed and the files in `paths` could not be put back."""

    def __init__(self, failure: BaseException, paths: list[str]) -> None:
        self.failure, self.paths = failure, paths
        super().__init__(f"{failure!r}; could not restore {', '.join(paths)}")


@dataclass(frozen=True)
class Request:
    plugin: str
    name: str
    event: str
    matcher: str
    disposition: str
    filter: str | None = None
    user_remedy: bool = False


def plugin_dir(root: Path) -> Path:
    return root / "plugins" / PLUGIN


def registration_files(root: Path) -> tuple[Path, Path]:
    return plugin_dir(root) / "hooks" / "hooks.json", plugin_dir(root) / "settings.json"


def table_file(root: Path, target: str) -> Path:
    return plugin_dir(root) / "tests" / "hooks" / TABLES[target][0]


def table_key(target: str, name: str) -> str:
    return f"{name}{TABLES[target][1]}"


def find_table(tree: ast.Module, target: str) -> ast.Dict:
    """The dict literal assigned to module-level `target`, whose keys are all
    string constants. Refuses when it is missing or computed."""
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names = [node.target.id]
        else:
            continue
        if target not in names:
            continue
        value = node.value
        if not isinstance(value, ast.Dict):
            raise Refusal(
                "registry-unparseable",
                f"{target} is not a dict literal",
                f"table-not-a-dict:{target}",
            )
        for key in value.keys:
            if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
                raise Refusal(
                    "registry-unparseable",
                    f"{target} has a key that is not a string",
                    f"table-key-not-a-string:{target}",
                )
        return value
    raise Refusal(
        "registry-unparseable",
        f"{target} is not assigned at module level",
        f"table-missing:{target}",
    )


def read_source(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except OSError as exc:
        raise Refusal(
            "registry-unparseable", f"{path.name}: {exc}", f"unreadable:{path.name}"
        ) from exc
    except UnicodeDecodeError as exc:
        raise Refusal(
            "registry-unparseable", f"{path.name}: {exc}", f"not-utf8:{path.name}"
        ) from exc


def parse_source(path: Path) -> tuple[str, ast.Module]:
    source = read_source(path)
    try:
        return source, ast.parse(source)
    except (SyntaxError, ValueError) as exc:
        raise Refusal(
            "registry-unparseable", f"{path.name}: {exc}", f"not-python:{path.name}"
        ) from exc


def table_keys(root: Path) -> dict[str, set[str]]:
    trees: dict[Path, ast.Module] = {}
    keys: dict[str, set[str]] = {}
    for target in TABLES:
        path = table_file(root, target)
        if path not in trees:
            trees[path] = parse_source(path)[1]
        keys[target] = {k.value for k in find_table(trees[path], target).keys}
    return keys


def _commands(node: object) -> Iterator[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "command" and isinstance(value, str):
                yield value
            else:
                yield from _commands(value)
    elif isinstance(node, list):
        for item in node:
            yield from _commands(item)


def registers(path: Path, name: str) -> bool:
    try:
        commands = list(_commands(json.loads(read_source(path))))
    except ValueError as exc:
        raise Refusal(
            "registry-unparseable", f"{path.name}: {exc}", f"not-json:{path.name}"
        ) from exc
    suffix = f"hooks/{name}.py"
    return any(
        token.strip('"').endswith(suffix)
        for command in commands
        for token in command.split()
    )


# The command each registration file holds, in `registration_files` order.
_COMMAND_FORMS = (
    'sh "${{CLAUDE_PLUGIN_ROOT}}/hooks/py.sh" "${{CLAUDE_PLUGIN_ROOT}}/hooks/{name}.py"',
    "sh hooks/py.sh hooks/{name}.py",
)


def _load_exact(path: Path) -> dict:
    """The JSON object in `path`, which must be exactly what `json.dumps` with
    `indent=2` writes for it, so that dumping an edit changes no other line."""
    text = read_source(path)
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise Refusal(
            "registry-unparseable", f"{path.name}: {exc}", f"not-json:{path.name}"
        ) from exc
    if json.dumps(data, indent=2) + "\n" != text:
        raise Refusal(
            "registry-unparseable",
            f"{path.name} is not formatted as json.dumps(indent=2) writes it",
            f"json-not-canonical:{path.name}",
        )
    return data


def _groups(data: object, event: str, path: Path) -> list[dict]:
    hooks = data.get("hooks") if isinstance(data, dict) else None
    groups = hooks.get(event) if isinstance(hooks, dict) else None
    if not isinstance(groups, list) or not all(
        isinstance(group, dict) and isinstance(group.get("hooks"), list)
        for group in groups
    ):
        raise Refusal(
            "registry-unparseable",
            f"{path.name} has no usable {event} list",
            f"no-event-list:{path.name}",
        )
    return groups


def registration_edits(request: Request, root: Path) -> dict[Path, str]:
    """`path -> new text` for both registration files. Reads only."""
    files = registration_files(root)
    loaded = {path: _load_exact(path) for path in files}
    layouts = {
        tuple(g.get("matcher") for g in _groups(data, request.event, path))
        for path, data in loaded.items()
    }
    if len(layouts) != 1:
        raise Refusal(
            "registry-unparseable",
            f"the registration files disagree on the {request.event} groups",
            "registration-groups-disagree",
        )
    edited: dict[Path, str] = {}
    for path, form in zip(files, _COMMAND_FORMS, strict=False):
        data = loaded[path]
        groups = _groups(data, request.event, path)
        entry = {"type": "command", "command": form.format(name=request.name)}
        group = next((g for g in groups if g.get("matcher") == request.matcher), None)
        if group is None:
            groups.append({"matcher": request.matcher, "hooks": [entry]})
        else:
            group["hooks"].append(entry)
        edited[path] = json.dumps(data, indent=2) + "\n"
    return edited


def hook_path(root: Path, name: str) -> Path:
    return plugin_dir(root) / "hooks" / f"{name}.py"


def unit_test_path(root: Path, name: str) -> Path:
    return plugin_dir(root) / "tests" / "hooks" / f"test_{name}.py"


def _check_name(name: str, root: Path) -> None:
    """Raise `Refusal` unless `name` can name a hook of the plugin under `root`.
    Reads only."""
    if not _HOOK_NAME_PATTERN.fullmatch(name):
        raise Refusal("invalid-name", repr(name), "not-snake-case")
    if keyword.iskeyword(name):
        raise Refusal("invalid-name", f"{name} is a keyword", "keyword")
    if name in sys.stdlib_module_names:
        raise Refusal(
            "invalid-name",
            f"{name} is a standard-library module; hooks run with hooks/ "
            "first on sys.path, so it would shadow the module for every hook",
            "stdlib-module",
        )
    if (plugin_dir(root) / "hooks" / "lib" / f"{name}.py").exists():
        raise Refusal(
            "invalid-name",
            f"{name} is a module in hooks/lib, which hooks import by name",
            "hooks-lib-module",
        )


def _check_event(event: str) -> None:
    if event not in EVENTS:
        raise Refusal("unsupported-event", repr(event), "event")


def _check_request(request: Request, root: Path) -> None:
    """Raise `Refusal` for the first condition on the request itself that stops
    a scaffold. Reads only."""
    _check_name(request.name, root)
    plugins = root / "plugins"
    known = (
        {p.name for p in plugins.iterdir() if p.is_dir()} if plugins.is_dir() else set()
    )
    if request.plugin not in known:
        raise Refusal("unknown-plugin", repr(request.plugin), "plugin-missing")
    if request.plugin != PLUGIN:
        raise Refusal("no-shared-hook-library", repr(request.plugin), "other-plugin")
    _check_event(request.event)
    if not request.matcher.strip():
        raise Refusal("invalid-matcher", repr(request.matcher), "empty-matcher")
    if request.filter is not None:
        raise Refusal("unsupported-filter", repr(request.filter), "if-filter")
    for existing in (hook_path(root, request.name), unit_test_path(root, request.name)):
        if existing.exists():
            raise Refusal(
                "duplicate-hook",
                f"{existing.name} exists",
                f"file-exists:{existing.name}",
            )
    for registration in registration_files(root):
        if registers(registration, request.name):
            raise Refusal(
                "duplicate-hook",
                f"registered in {registration.name}",
                f"registered:{registration.name}",
            )
    for target, keys in table_keys(root).items():
        if table_key(target, request.name) in keys:
            raise Refusal(
                "duplicate-hook", f"{target} has a row for it", f"row-exists:{target}"
            )


def validate(request: Request, root: Path) -> None:
    """Raise `Refusal` for the first condition that stops a scaffold, by
    planning every write of one. Reads only; writes nothing."""
    plan_scaffold(request, root)


PLACEHOLDER_WARNING = "{name}: placeholder warning. Replace it with the real finding."
PLACEHOLDER_BLOCK = (
    "[BLOCK] {name}: placeholder block. Replace it with the real reason.\n"
)
USER_REMEDY_LINE = "Ask the user. Do not lift this guard yourself.\n"

# The case helpers in `hook_cases.py` that arrange a call: a plain command for a
# `Bash` matcher, a file write for any other.
_BASH_ARRANGE_HELPER = "_plain_command"
_TOOL_ARRANGE_HELPER = "_source_write"


def _marker(name: str) -> str:
    """The text a call must carry for the placeholder condition to block it."""
    return f"{name}_placeholder"


def _block_case_row(key: str, request: Request) -> str:
    """The `REGISTRY` row of a blocking hook: one placeholder block case whose
    call carries the hook's marker, the way the template's condition expects."""
    marker = _marker(request.name)
    call = (
        f'_bash_call("{marker}")'
        if request.matcher == "Bash"
        else f'_write_call("src/{marker}.py")'
    )
    remedy = "        user_remedy=True,\n" if request.user_remedy else ""
    message = PLACEHOLDER_BLOCK.format(name=request.name)
    return (
        f"{key}: (\n"
        "    BlockCase(\n"
        '        rule="placeholder",\n'
        f"        arrange=lambda _sandbox: {call},\n"
        "        on_stdout=False,\n"
        f"{remedy}"
        f"        message={json.dumps(message)},\n"
        "    ),\n"
        "),"
    )


def row_text(target: str, request: Request) -> str:
    """The row for `request.name` in `target`, as source at indent 0. Reuses
    the helpers `hook_cases.py` already defines by name."""
    arrange = (
        _BASH_ARRANGE_HELPER if request.matcher == "Bash" else _TOOL_ARRANGE_HELPER
    )
    key = f'"{table_key(target, request.name)}"'
    if target == "REGISTRY":
        if request.disposition == BLOCKING:
            return _block_case_row(key, request)
        return f"{key}: NEVER_BLOCKS,"
    if target in ("ALLOW_STATES", "_SILENT_HOOKS"):
        return f"{key}: {arrange},"
    if target in ("_WARNING_CASES", "_POST_TOOL_USE_WARNING_CASES"):
        warning = PLACEHOLDER_WARNING.format(name=request.name)
        event = (
            f'        event="{POST_TOOL_USE}",\n'
            if request.event == POST_TOOL_USE
            else ""
        )
        return (
            f"{key}: (\n"
            "    NonBlockCase(\n"
            '        rule="placeholder",\n'
            f"        arrange={arrange},\n"
            f"        warning={json.dumps(warning)},\n"
            f"{event}"
            "    ),\n"
            "),"
        )
    if target == "_DISPOSITION_ROWS":
        return f'{key}: ("deliver",),'
    return f"{key}: CrashRow(),"


def registry_rows(request: Request) -> list[tuple[str, str, str]]:
    """`(target, key, row)` for each registry row the hook needs. A blocking
    hook is declared in `REGISTRY` and `ALLOW_STATES`, and has no warning or
    disposition row."""
    if request.disposition == BLOCKING:
        targets = ("REGISTRY", "ALLOW_STATES", "_CRASH_ROWS")
    else:
        warning_table = (
            "_WARNING_CASES"
            if request.event == PRE_TOOL_USE
            else "_POST_TOOL_USE_WARNING_CASES"
        )
        targets = ("REGISTRY", warning_table, "_DISPOSITION_ROWS", "_CRASH_ROWS")
    return [
        (target, table_key(target, request.name), row_text(target, request))
        for target in targets
    ]


def _split_at(line: str, column: int) -> tuple[str, str]:
    """Split `line` at an `ast` column, which counts UTF-8 bytes."""
    raw = line.encode("utf-8")
    return raw[:column].decode("utf-8"), raw[column:].decode("utf-8")


def _parse_text(source: str) -> ast.Module:
    try:
        return ast.parse(source)
    except (SyntaxError, ValueError) as exc:
        raise Refusal("registry-unparseable", str(exc), "not-python:candidate") from exc


def _row_line(lines: list[str], table: ast.Dict, index: int, target: str) -> int:
    """The 0-based line to insert at: above row `index` and the comments
    attached to it, or below the last row when `index` is past the end."""
    if index < len(table.keys):
        node = table.keys[index]
        if _split_at(lines[node.lineno - 1], node.col_offset)[0].strip():
            raise Refusal(
                "registry-unparseable",
                f"{target} entries share a line",
                f"entries-share-a-line:{target}",
            )
        at = node.lineno - 1
        while at > 0 and lines[at - 1].lstrip().startswith("#"):
            at -= 1
        return at
    last = table.values[-1]
    after_last = _split_at(lines[last.end_lineno - 1], last.end_col_offset)[1]
    if not after_last.startswith(","):
        raise Refusal(
            "registry-unparseable",
            f"{target} lacks a trailing comma",
            f"no-trailing-comma:{target}",
        )
    return last.end_lineno


def with_row(source: str, target: str, key: str, row: str) -> str:
    """`source` with `row` added to the `target` dict. The row goes before the
    first key that sorts after `key`, or last when none does. Every other line
    is unchanged. Refuses when the dict is missing or computed, when `key` is
    present, or when the result does not hold the key at that position."""
    table = find_table(_parse_text(source), target)
    keys = [node.value for node in table.keys]
    if not keys:
        raise Refusal(
            "registry-unparseable",
            f"{target} is empty; no layout to follow",
            f"table-empty:{target}",
        )
    if key in keys:
        raise Refusal(
            "duplicate-hook", f"{target} has a row for it", f"row-exists:{target}"
        )
    lines = re.findall(r"[^\n]*\n|[^\n]+", source)
    first = table.keys[0]
    indent = _split_at(lines[first.lineno - 1], first.col_offset)[0]
    index = next((i for i, existing in enumerate(keys) if existing > key), len(keys))
    at = _row_line(lines, table, index, target)
    block = "".join(f"{indent}{line}\n" if line else "\n" for line in row.splitlines())
    result = "".join(lines[:at]) + block + "".join(lines[at:])
    landed = [node.value for node in find_table(_parse_text(result), target).keys]
    if landed != [*keys[:index], key, *keys[index:]]:
        raise Refusal(
            "registry-unparseable",
            f"the row did not land in {target}",
            f"row-did-not-land:{target}",
        )
    return result


# Runs a source as a module, with the siblings it imports and the repo root on
# `sys.path`, so an import error or a bad name in a row surfaces.
_IMPORT_CHECK = """
import sys, types
from pathlib import Path
path, root = sys.argv[1:3]
sys.path[:0] = [str(Path(path).parent), root]
module = types.ModuleType("hook_add_candidate")
module.__file__ = path
sys.modules[module.__name__] = module
source = sys.stdin.buffer.read().decode("utf-8")
exec(compile(source, path, "exec"), module.__dict__)
"""


def _import_error(path: Path, source: str, root: Path) -> str | None:
    """The last line of the error `source` raises when it runs as `path`, or
    None when it imports."""
    try:
        done = subprocess.run(
            [sys.executable, "-c", _IMPORT_CHECK, str(path), str(root)],
            input=source.encode("utf-8"),
            capture_output=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            timeout=IMPORT_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise Refusal(
            "registry-unparseable",
            f"{path.name} import timed out",
            f"import-timed-out:{path.name}",
        ) from exc
    if not done.returncode:
        return None
    lines = done.stderr.decode("utf-8", "replace").strip().splitlines()
    return lines[-1] if lines else f"exit {done.returncode}"


def prepare_rows(
    root: Path, rows: list[tuple[str, str, str]]
) -> dict[Path, tuple[str, str]]:
    """`path -> (original, result)` for every file the `(target, key, row)`
    entries touch. Rows for one file chain on one buffer. Nothing is written."""
    changes: dict[Path, tuple[str, str]] = {}
    for target, key, row in rows:
        path = table_file(root, target)
        original, current = changes.get(path) or (read_source(path),) * 2
        changes[path] = (original, with_row(current, target, key, row))
    return changes


def verify_imports(root: Path, changes: dict[Path, tuple[str, str]]) -> None:
    """Refuse unless every unmodified source imports and then every changed
    source does. The unmodified sources go first: a failure there is the
    environment, not a row."""
    for path, (original, _) in changes.items():
        if (error := _import_error(path, original, root)) is not None:
            raise Refusal(
                "registry-unparseable",
                f"{path.name} does not import before any change ({error}); "
                "fix the environment, for example install pytest",
                f"import-fails-before-change:{path.name}",
            )
    for path, (_, result) in changes.items():
        if (error := _import_error(path, result, root)) is not None:
            raise Refusal(
                "registry-unparseable",
                f"{path.name} no longer imports: {error}",
                f"import-fails-after-change:{path.name}",
            )


def write_atomic(path: Path, data: bytes) -> None:
    """Replace `path` with `data`: a temporary file in the same directory, then
    `os.replace`. The Python documentation for `os.replace` guarantees an atomic
    rename only where the OS does (POSIX); elsewhere a reader may see a failure,
    but not a half-written `path`, because `data` is complete before the call."""
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temp.write_bytes(data)
        if path.exists():
            shutil.copymode(path, temp)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def render(template: str, values: dict[str, str]) -> str:
    """The template file with each `{{key}}` replaced. Refuses a placeholder
    left unfilled, so a template and its values cannot drift apart."""
    text = (TEMPLATES / template).read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    if "{{" in text:
        raise ValueError(f"{template} has a placeholder with no value")
    return text


def plan_scaffold(request: Request, root: Path) -> dict[Path, bytes]:
    """The new bytes of every file a scaffold creates or replaces, in
    write order. Raises `Refusal` unless every precondition holds, every row
    places, and every changed registry imports. Reads only."""
    _check_request(request, root)
    registrations = registration_edits(request, root)
    changes = prepare_rows(root, registry_rows(request))
    verify_imports(root, changes)
    values = {"name": request.name, "event": request.event}
    if request.disposition == BLOCKING:
        reason = PLACEHOLDER_BLOCK.format(name=request.name)
        stderr = reason + (USER_REMEDY_LINE if request.user_remedy else "")
        values |= {
            "reason": json.dumps(reason),
            "stderr": json.dumps(stderr),
            "user_remedy": repr(request.user_remedy),
            "marker": _marker(request.name),
        }
        hook_template, test_template = (
            "blocking_hook.py.tmpl",
            "blocking_hook_test.py.tmpl",
        )
    else:
        values["warning"] = json.dumps(PLACEHOLDER_WARNING.format(name=request.name))
        hook_template, test_template = "advisory_hook.py.tmpl", "hook_test.py.tmpl"
    plan = {
        hook_path(root, request.name): render(hook_template, values),
        unit_test_path(root, request.name): render(test_template, values),
        **registrations,
        **{path: result for path, (_, result) in changes.items()},
    }
    return {path: text.encode("utf-8") for path, text in plan.items()}


def scaffold(request: Request, root: Path, write: Write = write_atomic) -> list[Path]:
    """Write a hook, its test, its registrations, and its rows, and
    return the files written. Every file is planned first, so a refusal writes
    nothing. A hook that a killed proof left broken is put back before the first
    write. When a write fails, every file already written is restored to its
    original bytes, every file created is removed, and the failure is raised."""
    plan = plan_scaffold(request, root)
    restore_leftover_backups(root, write)
    originals = {path: path.read_bytes() for path in plan if path.exists()}
    attempted: list[Path] = []
    try:
        for path, data in plan.items():
            attempted.append(path)
            write(path, data)
        hook_path(root, request.name).chmod(HOOK_FILE_MODE)
    except BaseException as failure:
        unrestored = _restore(attempted, originals, write)
        if unrestored:
            raise Unrestored(failure, unrestored) from failure
        raise
    return list(plan)


def _restore(
    attempted: list[Path], originals: dict[Path, bytes], write: Write = write_atomic
) -> list[str]:
    """Put `attempted` files back as they were; the names that could not be."""
    unrestored = []
    for path in reversed(attempted):
        try:
            if path in originals:
                write(path, originals[path])
            else:
                path.unlink(missing_ok=True)
        except OSError:
            unrestored.append(str(path))
    return unrestored


# --- proving that a gate can fail -------------------------------------------------


class ProofFailure(Exception):
    """The proof did not hold. The hook is back as it was, unless `Unrestored`.
    `reason` names the exact condition and is stable where `detail` is prose."""

    def __init__(self, reason: str, detail: str) -> None:
        self.reason, self.detail = reason, detail
        super().__init__(detail)


@dataclass(frozen=True)
class Mutation:
    """One way to break a hook's channel. `find` must occur exactly once in the
    hook; `{event}` in `find` or `replace` is the request's event. `gate` is the
    test file of the gate that must then fail."""

    name: str
    find: str
    replace: str
    gate: str


MUTATIONS = {
    ADVISORY: Mutation(
        "bare-print",
        'advise("{event}", WARNING)',
        "print(WARNING)",
        "test_hook_warning_channels.py",
    ),
    BLOCKING: Mutation(
        "exit-zero-print",
        "return block(REASON, stdout=False, user_remedy=USER_REMEDY)",
        "return print(REASON) or 0",
        "test_hook_block_channels.py",
    ),
}

BACKUP_SUFFIX = ".prove-backup"
GATE_TIMEOUT_SECONDS = 600


@dataclass(frozen=True)
class GateRun:
    status: dict[str, str]  # "path::test[param]" -> PASSED, FAILED, ERROR
    output: str


_GATE_RESULT = re.compile(rf"^({PASSED}|{FAILED}|{ERROR}) (\S+?::\S+)", re.MULTILINE)


def run_gate(root: Path, name: str, mutation: Mutation) -> GateRun:
    """Run the tests of `mutation.gate` that name the hook, in `root`."""
    gate = plugin_dir(root) / "tests" / "hooks" / mutation.gate
    argv = [sys.executable, "-m", "pytest", "-q", "-rA", "--tb=short"]
    argv += ["-p", "no:cacheprovider", str(gate), "-k", name]
    try:
        done = subprocess.run(
            argv,
            cwd=root,
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            timeout=GATE_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ProofFailure(
            "gate-timeout",
            f"{mutation.gate} ran longer than {GATE_TIMEOUT_SECONDS} seconds",
        ) from exc
    status = {test: result for result, test in _GATE_RESULT.findall(done.stdout)}
    return GateRun(status, done.stdout + done.stderr)


def _is_hook_test(test: str, name: str) -> bool:
    return f"[{name}:" in test or f"[{name}.py]" in test


def _hook_results(run: GateRun, name: str, result: str) -> list[str]:
    """The tests of `run` that run this hook, with `result`."""
    return sorted(
        test
        for test, got in run.status.items()
        if got == result and _is_hook_test(test, name)
    )


def backup_path(hook: Path) -> Path:
    return hook.with_name(hook.name + BACKUP_SUFFIX)


def _broken_forms(backup: bytes) -> set[bytes]:
    """Every form a proof can leave the hook in when `backup` holds its original:
    each mutation, for each event, that applies to it exactly once."""
    try:
        source = backup.decode("utf-8")
    except UnicodeDecodeError:
        return set()
    forms = set()
    for mutation in MUTATIONS.values():
        for event in EVENTS:
            try:
                forms.add(_mutated(source, mutation, event).encode("utf-8"))
            except ProofFailure:
                continue
    return forms


def restore_leftover_backups(root: Path, write: Write = write_atomic) -> list[Path]:
    """Put back every hook that a killed proof left broken, from its backup, and
    remove the backup. A hook is overwritten only when its bytes are a broken
    form of the backup; any other hook (edited, deleted, already original) is
    left as it is, and its stale backup is removed with a one-line notice.
    Returns the hooks restored. A file that cannot be put back or removed raises
    `Unrestored` naming it, with the hooks restored before it back as they were."""
    restored = []
    for backup in sorted((plugin_dir(root) / "hooks").glob(f"*{BACKUP_SUFFIX}")):
        hook = backup.with_name(backup.name.removesuffix(BACKUP_SUFFIX))
        left = [str(backup)]
        try:
            original = backup.read_bytes()
            if hook.is_file() and hook.read_bytes() in _broken_forms(original):
                left = [str(hook), str(backup)]
                write(hook, original)
                left = [str(backup)]
                print(f"RESTORED {hook.name} from {backup.name}", file=sys.stderr)
                restored.append(hook)
            else:
                print(
                    f"STALE {backup.name} removed; {hook.name} is not a proof's "
                    "broken form of it and was left as it is",
                    file=sys.stderr,
                )
            backup.unlink()
        except OSError as exc:
            raise Unrestored(exc, left) from exc
    return restored


def _mutated(source: str, mutation: Mutation, event: str) -> str:
    find = mutation.find.replace("{event}", event)
    found = source.count(find)
    if found != 1:
        raise ProofFailure(
            "mutation-not-once",
            f"the text to replace, {find!r}, occurs {found} times in the hook; "
            "it must occur exactly once",
        )
    return source.replace(find, mutation.replace.replace("{event}", event))


def _check_proof_request(name: str, event: str, root: Path) -> Path:
    """The hook file of a proof, after `name` and `event` pass the checks a
    scaffold makes and the path is shown to be a file of the plugin's hooks
    directory. Reads only."""
    try:
        _check_name(name, root)
        _check_event(event)
    except Refusal as refusal:
        raise ProofFailure(refusal.code, refusal.message) from refusal
    hook = hook_path(root, name)
    hooks_dir = plugin_dir(root) / "hooks"
    if hook.resolve().parent != hooks_dir.resolve():
        raise ProofFailure(
            "hook-outside-hooks-dir", f"{hook} is not a file of {hooks_dir}"
        )
    return hook


def prove(
    name: str,
    event: str,
    root: Path,
    mutation: Mutation,
    gate: Callable[[Path, str, Mutation], GateRun] = run_gate,
    write: Write = write_atomic,
) -> str:
    """Break the hook's channel, require its gate to fail, restore the hook, and
    require the gate to pass. Returns the `PROOF:` line. The name and the event
    are checked before anything is read or written. A hook that cannot be
    restored raises `Unrestored`; its backup stays, and the next run restores it."""
    hook = _check_proof_request(name, event, root)
    restore_leftover_backups(root, write)
    if not hook.is_file():
        raise ProofFailure("no-hook-file", f"there is no hook file at {hook}")
    original = hook.read_bytes()
    try:
        source = original.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ProofFailure("hook-not-utf8", f"{hook.name}: {exc}") from exc
    mutated = _mutated(source, mutation, event)
    backup = backup_path(hook)
    try:
        write(backup, original)
    except OSError as exc:
        raise ProofFailure(
            "backup-unwritable", f"cannot write {backup.name}: {exc}"
        ) from exc
    try:
        write(hook, mutated.encode("utf-8"))
        broken = gate(root, name, mutation)
    finally:
        try:
            write(hook, original)
        except OSError as exc:
            raise Unrestored(exc, [str(hook)]) from exc
        try:
            backup.unlink(missing_ok=True)
        except OSError as exc:
            raise Unrestored(exc, [str(backup)]) from exc
    if not broken.status:
        raise ProofFailure(
            "no-test-selected",
            f"no test of {mutation.gate} was selected for {name}:\n"
            f"{broken.output[-OUTPUT_TAIL_CHARS:]}",
        )
    if not _hook_results(broken, name, FAILED):
        raise ProofFailure(
            "gate-did-not-fail",
            f"the gate in {mutation.gate} did not fail for {name} under the "
            f"{mutation.name} mutation, so it cannot catch that break",
        )
    healthy = gate(root, name, mutation)
    unhealthy = [
        test
        for test, result in healthy.status.items()
        if result != PASSED and _is_hook_test(test, name)
    ]
    if unhealthy:
        raise ProofFailure(
            "gate-fails-after-restore",
            f"the gate in {mutation.gate} does not pass for {name} after the hook "
            f"was restored: {', '.join(unhealthy)}",
        )
    if not _hook_results(healthy, name, PASSED):
        raise ProofFailure(
            "no-test-selected-after-restore",
            f"no test of {mutation.gate} for {name} passed after the hook was restored",
        )
    return "PROOF: gate failed under mutation, passed after restore"


def _add_hook_arguments(sub: argparse.ArgumentParser) -> None:
    """The arguments every command takes."""
    sub.add_argument("--name", required=True)
    sub.add_argument("--event", required=True)
    sub.add_argument("--disposition", choices=(ADVISORY, BLOCKING), required=True)
    sub.add_argument("--root", type=Path, default=DEFAULT_ROOT)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command, help_text in (
        ("check", "refuse a request that cannot be scaffolded"),
        ("scaffold", "write a hook, its test, its registrations, and its rows"),
    ):
        sub = commands.add_parser(command, help=help_text)
        _add_hook_arguments(sub)
        sub.add_argument("--plugin", default=PLUGIN)
        sub.add_argument("--matcher", required=True)
        sub.add_argument("--if", dest="filter", default=None)
        sub.add_argument(
            "--user-remedy",
            action="store_true",
            help="the block reason names a way to lift the guard",
        )
    proof = commands.add_parser(
        "prove", help="show that the hook's channel gate fails when the hook is broken"
    )
    _add_hook_arguments(proof)
    return parser


def main(argv: list[str] | None = None, write: Write = write_atomic) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if getattr(args, "user_remedy", False) and args.disposition != BLOCKING:
        parser.error("--user-remedy applies to a blocking hook only")
    try:
        if args.command == "prove":
            mutation = MUTATIONS[args.disposition]
            print(prove(args.name, args.event, args.root, mutation, write=write))
            return 0
        request = Request(
            args.plugin,
            args.name,
            args.event,
            args.matcher,
            args.disposition,
            args.filter,
            args.user_remedy,
        )
        if args.command == "check":
            validate(request, args.root)
            print("OK")
        else:
            written = scaffold(request, args.root, write)
            print(f"OK scaffolded {request.name}")
            for path in written:
                print(f"  {path.relative_to(args.root)}")
    except ProofFailure as failure:
        print(f"NOT PROVEN: {failure} [reason={failure.reason}]", file=sys.stderr)
        return 1
    except Refusal as refusal:
        token = f" [reason={refusal.reason}]" if refusal.reason else ""
        print(f"REFUSED {refusal.code}: {refusal.message}{token}", file=sys.stderr)
        return 1
    except Unrestored as failure:
        print(
            f"FAILED {failure.failure!r}; these files were left changed: "
            f"{', '.join(failure.paths)}",
            file=sys.stderr,
        )
        return 1
    except (OSError, RuntimeError) as failure:
        print(f"FAILED {failure}; every file is as it was", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
