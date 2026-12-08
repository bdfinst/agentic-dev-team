"""`/hook-add` scaffold script: request refusals and registry row insertion.

Each test builds a temporary tree from copies of only the files the script
reads and imports, so a run never touches the real registries.
"""

from __future__ import annotations

import ast
import difflib
import fnmatch
import importlib.util
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

import pytest
from skill_doc_helpers import fenced_blocks, frontmatter_fields

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / ".claude" / "skills" / "hook-add" / "scripts" / "hook_add.py"

# Seconds a child process may run before its test fails rather than hangs.
_QUICK_TIMEOUT = 120
_CLI_TIMEOUT = 300
_PYTEST_TIMEOUT = 600


def _load_script():
    spec = importlib.util.spec_from_file_location("hook_add", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


hook_add = _load_script()

PLUGIN_REL = Path("plugins") / "dev-team"
HOOKS_JSON = PLUGIN_REL / "hooks" / "hooks.json"
SETTINGS_JSON = PLUGIN_REL / "settings.json"
CASES = PLUGIN_REL / "tests" / "hooks" / "hook_cases.py"
CHANNELS = PLUGIN_REL / "tests" / "hooks" / "test_hook_warning_channels.py"
WIRING = PLUGIN_REL / "tests" / "hooks" / "test_hook_fail_open_wiring.py"
UNIT_TESTS_REL = PLUGIN_REL / "tests" / "hooks"
BLOCK_CHANNELS = PLUGIN_REL / "tests" / "hooks" / "test_hook_block_channels.py"
REGISTRATION_GATE = Path("tests") / "hooks" / "test_plugin_hooks_json.py"
# The trimmed repository every test here runs in: what the hooks, the registries,
# and the gates read, and nothing else.
TRIMMED = (
    Path("_repo_root.py"),
    PLUGIN_REL / "hooks",
    SETTINGS_JSON,
    PLUGIN_REL / "tests" / "lib",
    PLUGIN_REL / "tests" / "hooks" / "conftest.py",
    CASES,
    CHANNELS,
    WIRING,
    BLOCK_CHANNELS,
    REGISTRATION_GATE,
    Path("docs") / "spikes" / "hook-if-filter.json",
)

# Literal on purpose: the script's own tables are never the oracle for these.
TABLE_FILES = {
    "REGISTRY": CASES,
    "ALLOW_STATES": CASES,
    "_WARNING_CASES": CASES,
    "_POST_TOOL_USE_WARNING_CASES": CASES,
    "_SILENT_HOOKS": CASES,
    "_DISPOSITION_ROWS": CHANNELS,
    "_CRASH_ROWS": WIRING,
}
KEY_SUFFIX = {
    "REGISTRY": ".py",
    "ALLOW_STATES": ".py",
    "_WARNING_CASES": ".py",
    "_POST_TOOL_USE_WARNING_CASES": ".py",
    "_SILENT_HOOKS": ".py",
    "_DISPOSITION_ROWS": ".py",
    "_CRASH_ROWS": "",
}
ADVISORY_TARGETS = ("REGISTRY", "_WARNING_CASES", "_DISPOSITION_ROWS", "_CRASH_ROWS")
VALID = {
    "plugin": "dev-team",
    "name": "fresh_hook",
    "event": "PreToolUse",
    "matcher": "Bash",
    "disposition": "advisory",
}
ADVISORY_BASH = hook_add.Request(
    "dev-team", "mid_hook", "PreToolUse", "Bash", "advisory"
)
ADVISORY_EDIT = hook_add.Request(
    "dev-team", "mid_hook", "PostToolUse", "Edit", "advisory"
)


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("pristine")
    for rel in TRIMMED:
        source, target = REPO_ROOT / rel, root / rel
        if source.is_dir():
            shutil.copytree(
                source, target, ignore=shutil.ignore_patterns("__pycache__")
            )
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    (root / "plugins" / "security-assessment").mkdir()
    return root


@pytest.fixture
def tree(pristine: Path, tmp_path: Path) -> Path:
    return shutil.copytree(pristine, tmp_path / "repo")


def _snapshot(root: Path) -> dict[str, tuple[bytes, int] | None]:
    """Every path under `root`: a file's bytes and permission bits, a directory
    as None."""
    return {
        str(path.relative_to(root)): (
            (path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
            if path.is_file()
            else None
        )
        for path in sorted(root.rglob("*"))
    }


def _child_env() -> dict[str, str]:
    """The environment of a child process this file starts. A nested pytest run
    must not inherit the outer run's options or its coverage hooks."""
    env = {
        key: value
        for key, value in os.environ.items()
        if key != "PYTEST_ADDOPTS" and not key.startswith("COV_")
    }
    return {**env, "PYTHONDONTWRITEBYTECODE": "1"}


def _run_cli(
    root: Path,
    overrides: dict[str, str | bool | None],
    script: Path = SCRIPT,
    command: str = "check",
) -> subprocess.CompletedProcess[str]:
    request = {**VALID, **overrides}
    argv = [sys.executable, str(script), command, "--root", str(root)]
    flags = {"filter": "--if", "user_remedy": "--user-remedy"}
    for key, value in request.items():
        if value is True:
            argv.append(flags[key])
        elif value is not None:
            argv += [flags.get(key, f"--{key}"), value]
    return subprocess.run(
        argv,
        capture_output=True,
        text=True,
        check=False,
        env=_child_env(),
        timeout=_CLI_TIMEOUT,
    )


def _replace_in(root: Path, rel: Path, old: str, new: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def _table_opening(target: str) -> re.Pattern[str]:
    return re.compile(rf"^{target}\b[^\n]*= \{{\n", re.MULTILINE)


def _add_row(target: str, name: str = "fresh_hook"):
    """Arrange: `target` already holds a row for `name`, spelled as its file does."""

    def arrange(root: Path) -> None:
        path = root / TABLE_FILES[target]
        text = path.read_text(encoding="utf-8")
        row = f'    "{name}{KEY_SUFFIX[target]}": None,\n'
        result, count = _table_opening(target).subn(
            lambda match: match.group(0) + row, text, count=1
        )
        assert count == 1
        path.write_text(result, encoding="utf-8")

    return arrange


def _rename_table(target: str):
    def arrange(root: Path) -> None:
        path = root / TABLE_FILES[target]
        text = path.read_text(encoding="utf-8")
        result, count = re.subn(
            rf"^{target}\b", f"{target}_GONE", text, count=1, flags=re.MULTILINE
        )
        assert count == 1
        path.write_text(result, encoding="utf-8")

    return arrange


def _set_table(target: str, body: str):
    """Arrange: `target` holds only `body`, or is `{}` when `body` is empty."""

    def arrange(root: Path) -> None:
        path = root / TABLE_FILES[target]
        text = path.read_text(encoding="utf-8")
        whole = re.compile(
            rf"^{target}\b[^\n]*= \{{\n.*?^\}}\n", re.MULTILINE | re.DOTALL
        )
        opening = _table_opening(target).search(text).group(0)
        replacement = opening + body + "}\n" if body else opening.rstrip("\n") + "}\n"
        result, count = whole.subn(lambda _: replacement, text, count=1)
        assert count == 1
        path.write_text(result, encoding="utf-8")

    return arrange


def _rewrite_json(root: Path, rel: Path, indent: int, edit=None) -> None:
    path = root / rel
    data = json.loads(path.read_text(encoding="utf-8"))
    if edit:
        edit(data)
    path.write_text(json.dumps(data, indent=indent) + "\n", encoding="utf-8")


def _remove(rel: Path):
    return lambda root: (root / rel).unlink()


def _truncate(rel: Path):
    def arrange(root: Path) -> None:
        path = root / rel
        data = path.read_bytes()
        path.write_bytes(data[: len(data) // 2])

    return arrange


def _hook_file_exists(root: Path) -> None:
    (root / PLUGIN_REL / "hooks" / "fresh_hook.py").write_text("", encoding="utf-8")


def _unit_test_file_exists(root: Path) -> None:
    (root / UNIT_TESTS_REL / "test_fresh_hook.py").write_text("", encoding="utf-8")


def _registered_in(rel: Path, command: str):
    def register(root: Path) -> None:
        _replace_in(
            root,
            rel,
            '"hooks": {',
            '"hooks": {\n"Unrelated": [{"hooks": [{"type": "command", "command": "'
            + command
            + '"}]}],',
        )

    return register


_HOOKS_JSON_COMMAND = (
    'sh \\"${CLAUDE_PLUGIN_ROOT}/hooks/py.sh\\" '
    '\\"${CLAUDE_PLUGIN_ROOT}/hooks/fresh_hook.py\\"'
)
_SETTINGS_COMMAND = "sh hooks/py.sh hooks/fresh_hook.py"


def _registered_in_both(root: Path) -> None:
    _registered_in(HOOKS_JSON, _HOOKS_JSON_COMMAND)(root)
    _registered_in(SETTINGS_JSON, _SETTINGS_COMMAND)(root)


def _lib_module_exists(root: Path) -> None:
    (root / PLUGIN_REL / "hooks" / "lib" / "fresh_hook.py").write_text(
        "", encoding="utf-8"
    )


def _param(overrides, arrange, code, reason, id):
    return pytest.param(overrides, arrange, code, reason, id=id)


# `reason` is the stable token on the REFUSED line; the prose beside it may change.
REFUSALS = [
    _param({"name": "../x"}, None, "invalid-name", "not-snake-case", "name-with-path"),
    _param(
        {"name": "My-Hook"},
        None,
        "invalid-name",
        "not-snake-case",
        "name-not-snake-case",
    ),
    _param({"name": ""}, None, "invalid-name", "not-snake-case", "name-empty"),
    _param(
        {"name": "9hook"}, None, "invalid-name", "not-snake-case", "name-leading-digit"
    ),
    _param(
        {"name": "_hook"},
        None,
        "invalid-name",
        "not-snake-case",
        "name-leading-underscore",
    ),
    _param({"name": "HOOK"}, None, "invalid-name", "not-snake-case", "name-uppercase"),
    _param(
        {"name": "fresh_hook\n"},
        None,
        "invalid-name",
        "not-snake-case",
        "name-trailing-newline",
    ),
    _param(
        {"name": "json"}, None, "invalid-name", "stdlib-module", "name-stdlib-module"
    ),
    _param({"name": "class"}, None, "invalid-name", "keyword", "name-keyword"),
    _param(
        {"name": "stdin_json"},
        None,
        "invalid-name",
        "hooks-lib-module",
        "name-hooks-lib-module",
    ),
    _param(
        {},
        _lib_module_exists,
        "invalid-name",
        "hooks-lib-module",
        "name-lib-module-added",
    ),
    _param(
        {"plugin": "nope"}, None, "unknown-plugin", "plugin-missing", "unknown-plugin"
    ),
    _param(
        {"plugin": "security-assessment"},
        None,
        "no-shared-hook-library",
        "other-plugin",
        "other-plugin",
    ),
    _param({"event": "Stop"}, None, "unsupported-event", "event", "event-stop"),
    _param({"matcher": ""}, None, "invalid-matcher", "empty-matcher", "matcher-empty"),
    _param(
        {"matcher": "  \t"},
        None,
        "invalid-matcher",
        "empty-matcher",
        "matcher-whitespace",
    ),
    _param(
        {"filter": "Bash(git *)"}, None, "unsupported-filter", "if-filter", "if-filter"
    ),
    _param(
        {},
        _hook_file_exists,
        "duplicate-hook",
        "file-exists:fresh_hook.py",
        "hook-file-exists",
    ),
    _param(
        {},
        _unit_test_file_exists,
        "duplicate-hook",
        "file-exists:test_fresh_hook.py",
        "unit-test-file-exists",
    ),
    _param(
        {},
        _registered_in_both,
        "duplicate-hook",
        "registered:hooks.json",
        "registered-without-file",
    ),
    _param(
        {},
        _registered_in(HOOKS_JSON, _HOOKS_JSON_COMMAND),
        "duplicate-hook",
        "registered:hooks.json",
        "registered-in-hooks-json-only",
    ),
    _param(
        {},
        _registered_in(SETTINGS_JSON, _SETTINGS_COMMAND),
        "duplicate-hook",
        "registered:settings.json",
        "registered-in-settings-json-only",
    ),
    *[
        _param(
            {},
            _add_row(target),
            "duplicate-hook",
            f"row-exists:{target}",
            f"row-only-in-{target}",
        )
        for target in TABLE_FILES
    ],
    *[
        _param(
            {},
            _rename_table(target),
            "registry-unparseable",
            f"table-missing:{target}",
            f"table-renamed-{target}",
        )
        for target in TABLE_FILES
    ],
    *[
        _param(
            {},
            _remove(rel),
            "registry-unparseable",
            f"unreadable:{rel.name}",
            f"deleted-{rel.name}",
        )
        for rel in (CASES, CHANNELS, WIRING, HOOKS_JSON, SETTINGS_JSON)
    ],
    _param(
        {},
        _truncate(HOOKS_JSON),
        "registry-unparseable",
        "not-json:hooks.json",
        "truncated-hooks-json",
    ),
    _param(
        {},
        _truncate(SETTINGS_JSON),
        "registry-unparseable",
        "not-json:settings.json",
        "truncated-settings-json",
    ),
    _param(
        {},
        lambda root: _rewrite_json(root, SETTINGS_JSON, indent=4),
        "registry-unparseable",
        "json-not-canonical:settings.json",
        "settings-json-reindented",
    ),
    *[
        _param(
            {},
            lambda root, rel=rel: (root / rel).write_bytes(b"\xff\xfe not utf-8"),
            "registry-unparseable",
            f"not-utf8:{rel.name}",
            f"not-utf8-{rel.name}",
        )
        for rel in (CASES, CHANNELS, WIRING, HOOKS_JSON, SETTINGS_JSON)
    ],
    _param(
        {},
        lambda root: _replace_in(
            root, HOOKS_JSON, '"matcher": "Bash"', '"matcher":"Bash"'
        ),
        "registry-unparseable",
        "json-not-canonical:hooks.json",
        "hooks-json-compacted-line",
    ),
    _param(
        {},
        lambda root: (root / SETTINGS_JSON).write_bytes(
            (root / SETTINGS_JSON).read_bytes().rstrip(b"\n")
        ),
        "registry-unparseable",
        "json-not-canonical:settings.json",
        "settings-json-without-final-newline",
    ),
    # Refusals that only a dry run of the row insertion can see. A PostToolUse
    # request plans its warning row in a different table from a PreToolUse one.
    *[
        _param(
            {"event": event, "matcher": matcher},
            _set_table(target, body),
            "registry-unparseable",
            f"{reason}:{target}",
            f"{label}-in-{target}",
        )
        for event, matcher, targets in (
            ("PreToolUse", "Bash", ADVISORY_TARGETS),
            ("PostToolUse", "Edit", ("_POST_TOOL_USE_WARNING_CASES",)),
        )
        for target in targets
        for label, body, reason in (
            ("empty", "", "table-empty"),
            ("shared-line", '    "a": 1, "z": 2,\n', "entries-share-a-line"),
            ("no-trailing-comma", '    "a": 1\n', "no-trailing-comma"),
        )
    ],
    _param(
        {},
        lambda root: _replace_in(
            root,
            CHANNELS,
            "from __future__ import annotations\n",
            "from __future__ import annotations\n\nimport hook_add_missing_module\n",
        ),
        "registry-unparseable",
        "import-fails-before-change:test_hook_warning_channels.py",
        "unmodified-source-does-not-import",
    ),
]

# `check` runs every row. `scaffold` runs one row per cause code, one dry-run
# refusal, and one registry-unparseable refusal: it shares `check`'s planning, so
# what it adds is that it writes nothing before refusing.
_SCAFFOLD_ROWS = {
    "name-with-path",
    "unknown-plugin",
    "other-plugin",
    "event-stop",
    "matcher-empty",
    "if-filter",
    "hook-file-exists",
    "shared-line-in-_CRASH_ROWS",
    "settings-json-reindented",
}


def _assert_refused(
    script: Path,
    root: Path,
    overrides: dict,
    arrange,
    code: str,
    reason: str,
    command: str = "check",
) -> None:
    if arrange:
        arrange(root)
    before = _snapshot(root)

    result = _run_cli(root, overrides, script, command)

    assert result.returncode != 0
    line = re.search(
        r"^REFUSED (\S+): .*\[reason=(\S+)\]$", result.stderr, re.MULTILINE
    )
    assert line, result.stderr
    assert line.groups() == (code, reason)
    assert _snapshot(root) == before, "tree changed"


@pytest.mark.parametrize(("overrides", "arrange", "code", "reason"), REFUSALS)
def test_check_refuses_an_invalid_request_and_changes_nothing(
    tree: Path, overrides: dict, arrange, code: str, reason: str
) -> None:
    _assert_refused(SCRIPT, tree, overrides, arrange, code, reason)


@pytest.mark.parametrize(
    ("overrides", "arrange", "code", "reason"),
    [row for row in REFUSALS if row.id in _SCAFFOLD_ROWS],
)
def test_scaffold_refuses_an_invalid_request_and_changes_nothing(
    tree: Path, overrides: dict, arrange, code: str, reason: str
) -> None:
    _assert_refused(SCRIPT, tree, overrides, arrange, code, reason, "scaffold")


def test_every_refusal_cause_code_is_run_through_scaffold() -> None:
    covered = {row.values[2] for row in REFUSALS if row.id in _SCAFFOLD_ROWS}

    assert covered == set(hook_add.CAUSES)


def _script_copy(tmp_path: Path, source: str) -> Path:
    """`source` as a script that sits as deep as the real one, which finds its
    default root from its own path."""
    copy = tmp_path / "skills" / "hook-add" / "scripts" / "hook_add_copy.py"
    copy.parent.mkdir(parents=True)
    copy.write_text(source, encoding="utf-8")
    return copy


_STRAY_WRITES = {
    "new-file": '    (root / "stray.txt").write_text("x")\n',
    "registration-file": (
        '    (root / "plugins" / "dev-team" / "hooks" / "hooks.json")'
        '.write_text("{}")\n'
    ),
}


@pytest.mark.parametrize("command", ["check", "scaffold"])
@pytest.mark.parametrize("stray", _STRAY_WRITES.values(), ids=_STRAY_WRITES)
def test_the_unchanged_tree_check_fails_when_the_command_writes_a_file(
    tree: Path, tmp_path: Path, stray: str, command: str
) -> None:
    anchor = "    if not _HOOK_NAME_PATTERN.fullmatch(name):\n"
    source = SCRIPT.read_text(encoding="utf-8")
    assert source.count(anchor) == 1
    mutated = _script_copy(tmp_path, source.replace(anchor, stray + anchor))

    with pytest.raises(AssertionError, match="tree changed"):
        _assert_refused(
            mutated,
            tree,
            {"name": "../x"},
            None,
            "invalid-name",
            "not-snake-case",
            command,
        )


def test_the_refusal_reason_check_fails_when_the_reason_is_wrong(tree: Path) -> None:
    with pytest.raises(AssertionError, match="stdlib-module"):
        _assert_refused(
            SCRIPT, tree, {"name": "../x"}, None, "invalid-name", "stdlib-module"
        )


def test_every_refusal_the_script_raises_names_its_reason() -> None:
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    raised = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Raise)
        and isinstance(node.exc, ast.Call)
        and getattr(node.exc.func, "id", None) == "Refusal"
    ]

    assert raised
    assert [
        node.lineno
        for node in raised
        if len(node.exc.args) < 3 and not node.exc.keywords
    ] == []


def test_a_valid_request_passes_and_changes_nothing(tree: Path) -> None:
    before = _snapshot(tree)

    result = _run_cli(tree, {})

    assert (result.returncode, result.stdout, result.stderr) == (0, "OK\n", "")
    assert _snapshot(tree) == before


def test_a_hook_name_that_ends_like_a_registered_one_is_not_a_duplicate(
    tree: Path,
) -> None:
    # `retry_guard` is a suffix of the registered `bash_retry_guard`.
    for rel in (HOOKS_JSON, SETTINGS_JSON):
        assert "hooks/bash_retry_guard.py" in (tree / rel).read_text(encoding="utf-8")

    assert _run_cli(tree, {"name": "retry_guard"}).returncode == 0


def test_a_candidate_that_stops_importing_is_refused_with_the_bad_name(
    tree: Path,
) -> None:
    # The registry no longer defines the helper the planned row names.
    _replace_in(tree, CASES, "_plain_command", "_renamed_helper")
    before = _snapshot(tree)

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.validate(hook_add.Request(**VALID), tree)

    assert refused.value.code == "registry-unparseable"
    assert "hook_cases.py no longer imports" in refused.value.message
    assert "_plain_command" in refused.value.message
    assert _snapshot(tree) == before


def test_an_import_that_times_out_is_refused_with_its_own_reason(
    tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def too_slow(argv, **_kwargs):
        raise subprocess.TimeoutExpired(argv, 1)

    # double-waiver: B3 - a real import timeout takes the full 120 seconds
    monkeypatch.setattr(hook_add.subprocess, "run", too_slow)
    before = _snapshot(tree)

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.validate(hook_add.Request(**VALID), tree)

    assert refused.value.code == "registry-unparseable"
    assert refused.value.reason.startswith("import-timed-out:")
    assert _snapshot(tree) == before


def test_a_file_that_is_not_utf8_is_refused_by_the_reader_with_its_own_reason(
    tmp_path: Path,
) -> None:
    path = tmp_path / "x.py"
    path.write_bytes(b"\xff\xfe")

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.read_source(path)

    assert refused.value.reason == "not-utf8:x.py"


def test_no_file_is_written_when_a_later_file_refuses(tree: Path) -> None:
    _set_table("_CRASH_ROWS", '    "a": 1, "z": 2,\n')(tree)
    before = _snapshot(tree)
    writes: list[Path] = []

    with pytest.raises(hook_add.Refusal) as refused:
        # double-waiver: B1 - write_atomic opens file handles; the recorder
        # shows that no write was attempted
        hook_add.scaffold(
            ADVISORY_BASH,
            tree,
            write=lambda path, data: writes.append(path),
        )

    assert "entries share a line" in refused.value.message
    assert writes == []
    assert _snapshot(tree) == before


def test_no_file_is_written_when_a_later_file_does_not_import(tree: Path) -> None:
    _replace_in(
        tree,
        WIRING,
        "from __future__ import annotations\n",
        "from __future__ import annotations\n\nimport hook_add_missing_module\n",
    )
    before = _snapshot(tree)
    writes: list[Path] = []

    with pytest.raises(hook_add.Refusal) as refused:
        # double-waiver: B1 - write_atomic opens file handles; the recorder
        # shows that no write was attempted
        hook_add.scaffold(
            ADVISORY_BASH,
            tree,
            write=lambda path, data: writes.append(path),
        )

    message = refused.value.message
    assert "test_hook_fail_open_wiring.py does not import before any change" in message
    assert "hook_add_missing_module" in message
    assert "no longer imports" not in message
    assert writes == []
    assert _snapshot(tree) == before


def test_atomic_write_replaces_the_bytes_and_keeps_the_mode(tmp_path: Path) -> None:
    path = tmp_path / "f.py"
    path.write_bytes(b"old")
    path.chmod(0o640)

    hook_add.write_atomic(path, b"new")

    assert path.read_bytes() == b"new"
    assert path.stat().st_mode & 0o777 == 0o640
    assert sorted(p.name for p in tmp_path.iterdir()) == ["f.py"]


def test_a_failed_replace_leaves_the_original_and_no_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "f.py"
    path.write_bytes(b"old")

    def refuse(*_args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(hook_add.os, "replace", refuse)
    with pytest.raises(OSError, match="disk full"):
        hook_add.write_atomic(path, b"new")

    assert path.read_bytes() == b"old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["f.py"]


def test_the_tables_are_the_seven_the_gates_read_with_their_key_spelling() -> None:
    assert set(hook_add.TABLES) == set(TABLE_FILES)
    assert {t: hook_add.table_key(t, "mid_hook") for t in hook_add.TABLES} == {
        t: f"mid_hook{suffix}" for t, suffix in KEY_SUFFIX.items()
    }
    assert {t: Path(f) for t, (f, _) in hook_add.TABLES.items()} == {
        t: Path(rel.name) for t, rel in TABLE_FILES.items()
    }


# --- registry row insertion ---------------------------------------------------


def _lines_other_than(new: str, old: str, added: int) -> list[str]:
    """The lines of `new` once the `added` consecutive lines that differ from
    `old` are removed."""
    new_lines, old_lines = new.splitlines(True), old.splitlines(True)
    first = next(
        (
            i
            for i, (a, b) in enumerate(zip(new_lines, old_lines, strict=False))
            if a != b
        ),
        len(old_lines),
    )
    return new_lines[:first] + new_lines[first + added :]


def _synthetic_table(target: str, keys: list[str]) -> str:
    suffix = KEY_SUFFIX[target]
    rows = "".join(f'    "{key}{suffix}": 1,\n' for key in keys)
    return f"{target}: dict[str, int] = {{\n{rows}}}\n"


def _source_keys(source: str, target: str) -> list[str]:
    return [k.value for k in hook_add.find_table(ast.parse(source), target).keys]


# The row goes before the first existing key that sorts after it. In a sorted
# table that is the sorted position; in the two unsorted tables it can be first
# or ahead of a key that sorts before it.
PLACEMENTS = [
    pytest.param(["a_hook", "z_hook"], ["a_hook", "mid_hook", "z_hook"], id="middle"),
    pytest.param(["a_hook", "b_hook"], ["a_hook", "b_hook", "mid_hook"], id="last"),
    pytest.param(["n_hook", "z_hook"], ["mid_hook", "n_hook", "z_hook"], id="first"),
    pytest.param(
        ["z_hook", "a_hook"], ["mid_hook", "z_hook", "a_hook"], id="unsorted-first"
    ),
    pytest.param(
        ["a_hook", "z_hook", "c_hook"],
        ["a_hook", "mid_hook", "z_hook", "c_hook"],
        id="unsorted-before-the-first-greater-key",
    ),
]


@pytest.mark.parametrize(("keys", "expected"), PLACEMENTS)
@pytest.mark.parametrize("target", sorted(TABLE_FILES))
def test_a_row_lands_before_the_first_key_that_sorts_after_it_and_no_other_line_changes(
    target: str, keys: list[str], expected: list[str]
) -> None:
    source = _synthetic_table(target, keys)
    suffix = KEY_SUFFIX[target]
    row = hook_add.row_text(target, ADVISORY_BASH)

    result = hook_add.with_row(source, target, f"mid_hook{suffix}", row)

    assert _source_keys(result, target) == [f"{k}{suffix}" for k in expected]
    assert _lines_other_than(result, source, len(row.splitlines())) == (
        source.splitlines(True)
    )


def _table(body: str) -> str:
    return (
        "ROWS: dict[str, int] = {\n"
        + textwrap.indent(textwrap.dedent(body), "    ")
        + "}\n"
    )


def test_a_row_that_sorts_last_is_added_after_the_last_row() -> None:
    source = _table(
        """
        "a.py": 1,
        "c.py": 3,
        """
    )

    result = hook_add.with_row(source, "ROWS", "d.py", '"d.py": 4,')

    assert result == _table(
        """
        "a.py": 1,
        "c.py": 3,
        "d.py": 4,
        """
    )


def test_a_row_that_sorts_first_goes_above_the_first_row() -> None:
    source = _table(
        """
        "b.py": 2,
        "c.py": 3,
        """
    )

    result = hook_add.with_row(source, "ROWS", "a.py", '"a.py": 1,')

    assert result == _table(
        """
        "a.py": 1,
        "b.py": 2,
        "c.py": 3,
        """
    )


def test_a_comment_directly_above_the_first_row_stays_with_that_row() -> None:
    source = _table(
        """
        # about b
        "b.py": 2,
        """
    )

    result = hook_add.with_row(source, "ROWS", "a.py", '"a.py": 1,')

    assert result == _table(
        """
        "a.py": 1,
        # about b
        "b.py": 2,
        """
    )


def test_a_header_comment_set_off_by_a_blank_line_stays_above_the_new_first_row() -> (
    None
):
    source = _table(
        """
        # Sorted by name.

        "b.py": 2,
        """
    )

    result = hook_add.with_row(source, "ROWS", "a.py", '"a.py": 1,')

    assert result == _table(
        """
        # Sorted by name.

        "a.py": 1,
        "b.py": 2,
        """
    )


def test_a_comment_above_the_next_row_stays_with_that_row() -> None:
    source = _table(
        """
        "a.py": 1,
        # about c
        "c.py": 3,
        """
    )

    result = hook_add.with_row(source, "ROWS", "b.py", '"b.py": 2,')

    assert result == _table(
        """
        "a.py": 1,
        "b.py": 2,
        # about c
        "c.py": 3,
        """
    )


def test_a_row_after_a_line_with_non_ascii_text_lands_after_the_last_row() -> None:
    source = _table(
        """
        "a.py": "\u00e9\u2014",
        "c.py": "\u00e9\u2014",
        """
    )

    result = hook_add.with_row(source, "ROWS", "d.py", '"d.py": "x",')

    assert result == source.replace("}\n", '    "d.py": "x",\n}\n')


@pytest.mark.parametrize(
    ("request_", "event", "arrange"),
    [
        pytest.param(
            ADVISORY_BASH, "PreToolUse", "_plain_command", id="pre-tool-use-bash"
        ),
        pytest.param(
            ADVISORY_EDIT, "PostToolUse", "_source_write", id="post-tool-use-edit"
        ),
    ],
)
def test_the_inserted_rows_become_the_hooks_declarations(
    tree: Path, request_, event: str, arrange: str
) -> None:
    hook_add.scaffold(request_, tree)

    tests_dir = (tree / CASES).parent
    probe = (
        "import hook_cases as h, test_hook_warning_channels as c, "
        "test_hook_fail_open_wiring as w; "
        "case, = h.NON_BLOCK_CASES['mid_hook.py']; "
        "print(case.event, case.arrange.__name__, case.warning, "
        "h.REGISTRY['mid_hook.py'] is h.NEVER_BLOCKS, "
        "c._DISPOSITION_ROWS['mid_hook.py'], "
        "w._CRASH_ROWS['mid_hook'] == w.CrashRow())"
    )
    done = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=tests_dir,
        env={
            **_child_env(),
            "PYTHONPATH": os.pathsep.join([str(tests_dir), str(tree)]),
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=_QUICK_TIMEOUT,
    )
    assert done.stdout.strip() == (
        f"{event} {arrange} mid_hook: placeholder warning. Replace it with the real "
        "finding. True ('deliver',) True"
    ), done.stderr


def test_a_computed_target_is_refused() -> None:
    source = "KEYS = ['a.py']\nROWS = {key: 1 for key in KEYS}\n"

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.with_row(source, "ROWS", "x.py", '"x.py": 1,')

    assert refused.value.code == "registry-unparseable"
    assert "ROWS is not a dict literal" in refused.value.message


def test_a_dict_with_a_spread_entry_is_refused() -> None:
    source = 'OTHER = {}\nROWS = {\n    **OTHER,\n    "a.py": 1,\n}\n'

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.with_row(source, "ROWS", "b.py", '"b.py": 2,')

    assert refused.value.code == "registry-unparseable"
    assert "ROWS has a key that is not a string" in refused.value.message


def test_a_row_that_does_not_import_is_refused_and_the_tree_is_unchanged(
    tree: Path,
) -> None:
    before = _snapshot(tree)
    row = ("_DISPOSITION_ROWS", "mid_hook.py", '"mid_hook.py": not_defined,')

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.verify_imports(tree, hook_add.prepare_rows(tree, [row]))

    assert refused.value.code == "registry-unparseable"
    assert "test_hook_warning_channels.py no longer imports" in refused.value.message
    assert "not_defined" in refused.value.message
    assert _snapshot(tree) == before


@pytest.mark.parametrize(
    ("source", "fragment"),
    [
        pytest.param(
            'ROWS = {"a.py": 1}\n', "lacks a trailing comma", id="single-line"
        ),
        pytest.param(
            'ROWS = {\n    "a.py": 1\n}\n',
            "lacks a trailing comma",
            id="no-trailing-comma",
        ),
        pytest.param(
            'ROWS = {\n    "a.py": 1, "c.py": 3,\n}\n',
            "entries share a line",
            id="shared-line",
        ),
        pytest.param("ROWS = {}\n", "ROWS is empty", id="empty"),
        pytest.param("ROWS = dict(a=1)\n", "not a dict literal", id="call"),
        pytest.param(
            'OTHER = {"a.py": 1,}\n', "ROWS is not assigned", id="no-such-assignment"
        ),
        pytest.param('ROWS = {\n    "a.py": 1,\n', "", id="syntax-error"),
        pytest.param(
            'KEY = "a.py"\nROWS = {\n    KEY: 1,\n}\n',
            "key that is not a string",
            id="name-key",
        ),
    ],
)
def test_a_table_that_cannot_be_edited_safely_is_refused(
    source: str, fragment: str
) -> None:
    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.with_row(source, "ROWS", "b.py", '"b.py": 2,')

    assert refused.value.code == "registry-unparseable"
    assert fragment in refused.value.message


def test_a_key_that_is_already_a_row_is_refused() -> None:
    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.with_row(_table('"a.py": 1,\n'), "ROWS", "a.py", '"a.py": 2,')

    assert refused.value.code == "duplicate-hook"


# --- mirror registration --------------------------------------------------------

# The two command forms, spelled out: the script's own forms are not the oracle.
_FORMS = {
    HOOKS_JSON: 'sh \\"${CLAUDE_PLUGIN_ROOT}/hooks/py.sh\\" '
    '\\"${CLAUDE_PLUGIN_ROOT}/hooks/fresh_hook.py\\"',
    SETTINGS_JSON: "sh hooks/py.sh hooks/fresh_hook.py",
}


def _entry_lines(rel: Path) -> list[str]:
    return [
        "          {",
        '            "type": "command",',
        f'            "command": "{_FORMS[rel]}"',
        "          }",
    ]


def _group_lines(rel: Path, matcher: str) -> list[str]:
    return [
        "      {",
        f'        "matcher": "{matcher}",',
        '        "hooks": [',
        *_entry_lines(rel),
        "        ]",
        "      }",
    ]


GROUP_STATES = [
    # No group has this matcher: a new group.
    pytest.param("PostToolUse", "Glob", "new-group", id="new-group"),
    # A group has exactly this matcher: the entry joins it.
    pytest.param("PreToolUse", "Bash", "existing-group", id="existing-group"),
    # `Edit|Write` exists, `Edit` does not: a new group, `Edit|Write` untouched.
    pytest.param("PostToolUse", "Edit", "different-matcher", id="different-matcher"),
]


def _group(matcher: str, command: str) -> dict:
    return {"matcher": matcher, "hooks": [{"type": "command", "command": command}]}


def _registration_root(tmp_path: Path) -> Path:
    """Both registration files and nothing else: each event holds groups the
    request can join and groups it cannot, each file in its own command form."""
    root = tmp_path / "registrations"
    for rel, form in _FORMS.items():
        command = form.replace('\\"', '"').replace("fresh_hook", "existing_hook")
        data = {
            "env": {"KEEP": "1"},
            "hooks": {
                "PreToolUse": [_group(m, command) for m in ("Write", "Bash", "Read")],
                "PostToolUse": [_group(m, command) for m in ("Edit|Write", "Bash")],
                "Stop": [{"hooks": [{"type": "command", "command": command}]}],
            },
        }
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return root


@pytest.fixture
def registrations(tmp_path: Path) -> Path:
    return _registration_root(tmp_path)


def _request(event: str, matcher: str) -> hook_add.Request:
    return hook_add.Request("dev-team", "fresh_hook", event, matcher, "advisory")


def _matchers(path: Path, event: str) -> list[str | None]:
    groups = json.loads(path.read_text(encoding="utf-8"))["hooks"][event]
    return [group.get("matcher") for group in groups]


def _register(request: hook_add.Request, root: Path) -> None:
    """Write both registration files as the scaffold plans them."""
    for path, text in hook_add.registration_edits(request, root).items():
        path.write_text(text, encoding="utf-8")


def _removed_and_added(old: list[str], new: list[str]) -> tuple[list[str], list[str]]:
    """The lines a unified diff of `old` to `new` removes and adds."""
    removed, added = [], []
    for line in list(difflib.unified_diff(old, new, n=0, lineterm=""))[2:]:
        if not line.startswith("@@"):
            (removed if line.startswith("-") else added).append(line[1:])
    return removed, added


def _added_lines(old: list[str], new: list[str]) -> list[str]:
    """The lines `new` adds to `old`. Fails when any line of `old` is changed or
    removed."""
    removed, added = _removed_and_added(old, new)
    assert not removed, f"line changed or removed: {removed!r}"
    return added


def _added_lines_after_one_comma(old: list[str], new: list[str]) -> list[str]:
    """The lines `new` adds to `old` when the one other change is the first
    differing line, the previous last item of an edited list, gaining a trailing
    comma. A diff cannot see that pair: it reads `},` as an inserted line. So the
    pair is applied to `old` first, and the diff must then be one insertion,
    right after that line, and nothing else."""
    at = next(
        (i for i, (a, b) in enumerate(zip(old, new, strict=False)) if a != b), None
    )
    assert at is not None and new[at] == old[at] + ",", (
        "the previous last item must gain exactly one trailing comma"
    )
    with_comma = [*old[:at], old[at] + ",", *old[at + 1 :]]
    matcher = difflib.SequenceMatcher(None, with_comma, new, autojunk=False)
    changes = [op for op in matcher.get_opcodes() if op[0] != "equal"]
    assert [(tag, i1) for tag, i1, _, _, _ in changes] == [("insert", at + 1)], (
        f"line changed or removed, or lines added away from the comma: {changes}"
    )
    return new[changes[0][3] : changes[0][4]]


_LIST = ["{", '  "a": [', "    {", "    }", "  ]", "}"]
_ADDED = ["    {", "    }"]
_AFTER_ONE_COMMA = ["{", '  "a": [', "    {", "    },", *_ADDED, "  ]", "}"]


def test_the_added_lines_check_accepts_added_lines_and_the_one_comma() -> None:
    assert _added_lines_after_one_comma(_LIST, _AFTER_ONE_COMMA) == _ADDED


@pytest.mark.parametrize(
    ("new", "message"),
    [
        pytest.param(
            [*_AFTER_ONE_COMMA[:1], '  "a" : [', *_AFTER_ONE_COMMA[2:]],
            "trailing comma",
            id="a-line-is-reformatted",
        ),
        pytest.param(
            [*_AFTER_ONE_COMMA[:4], *_ADDED, "}"],
            "line changed or removed",
            id="a-line-is-removed",
        ),
        pytest.param(
            ["{", '  "a": [', "    {", "    }", *_ADDED, "  ]", "}"],
            "trailing comma",
            id="no-comma",
        ),
        pytest.param(
            [*_AFTER_ONE_COMMA[:-2], "  ],", "}"],
            "line changed or removed",
            id="a-second-comma-is-added",
        ),
        pytest.param(
            ["{,", *_AFTER_ONE_COMMA[1:3], "    }", *_ADDED, "  ]", "}"],
            "line changed or removed",
            id="the-comma-is-not-next-to-the-added-lines",
        ),
    ],
)
def test_the_added_lines_check_fails_on_any_other_change(
    new: list[str], message: str
) -> None:
    with pytest.raises(AssertionError, match=message):
        _added_lines_after_one_comma(_LIST, new)


@pytest.mark.parametrize(("event", "matcher", "state"), GROUP_STATES)
def test_a_hook_is_registered_in_both_files_by_adding_lines_and_one_comma(
    registrations: Path, event: str, matcher: str, state: str
) -> None:
    before = {rel: (registrations / rel).read_text(encoding="utf-8") for rel in _FORMS}
    before_matchers = {rel: _matchers(registrations / rel, event) for rel in _FORMS}

    _register(_request(event, matcher), registrations)

    for rel in _FORMS:
        after = (registrations / rel).read_text(encoding="utf-8")
        expected = (
            _entry_lines(rel)
            if state == "existing-group"
            else _group_lines(rel, matcher)
        )
        added = _added_lines_after_one_comma(
            before[rel].splitlines(), after.splitlines()
        )
        assert added == expected, rel.name
        assert after.endswith("\n")
        after_matchers = _matchers(registrations / rel, event)
        if state == "existing-group":
            assert after_matchers == before_matchers[rel]
        else:
            assert sorted(after_matchers, key=str) == sorted(
                [*before_matchers[rel], matcher], key=str
            )
    assert _matchers(registrations / HOOKS_JSON, event) == _matchers(
        registrations / SETTINGS_JSON, event
    )


@pytest.mark.parametrize(("event", "matcher", "state"), GROUP_STATES)
def test_each_file_holds_one_entry_in_its_own_command_form(
    registrations: Path, event: str, matcher: str, state: str
) -> None:
    _register(_request(event, matcher), registrations)

    for rel, form in _FORMS.items():
        data = json.loads((registrations / rel).read_text(encoding="utf-8"))
        found = [
            (event_name, group.get("matcher"), hook["command"])
            for event_name, groups in data["hooks"].items()
            for group in groups
            for hook in group["hooks"]
            if "fresh_hook" in hook["command"]
        ]
        assert found == [(event, matcher, form.replace('\\"', '"'))], rel.name
        groups = data["hooks"][event]
        if state == "existing-group":
            assert groups[-1]["matcher"] != matcher
            (group,) = [g for g in groups if g.get("matcher") == matcher]
            assert group["hooks"][-1]["command"] == form.replace('\\"', '"')
        else:
            assert groups[-1]["matcher"] == matcher


def test_a_group_with_a_different_matcher_is_left_as_it_was(
    registrations: Path,
) -> None:
    def group(root: Path) -> dict:
        groups = json.loads((root / HOOKS_JSON).read_text(encoding="utf-8"))["hooks"]
        return next(g for g in groups["PostToolUse"] if g["matcher"] == "Edit|Write")

    before = group(registrations)

    _register(_request("PostToolUse", "Edit"), registrations)

    assert group(registrations) == before


def test_no_edit_is_planned_when_the_second_file_cannot_be_edited_safely(
    registrations: Path,
) -> None:
    _rewrite_json(registrations, SETTINGS_JSON, indent=4)
    before = _snapshot(registrations)

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.registration_edits(_request("PreToolUse", "Bash"), registrations)

    assert refused.value.code == "registry-unparseable"
    assert _snapshot(registrations) == before


def test_files_that_disagree_on_the_groups_are_refused(registrations: Path) -> None:
    _rewrite_json(
        registrations,
        SETTINGS_JSON,
        indent=2,
        edit=lambda d: d["hooks"]["PostToolUse"].pop(),
    )

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.registration_edits(_request("PostToolUse", "Edit"), registrations)

    assert refused.value.code == "registry-unparseable"
    assert "disagree on the PostToolUse groups" in refused.value.message


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(lambda d: d["hooks"].pop("PreToolUse"), id="no-event"),
        pytest.param(lambda d: d["hooks"].update(PreToolUse={}), id="not-a-list"),
        pytest.param(
            lambda d: d["hooks"]["PreToolUse"].append({"matcher": "X"}),
            id="group-without-hooks",
        ),
    ],
)
def test_an_event_list_that_cannot_be_edited_is_refused(
    registrations: Path, edit
) -> None:
    for rel in (HOOKS_JSON, SETTINGS_JSON):
        _rewrite_json(registrations, rel, indent=2, edit=edit)

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.registration_edits(_request("PreToolUse", "Bash"), registrations)

    assert refused.value.code == "registry-unparseable"
    assert "has no usable PreToolUse list" in refused.value.message


def _registration_gate(root: Path) -> subprocess.CompletedProcess[str]:
    """The registration gate, `tests/hooks/test_plugin_hooks_json.py`, run on
    `root` as its repository root."""
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            str(REGISTRATION_GATE),
        ],
        cwd=root,
        env=_child_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=_PYTEST_TIMEOUT,
    )


@pytest.mark.parametrize(("event", "matcher", "state"), GROUP_STATES)
def test_the_registration_gate_passes_on_a_copy_with_the_hook_registered(
    tree: Path, event: str, matcher: str, state: str
) -> None:
    _register(_request(event, matcher), tree)

    done = _registration_gate(tree)

    assert done.returncode == 0, done.stdout + done.stderr


def test_the_registration_gate_fails_when_only_one_file_registers_the_hook(
    tree: Path,
) -> None:
    edits = hook_add.registration_edits(_request("PreToolUse", "Bash"), tree)
    (path,) = [p for p in edits if p.name == "hooks.json"]
    path.write_text(edits[path], encoding="utf-8")

    done = _registration_gate(tree)

    assert done.returncode != 0
    assert "test_hooks_json_mirrors_settings_json_registrations" in done.stdout


# --- the advisory scaffold, end to end -------------------------------------------

# The gate tests the scaffold must satisfy, by file. A test named here without a
# parameter runs for every hook and is cheap. The tests that run each hook are
# selected by the new hook's name, so the copy does not run the other 50 hooks.
_HOOK_NAME = VALID["name"]
_REGISTERED_DECLARED = "test_every_registered_hook_is_declared"
_DECLARED_REGISTERED = "test_every_declared_hook_is_registered"
_BLOCKING_ALLOW_STATE = "test_every_blocking_hook_has_an_allow_state"
_PRE_CASE = "test_every_pre_tool_use_hook_declares_a_non_block_case"
_POST_CASE = "test_every_post_tool_use_hook_declares_a_non_block_case"
_ADVISES_HAS_CASE = "test_a_hook_that_advises_has_a_warning_case_and_the_reverse"
_DISPOSITION = "test_a_hook_advises_exactly_when_the_disposition_table_says_deliver"
_SAME_REGISTRATIONS = "test_registration_files_list_the_same_hooks"
_CRASH_ROW = "test_every_registered_hook_has_a_crash_row"
_MIRRORS = "test_hooks_json_mirrors_settings_json_registrations"
_WARNS = "test_it_warns_through_one_json_object_naming_the_event"
_GATE_TESTS = {
    BLOCK_CHANNELS: (_REGISTERED_DECLARED, _DECLARED_REGISTERED, _BLOCKING_ALLOW_STATE),
    CHANNELS: (_PRE_CASE, _POST_CASE, _ADVISES_HAS_CASE, _DISPOSITION),
    WIRING: (_SAME_REGISTRATIONS, _CRASH_ROW),
}
_UNIT_TEST = UNIT_TESTS_REL / f"test_{_HOOK_NAME}.py"
# Literal on purpose: the script's own constant is not the oracle.
_PLACEHOLDER_WARNING = (
    "fresh_hook: placeholder warning. Replace it with the real finding."
)
# Every test a full run must show passing: the gates above, plus the two files
# the full run adds whole.
_EXPECTED_PASSING = {
    **_GATE_TESTS,
    REGISTRATION_GATE: (_MIRRORS,),
    _UNIT_TEST: (_WARNS,),
}
# The parametrized tests that run the new hook itself.
_MUST_PASS = (
    (
        f"{CHANNELS.name}::test_a_non_block_run_writes_its_declared_warning_or_nothing"
        f"[{_HOOK_NAME}:placeholder]"
    ),
    (
        f"{BLOCK_CHANNELS.name}::test_a_never_blocking_hook_writes_no_literal_blocking_exit_code"
        f"[{_HOOK_NAME}.py]"
    ),
    f"{WIRING.name}::test_a_crash_is_recorded_and_the_run_is_unchanged[{_HOOK_NAME}]",
    f"{WIRING.name}::test_a_healthy_run_is_the_same_with_and_without_the_runner[{_HOOK_NAME}]",
)
_RESULT = re.compile(
    r"^(\S+?)::(\S+) (PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)", re.MULTILINE
)


@dataclass(frozen=True)
class Gates:
    returncode: int
    status: dict[str, str]  # "file::test[param]" -> PASSED, FAILED, ...
    output: str


def _base(test_id: str) -> str:
    """`file::test` of `file::test[param]`."""
    return test_id.split("[", 1)[0]


def _pytest(root: Path, args: list[str]) -> Gates:
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            # -vv, not -v: below -vv pytest truncates long assertion diffs
            # unless CI or BUILD_NUMBER is set, which hid the hook name locally.
            "-vv",
            "--tb=short",
            "-rf",
            "-p",
            "no:cacheprovider",
            *args,
        ],
        cwd=root,
        env=_child_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=_PYTEST_TIMEOUT,
    )
    status = {
        f"{Path(path).name}::{test}": result
        for path, test, result in _RESULT.findall(done.stdout)
    }
    return Gates(done.returncode, status, done.stdout + done.stderr)


def _run_gates(
    root: Path, name: str, tests: dict[Path, tuple[str, ...]], full: bool = False
) -> Gates:
    """The tests of `tests`, plus every test of those files that names `name`.
    A `full` run also runs the hook's own unit test file and the registration
    gate whole."""
    selection = " or ".join([name, *(t for names in tests.values() for t in names)])
    runs = [_pytest(root, [str(rel) for rel in tests] + ["-k", selection])]
    if full:
        runs.append(_pytest(root, [str(UNIT_TESTS_REL / f"test_{name}.py")]))
        runs.append(_pytest(root, [str(REGISTRATION_GATE)]))
    return Gates(
        max(run.returncode for run in runs),
        {key: value for run in runs for key, value in run.status.items()},
        "\n".join(run.output for run in runs),
    )


def _failure_sections(output: str) -> dict[str, str]:
    """`test name[param] -> its own report section` of a `--tb=short` run."""
    parts = re.split(r"^_{3,} (.+?) _{3,}$", output, flags=re.MULTILINE)
    return {
        parts[i]: re.split(r"^={3,}", parts[i + 1], flags=re.MULTILINE)[0]
        for i in range(1, len(parts), 2)
    }


@dataclass(frozen=True)
class Scaffolded:
    request: hook_add.Request
    root: Path
    before: dict[str, tuple[bytes, int] | None]
    after: dict[str, tuple[bytes, int] | None]
    gates: Gates


@pytest.fixture(
    scope="module",
    params=[("PreToolUse", "Bash"), ("PostToolUse", "Edit")],
    ids=["pre-tool-use-bash", "post-tool-use-edit"],
)
def scaffolded(request, pristine: Path, tmp_path_factory) -> Scaffolded:
    """A copy with a hook scaffolded into it and the gates run once."""
    event, matcher = request.param
    root = shutil.copytree(pristine, tmp_path_factory.mktemp("scaffolded") / "repo")
    before = _snapshot(root)
    asked = hook_add.Request("dev-team", _HOOK_NAME, event, matcher, "advisory")
    hook_add.scaffold(asked, root)
    after = _snapshot(root)
    gates = _run_gates(root, _HOOK_NAME, _GATE_TESTS, full=True)
    return Scaffolded(asked, root, before, after, gates)


def _gates_not_passing(
    status: dict[str, str], expected: dict[Path, tuple[str, ...]]
) -> list[str]:
    """The `file::test` of every expected gate with no PASSED result: a name
    that matches no test (a typo, a rename) is listed, not skipped."""
    passed = {_base(key) for key, value in status.items() if value == "PASSED"}
    return [
        f"{rel.name}::{name}"
        for rel, names in expected.items()
        for name in names
        if f"{rel.name}::{name}" not in passed
    ]


def test_scaffold_output_passes_the_hook_registration_and_channel_gates(
    scaffolded: Scaffolded,
) -> None:
    gates = scaffolded.gates

    assert gates.returncode == 0, gates.output
    assert _gates_not_passing(gates.status, _EXPECTED_PASSING) == []
    assert [key for key in _MUST_PASS if gates.status.get(key) != "PASSED"] == []
    assert {v for v in gates.status.values()} == {"PASSED"}, "a gate was skipped"


def test_a_post_tool_use_bash_scaffold_passes_the_gates(tree: Path) -> None:
    asked = hook_add.Request("dev-team", _HOOK_NAME, "PostToolUse", "Bash", "advisory")
    hook_add.scaffold(asked, tree)

    gates = _run_gates(tree, _HOOK_NAME, _GATE_TESTS, full=True)

    assert gates.returncode == 0, gates.output
    assert _gates_not_passing(gates.status, _EXPECTED_PASSING) == []
    assert [key for key in _MUST_PASS if gates.status.get(key) != "PASSED"] == []
    assert set(gates.status.values()) == {"PASSED"}, "a gate was skipped"


def test_a_gate_name_that_matches_no_test_is_reported_not_skipped() -> None:
    status = {f"{CHANNELS.name}::{_DISPOSITION}": "PASSED"}
    expected = {CHANNELS: (_DISPOSITION, f"{_DISPOSITION}_typo")}

    assert _gates_not_passing(status, expected) == [
        f"{CHANNELS.name}::{_DISPOSITION}_typo"
    ]


def test_a_gate_that_ran_but_did_not_pass_is_reported() -> None:
    status = {f"{CHANNELS.name}::{_DISPOSITION}[x]": "FAILED"}

    assert _gates_not_passing(status, {CHANNELS: (_DISPOSITION,)}) == [
        f"{CHANNELS.name}::{_DISPOSITION}"
    ]


def test_running_the_gates_leaves_the_copy_as_the_scaffold_wrote_it(
    scaffolded: Scaffolded,
) -> None:
    assert _snapshot(scaffolded.root) == scaffolded.after


def test_the_scaffold_adds_two_files_and_only_lines_and_two_commas_to_five_others(
    scaffolded: Scaffolded,
) -> None:
    before, after = scaffolded.before, scaffolded.after
    new = {path for path in after if path not in before}
    changed = {path for path in before if after.get(path) != before[path]}

    assert new == {
        str(PLUGIN_REL / "hooks" / f"{_HOOK_NAME}.py"),
        str(UNIT_TESTS_REL / f"test_{_HOOK_NAME}.py"),
    }
    assert changed == {
        str(rel) for rel in (HOOKS_JSON, SETTINGS_JSON, CASES, CHANNELS, WIRING)
    }
    for path in changed:
        old = before[path][0].decode("utf-8").splitlines()
        new = after[path][0].decode("utf-8").splitlines()
        if path in (str(HOOKS_JSON), str(SETTINGS_JSON)):
            _added_lines_after_one_comma(old, new)
        else:
            _added_lines(old, new)


def test_the_new_hook_file_is_executable_like_the_others(
    scaffolded: Scaffolded,
) -> None:
    hook = scaffolded.root / PLUGIN_REL / "hooks" / f"{_HOOK_NAME}.py"
    other = scaffolded.root / PLUGIN_REL / "hooks" / "bash_retry_guard.py"

    assert hook.stat().st_mode & 0o777 == other.stat().st_mode & 0o777


def test_each_registration_file_holds_one_entry_with_the_requested_event_and_matcher(
    scaffolded: Scaffolded,
) -> None:
    asked = scaffolded.request

    for rel, form in _FORMS.items():
        data = json.loads((scaffolded.root / rel).read_text(encoding="utf-8"))
        found = [
            (event, group.get("matcher"), hook["command"])
            for event, groups in data["hooks"].items()
            for group in groups
            for hook in group["hooks"]
            if _HOOK_NAME in hook["command"]
        ]
        assert found == [(asked.event, asked.matcher, form.replace('\\"', '"'))], (
            rel.name
        )


def _arrange_helper_of(source: str, target: str, key: str) -> str:
    """The name the warning row for `key` in `target` passes as `arrange`."""
    table = hook_add.find_table(ast.parse(source), target)
    row = table.values[[k.value for k in table.keys].index(key)]
    (call,) = [n for n in ast.walk(row) if isinstance(n, ast.Call)]
    (arrange,) = [k.value for k in call.keywords if k.arg == "arrange"]
    return arrange.id


@pytest.mark.parametrize(
    ("event", "matcher", "table", "helper"),
    [
        pytest.param(
            "PreToolUse", "Bash", "_WARNING_CASES", "_plain_command", id="pre-bash"
        ),
        pytest.param(
            "PostToolUse",
            "Bash",
            "_POST_TOOL_USE_WARNING_CASES",
            "_plain_command",
            id="post-bash",
        ),
        pytest.param(
            "PreToolUse", "Edit", "_WARNING_CASES", "_source_write", id="pre-edit"
        ),
        pytest.param(
            "PostToolUse",
            "Edit|Write",
            "_POST_TOOL_USE_WARNING_CASES",
            "_source_write",
            id="post-edit-or-write",
        ),
    ],
)
def test_the_planned_warning_row_is_in_the_events_table_with_the_matchers_helper(
    tree: Path, event: str, matcher: str, table: str, helper: str
) -> None:
    asked = hook_add.Request("dev-team", _HOOK_NAME, event, matcher, "advisory")
    before = _snapshot(tree)

    plan = hook_add.plan_scaffold(asked, tree)

    cases = plan[tree / CASES].decode("utf-8")
    other = {"_WARNING_CASES", "_POST_TOOL_USE_WARNING_CASES"} - {table}
    assert f"{_HOOK_NAME}.py" in _source_keys(cases, table)
    assert all(f"{_HOOK_NAME}.py" not in _source_keys(cases, t) for t in other)
    assert _arrange_helper_of(cases, table, f"{_HOOK_NAME}.py") == helper
    assert _snapshot(tree) == before


def _drop_row(root: Path, asked: hook_add.Request, target: str) -> None:
    path = root / TABLE_FILES[target]
    text = path.read_text(encoding="utf-8")
    row = textwrap.indent(hook_add.row_text(target, asked), "    ") + "\n"
    assert text.count(row) == 1
    path.write_text(text.replace(row, ""), encoding="utf-8")


def _warning_target(asked: hook_add.Request) -> str:
    return (
        "_WARNING_CASES"
        if asked.event == "PreToolUse"
        else "_POST_TOOL_USE_WARNING_CASES"
    )


def _assert_only_gate_fails_naming_hook(
    copy: Path, gate_file: Path, gate_test: str
) -> None:
    """Run one gate test in `copy`: only that test fails, and its failure
    section names the hook."""
    gates = _run_gates(copy, _HOOK_NAME, {gate_file: (gate_test,)})

    assert gates.returncode != 0
    failed = {key for key, value in gates.status.items() if value == "FAILED"}
    assert {_base(key) for key in failed} == {f"{gate_file.name}::{gate_test}"}, (
        gates.output
    )
    sections = _failure_sections(gates.output)
    for key in failed:
        own = sections.get(key.split("::", 1)[1], "")
        assert _HOOK_NAME in own, f"{key} does not name the hook:\n{own}"


def _assert_removal_fails_its_gate(
    scaffolded: Scaffolded, tmp_path: Path, row: str
) -> None:
    asked = scaffolded.request
    target, gate_file, gate_test = {
        "registry": ("REGISTRY", BLOCK_CHANNELS, _REGISTERED_DECLARED),
        "warning-case": (
            _warning_target(asked),
            CHANNELS,
            _PRE_CASE if asked.event == "PreToolUse" else _POST_CASE,
        ),
        "disposition": ("_DISPOSITION_ROWS", CHANNELS, _DISPOSITION),
        "crash": ("_CRASH_ROWS", WIRING, _CRASH_ROW),
    }[row]
    assert gate_test in _GATE_TESTS[gate_file], (
        "the removal test names a gate the run omits"
    )
    copy = shutil.copytree(scaffolded.root, tmp_path / "repo")
    _drop_row(copy, asked, target)

    _assert_only_gate_fails_naming_hook(copy, gate_file, gate_test)


# One event runs the rows that do not depend on it; the warning case row lands in
# a different table per event, so it runs for both.
_PRE_TOOL_USE_BASH = [pytest.param(("PreToolUse", "Bash"), id="pre-tool-use-bash")]


@pytest.mark.parametrize("row", ["registry", "disposition", "crash"])
@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_removing_a_declared_row_fails_the_matching_gate_naming_the_hook(
    scaffolded: Scaffolded, tmp_path: Path, row: str
) -> None:
    _assert_removal_fails_its_gate(scaffolded, tmp_path, row)


def test_removing_the_warning_case_row_fails_the_matching_gate_naming_the_hook(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    _assert_removal_fails_its_gate(scaffolded, tmp_path, "warning-case")


def _run_generated_hook(
    scaffolded: Scaffolded, tmp_path: Path, stdin: str
) -> subprocess.CompletedProcess[str]:
    """The generated hook, run from a private copy of the scaffolded tree."""
    copy = shutil.copytree(scaffolded.root, tmp_path / "repo")
    return subprocess.run(
        [sys.executable, str(copy / PLUGIN_REL / "hooks" / f"{_HOOK_NAME}.py")],
        input=stdin,
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={**_child_env(), "CLAUDE_PROJECT_DIR": str(tmp_path)},
        check=False,
        timeout=_QUICK_TIMEOUT,
    )


@pytest.mark.parametrize(
    "stdin",
    [
        pytest.param("", id="empty"),
        pytest.param("   ", id="blank"),
        pytest.param("{not json", id="not-json"),
        pytest.param("[]", id="json-that-is-not-an-object"),
    ],
)
def test_the_generated_hook_writes_nothing_and_exits_zero_without_a_usable_payload(
    scaffolded: Scaffolded, tmp_path: Path, stdin: str
) -> None:
    done = _run_generated_hook(scaffolded, tmp_path, stdin)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


@pytest.mark.parametrize(
    "stdin",
    [
        pytest.param('{"cwd": "x"}', id="object-with-cwd"),
        pytest.param('{"tool_name": "Bash"}', id="object-with-tool-name"),
        pytest.param("{}", id="empty-object"),
    ],
)
def test_the_generated_hook_writes_one_json_object_and_exits_zero_for_an_object_payload(
    scaffolded: Scaffolded, tmp_path: Path, stdin: str
) -> None:
    done = _run_generated_hook(scaffolded, tmp_path, stdin)

    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout.count("\n") == 1 and done.stdout.endswith("\n")
    assert json.loads(done.stdout) == {
        "hookSpecificOutput": {
            "hookEventName": scaffolded.request.event,
            "additionalContext": _PLACEHOLDER_WARNING,
        }
    }


def test_the_generated_hook_never_writes_to_a_stream_itself(
    scaffolded: Scaffolded,
) -> None:
    hook = scaffolded.root / PLUGIN_REL / "hooks" / f"{_HOOK_NAME}.py"
    tree = ast.parse(hook.read_text(encoding="utf-8"))

    direct_writes = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Name) and node.func.id == "print")
            or (isinstance(node.func, ast.Attribute) and node.func.attr == "write")
        )
    ]

    assert direct_writes == []


def _guarded_calls(tree: ast.Module) -> list[ast.Call]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "guarded"
        and node.args
        and isinstance(node.args[0], ast.Name)
        and node.args[0].id == "main"
    ]


def test_the_generated_hook_enters_through_guarded_with_no_error_handler(
    scaffolded: Scaffolded,
) -> None:
    hook = scaffolded.root / PLUGIN_REL / "hooks" / f"{_HOOK_NAME}.py"
    tree = ast.parse(hook.read_text(encoding="utf-8"))

    (entry,) = _guarded_calls(tree)

    assert [a.value for a in entry.args[1:] if isinstance(a, ast.Constant)] == [
        _HOOK_NAME
    ]
    assert entry.keywords == [], "on_error would swallow a crash"


def test_the_guarded_entry_check_sees_a_hook_that_calls_main_directly() -> None:
    tree = ast.parse("if __name__ == '__main__':\n    sys.exit(main())\n")

    assert _guarded_calls(tree) == []


def test_the_scaffold_command_prints_the_files_it_wrote(tree: Path) -> None:
    result = _run_cli(tree, {}, SCRIPT, "scaffold")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "OK scaffolded fresh_hook",
        f"  {PLUGIN_REL / 'hooks' / 'fresh_hook.py'}",
        f"  {UNIT_TESTS_REL / 'test_fresh_hook.py'}",
        f"  {HOOKS_JSON}",
        f"  {SETTINGS_JSON}",
        f"  {CASES}",
        f"  {CHANNELS}",
        f"  {WIRING}",
    ]
    assert result.stderr == ""


def test_the_templates_leave_no_placeholder_unfilled(tmp_path: Path) -> None:
    values = {"name": "x_hook", "event": "PreToolUse", "warning": '"w"'}

    for template in ("advisory_hook.py.tmpl", "hook_test.py.tmpl"):
        text = hook_add.render(template, values)
        assert "{{" not in text
        compile(text, template, "exec")

    with pytest.raises(ValueError, match="placeholder with no value"):
        hook_add.render("advisory_hook.py.tmpl", {"name": "x_hook"})


def _rendered_unit_test(event: str = "PreToolUse") -> ast.Module:
    values = {"name": "x_hook", "event": event, "warning": '"w"'}
    return ast.parse(hook_add.render("hook_test.py.tmpl", values))


def test_the_generated_unit_test_bounds_the_process_it_starts() -> None:
    (run,) = [
        node
        for node in ast.walk(_rendered_unit_test())
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "subprocess.run"
    ]

    assert "timeout" in {keyword.arg for keyword in run.keywords}


def test_the_generated_unit_test_does_not_name_a_tool_the_hook_ignores() -> None:
    constants = {
        node.value
        for node in ast.walk(_rendered_unit_test())
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }

    assert not [text for text in constants if "Bash" in text]


def test_the_generated_unit_test_runs_its_no_output_inputs_as_one_parametrized_test() -> (
    None
):
    tests = [
        node
        for node in _rendered_unit_test().body
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    ]

    assert [t.name for t in tests] == [
        "test_it_writes_nothing_and_exits_zero_without_a_usable_payload",
        "test_it_warns_through_one_json_object_naming_the_event",
    ]
    assert any(
        ast.unparse(d).startswith("pytest.mark.parametrize")
        for d in tests[0].decorator_list
    )


# --- a blocking request -----------------------------------------------------------


def test_check_for_a_blocking_hook_prints_ok_and_writes_nothing(
    pristine: Path,
) -> None:
    before = _snapshot(pristine)

    result = _run_cli(pristine, {"disposition": "blocking"})

    assert (result.returncode, result.stdout, result.stderr) == (0, "OK\n", "")
    assert _snapshot(pristine) == before


def test_check_for_a_blocking_hook_refuses_a_bad_row_table_as_an_advisory_one_does(
    tree: Path,
) -> None:
    _set_table("_CRASH_ROWS", '    "a": 1, "z": 2,\n')(tree)

    blocking = _run_cli(tree, {"disposition": "blocking"})
    advisory = _run_cli(tree, {})

    for result in (blocking, advisory):
        assert result.returncode != 0
        assert "[reason=entries-share-a-line:_CRASH_ROWS]" in result.stderr


def test_check_for_a_blocking_hook_refuses_a_table_only_a_blocking_hook_needs(
    tree: Path,
) -> None:
    _set_table("ALLOW_STATES", '    "a": 1, "z": 2,\n')(tree)

    blocking = _run_cli(tree, {"disposition": "blocking"})
    advisory = _run_cli(tree, {})

    assert "[reason=entries-share-a-line:ALLOW_STATES]" in blocking.stderr
    assert advisory.returncode == 0


def test_check_for_a_blocking_hook_still_refuses_a_request_that_cannot_be_scaffolded(
    pristine: Path,
) -> None:
    before = _snapshot(pristine)

    result = _run_cli(pristine, {"disposition": "blocking", "event": "Stop"})

    assert result.returncode != 0
    assert "REFUSED unsupported-event:" in result.stderr
    assert _snapshot(pristine) == before


@pytest.mark.parametrize("command", ["check", "scaffold"])
def test_the_user_remedy_flag_is_refused_for_an_advisory_hook_and_writes_nothing(
    tree: Path, command: str
) -> None:
    before = _snapshot(tree)

    result = _run_cli(tree, {"user_remedy": True}, SCRIPT, command)

    assert result.returncode == 2
    assert "--user-remedy applies to a blocking hook only" in result.stderr
    assert _snapshot(tree) == before


@pytest.mark.parametrize(
    ("overrides", "raised"),
    [
        pytest.param({"name": "../x"}, hook_add.Refusal, id="invalid-name"),
        pytest.param({"matcher": " "}, hook_add.Refusal, id="empty-matcher"),
        pytest.param({"event": "Stop"}, hook_add.Refusal, id="unsupported-event"),
    ],
)
def test_a_refused_scaffold_writes_nothing_even_when_a_killed_proof_left_a_backup(
    tree: Path, overrides: dict, raised: type[Exception]
) -> None:
    _leave_a_broken_hook(tree)
    before = _snapshot(tree)

    with pytest.raises(raised):
        hook_add.scaffold(hook_add.Request(**{**VALID, **overrides}), tree)

    assert _snapshot(tree) == before


# --- a failed write restores every file ---------------------------------------------


class _FailAt:
    """A `write` that fails on call number `index` (1-based), before or after it
    has written that file; earlier calls write normally. With `keep_failing`,
    every later call fails too, so a restore cannot succeed.

    double-waiver: B1 - write_atomic opens file handles; a real write failure
    needs a full or read-only disk
    """

    def __init__(
        self, index: int, after_writing: bool, keep_failing: bool = False
    ) -> None:
        self.index, self.after_writing = index, after_writing
        self.keep_failing = keep_failing
        self.calls, self.fired = 0, False
        self.writer = hook_add.write_atomic

    def __call__(self, path: Path, data: bytes) -> None:
        self.calls += 1
        if self.calls == self.index:
            self.fired = True
            if self.after_writing:
                self.writer(path, data)
            raise OSError("disk full")
        if self.fired and self.keep_failing:
            raise OSError("read-only")
        self.writer(path, data)


@pytest.fixture(scope="module")
def planned_files(pristine: Path) -> int:
    asked = hook_add.Request(**VALID)
    return len(hook_add.plan_scaffold(asked, pristine))


@pytest.mark.parametrize("after_writing", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("position", ["first", "middle", "last"])
def test_a_forced_write_failure_leaves_the_copy_byte_identical_with_the_same_modes(
    tree: Path, planned_files: int, position: str, after_writing: bool
) -> None:
    before = _snapshot(tree)
    index = {"first": 1, "middle": planned_files // 2 + 1, "last": planned_files}[
        position
    ]
    write = _FailAt(index, after_writing)

    with pytest.raises(OSError, match="disk full"):
        hook_add.scaffold(hook_add.Request(**VALID), tree, write=write)

    assert write.fired
    assert _snapshot(tree) == before


def test_a_failure_to_set_the_hook_mode_after_every_write_leaves_the_copy_unchanged(
    tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = _snapshot(tree)

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise PermissionError("chmod denied")

    monkeypatch.setattr(Path, "chmod", refuse)
    with pytest.raises(PermissionError, match="chmod denied"):
        hook_add.scaffold(hook_add.Request(**VALID), tree)

    assert _snapshot(tree) == before


_CHANGED_BY_A_SCAFFOLD = (HOOKS_JSON, SETTINGS_JSON, CASES, CHANNELS, WIRING)


def _write_that_cannot_be_undone(planned_files: int) -> _FailAt:
    """A `write` that lets every planned file be written, fails after the last
    one, and then fails every restore: all five changed files stay changed."""
    return _FailAt(planned_files, after_writing=True, keep_failing=True)


def test_a_failure_to_restore_is_reported_with_every_file_left_behind(
    tree: Path, planned_files: int
) -> None:
    write = _write_that_cannot_be_undone(planned_files)

    with pytest.raises(hook_add.Unrestored) as failed:
        hook_add.scaffold(hook_add.Request(**VALID), tree, write=write)

    assert sorted(failed.value.paths) == sorted(
        str(tree / rel) for rel in _CHANGED_BY_A_SCAFFOLD
    )
    assert not (tree / PLUGIN_REL / "hooks" / f"{_HOOK_NAME}.py").exists()
    assert not (tree / UNIT_TESTS_REL / f"test_{_HOOK_NAME}.py").exists()


def _main(*argv: str, write=hook_add.write_atomic) -> int:
    return hook_add.main(list(argv), write=write)


def _request_argv(command: str, root: Path, event: str = "PreToolUse") -> list[str]:
    matcher = [] if command == "prove" else ["--matcher", "Bash"]
    return [
        *(command, "--root", str(root), "--name", _HOOK_NAME, "--event", event),
        *matcher,
        *("--disposition", "advisory"),
    ]


def test_the_command_reports_the_files_it_could_not_restore_and_not_that_all_is_well(
    tree: Path, planned_files: int, capsys: pytest.CaptureFixture[str]
) -> None:
    write = _write_that_cannot_be_undone(planned_files)

    code = _main(*_request_argv("scaffold", tree), write=write)

    err = capsys.readouterr().err
    assert code == 1
    assert err.startswith("FAILED ")
    assert "every file is as it was" not in err
    left = err.split("these files were left changed: ", 1)[1].strip().split(", ")
    assert sorted(left) == sorted(str(tree / rel) for rel in _CHANGED_BY_A_SCAFFOLD)


def test_a_failed_write_exits_non_zero_through_the_command(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _snapshot(tree)

    code = _main(*_request_argv("scaffold", tree), write=_FailAt(1, False))

    assert code == 1
    assert capsys.readouterr().err == "FAILED disk full; every file is as it was\n"
    assert _snapshot(tree) == before


# --- the proof: the gate fails when the hook is broken -----------------------------

_PROOF_LINE = "PROOF: gate failed under mutation, passed after restore"
_WARNING_GATE_TEST = (
    f"{CHANNELS}::test_a_non_block_run_writes_its_declared_warning_or_nothing"
)


def _hook_in(root: Path) -> Path:
    return root / PLUGIN_REL / "hooks" / f"{_HOOK_NAME}.py"


def _backup_in(root: Path) -> Path:
    return _hook_in(root).with_name(f"{_HOOK_NAME}.py.prove-backup")


def _run_of(**results: str) -> hook_add.GateRun:
    """A gate run whose tests of the new hook have the given results, by name."""
    return hook_add.GateRun(
        {
            f"{_WARNING_GATE_TEST}[{_HOOK_NAME}:{case}]": r
            for case, r in results.items()
        },
        "",
    )


class _ScriptedGate:
    """A gate that returns each of `runs` in turn, and records the hook's text at
    each call.

    double-waiver: B1 - the real gate starts a pytest subprocess
    """

    def __init__(self, root: Path, *runs: hook_add.GateRun) -> None:
        self.root, self.runs, self.seen = root, list(runs), []

    def __call__(self, root, name, mutation) -> hook_add.GateRun:
        self.seen.append(_hook_in(self.root).read_text(encoding="utf-8"))
        return self.runs[len(self.seen) - 1]


class _RecordingGate:
    """The real gate, recording the hook's text and the run at each call."""

    def __init__(self, root: Path) -> None:
        self.root, self.seen, self.runs = root, [], []

    def __call__(self, root, name, mutation) -> hook_add.GateRun:
        self.seen.append(_hook_in(self.root).read_text(encoding="utf-8"))
        self.runs.append(hook_add.run_gate(root, name, mutation))
        return self.runs[-1]


ADVISORY_MUTATION = hook_add.MUTATIONS["advisory"]
_POST_TOOL_USE_EDIT = [pytest.param(("PostToolUse", "Edit"), id="post-tool-use-edit")]


@pytest.mark.parametrize("scaffolded", _POST_TOOL_USE_EDIT, indirect=True)
def test_the_proof_sees_the_gate_fail_under_the_mutation_then_pass_after_the_restore(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    original = _hook_in(root).read_text(encoding="utf-8")
    before = _snapshot(root)
    gate = _RecordingGate(root)

    line = hook_add.prove(
        _HOOK_NAME, scaffolded.request.event, root, ADVISORY_MUTATION, gate=gate
    )

    assert line == _PROOF_LINE
    broken, healthy = gate.seen
    assert "print(WARNING)" in broken and "advise(" not in broken
    assert healthy == original
    under_mutation, after_restore = gate.runs
    assert any(
        key.endswith(f"[{_HOOK_NAME}:placeholder]") and result == "FAILED"
        for key, result in under_mutation.status.items()
    )
    assert after_restore.status
    assert set(after_restore.status.values()) == {"PASSED"}
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_the_prove_command_prints_the_proof_line_and_leaves_the_tree_as_it_was(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    argv = [sys.executable, str(SCRIPT), "prove", "--root", str(root)]
    argv += ["--name", _HOOK_NAME, "--event", scaffolded.request.event]
    argv += ["--disposition", "advisory"]

    done = subprocess.run(
        argv,
        capture_output=True,
        text=True,
        check=False,
        env=_child_env(),
        timeout=_PYTEST_TIMEOUT,
    )

    assert (done.returncode, done.stdout, done.stderr) == (0, _PROOF_LINE + "\n", "")
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_gate_that_does_not_fail_under_the_mutation_exits_non_zero_with_the_file_restored(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    # A copy of the script whose mutation is a comment added to the same call:
    # the hook behaves as before, so no gate fails.
    source = SCRIPT.read_text(encoding="utf-8")
    assert source.count('"print(WARNING)",') == 1
    copy = _script_copy(
        tmp_path,
        source.replace('"print(WARNING)",', "'advise(\"{event}\", WARNING)  # ok',"),
    )

    done = subprocess.run(
        [
            sys.executable,
            str(copy),
            "prove",
            "--root",
            str(root),
            "--name",
            _HOOK_NAME,
            "--event",
            scaffolded.request.event,
            "--disposition",
            "advisory",
        ],
        capture_output=True,
        text=True,
        check=False,
        env=_child_env(),
        timeout=_PYTEST_TIMEOUT,
    )

    assert done.returncode == 1
    assert done.stdout == ""
    assert done.stderr.startswith("NOT PROVEN: ")
    assert done.stderr.endswith(" [reason=gate-did-not-fail]\n")
    assert _snapshot(root) == before


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(lambda text: text.replace("advise(", "other("), id="absent"),
        pytest.param(
            lambda text: text + '\nadvise("PreToolUse", WARNING)\n', id="duplicated"
        ),
    ],
)
@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_the_swap_is_refused_when_the_call_text_is_absent_or_duplicated(
    scaffolded: Scaffolded, tmp_path: Path, edit
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    hook = _hook_in(root)
    hook.write_text(edit(hook.read_text(encoding="utf-8")), encoding="utf-8")
    before = _snapshot(root)
    gate = _ScriptedGate(root)

    with pytest.raises(hook_add.ProofFailure) as failed:
        hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate)

    assert failed.value.reason == "mutation-not-once"
    assert gate.seen == [], "the gate ran against a hook that was not broken"
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_gate_that_selects_no_test_is_reported_and_the_file_is_restored(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    gate = _ScriptedGate(root, hook_add.GateRun({}, "collected 0 items"))

    with pytest.raises(hook_add.ProofFailure) as failed:
        hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate)

    assert failed.value.reason == "no-test-selected"
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_gate_that_still_fails_after_the_restore_is_reported_and_the_file_is_restored(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    gate = _ScriptedGate(
        root, _run_of(placeholder="FAILED"), _run_of(placeholder="FAILED")
    )

    with pytest.raises(hook_add.ProofFailure) as failed:
        hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate)

    assert failed.value.reason == "gate-fails-after-restore"
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_failing_test_of_another_hook_does_not_count_as_the_gate_failing(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    other = hook_add.GateRun({f"{_WARNING_GATE_TEST}[other_hook:x]": "FAILED"}, "")
    gate = _ScriptedGate(root, other)

    with pytest.raises(hook_add.ProofFailure) as failed:
        hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate)

    assert failed.value.reason == "gate-did-not-fail"


def _leave_a_killed_proof(root: Path, name: str, event: str) -> bytes:
    """Arrange the files a proof killed under the mutation leaves: the hook
    broken and a backup of its original bytes. Returns the original bytes."""
    hook = root / PLUGIN_REL / "hooks" / f"{name}.py"
    original = hook.read_bytes()
    broken = original.decode("utf-8").replace(
        f'advise("{event}", WARNING)', "print(WARNING)"
    )
    assert broken != original.decode("utf-8")
    hook.with_name(f"{name}.py.prove-backup").write_bytes(original)
    hook.write_bytes(broken.encode("utf-8"))
    return original


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_the_next_proof_restores_a_hook_a_killed_proof_left_broken_before_it_starts(
    scaffolded: Scaffolded,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    original = _leave_a_killed_proof(root, _HOOK_NAME, "PreToolUse")
    assert _snapshot(root) != before
    gate = _ScriptedGate(
        root, _run_of(placeholder="FAILED"), _run_of(placeholder="PASSED")
    )

    line = hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate)

    assert line == _PROOF_LINE
    assert gate.seen[1] == original.decode("utf-8")
    assert f"RESTORED {_HOOK_NAME}.py" in capsys.readouterr().err
    assert _snapshot(root) == before


def test_the_next_scaffold_restores_a_hook_a_killed_proof_left_broken_first(
    pristine: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = shutil.copytree(pristine, tmp_path / "repo")
    hook = root / PLUGIN_REL / "hooks" / "left_broken.py"
    original = b'advise("PreToolUse", WARNING)\n'
    hook.write_bytes(original)
    _leave_a_killed_proof(root, "left_broken", "PreToolUse")
    assert hook.read_bytes() == b"print(WARNING)\n"

    code = hook_add.main(
        [
            "scaffold",
            "--root",
            str(root),
            "--name",
            _HOOK_NAME,
            "--event",
            "PreToolUse",
            "--matcher",
            "Bash",
            "--disposition",
            "advisory",
        ]
    )

    assert code == 0, capsys.readouterr().err
    assert hook.read_bytes() == original
    assert not hook.with_name("left_broken.py.prove-backup").exists()
    assert _hook_in(root).is_file()


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_hook_that_cannot_be_restored_keeps_its_backup_and_the_next_proof_repairs_it(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    original = _hook_in(root).read_bytes()
    # Writes 1 and 2 are the backup and the broken hook; 3 is the restore.
    write = _FailAt(3, after_writing=False, keep_failing=True)
    gate = _ScriptedGate(root, _run_of(placeholder="FAILED"))

    with pytest.raises(hook_add.Unrestored) as failed:
        hook_add.prove(
            _HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate, write=write
        )

    assert failed.value.paths == [str(_hook_in(root))]
    assert _backup_in(root).read_bytes() == original
    assert _hook_in(root).read_bytes() != original

    repair = _ScriptedGate(
        root, _run_of(placeholder="FAILED"), _run_of(placeholder="PASSED")
    )
    hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=repair)

    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_backup_that_is_already_gone_when_the_gate_ends_is_not_an_error(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)

    class RemovesTheBackup(_ScriptedGate):
        def __call__(self, root, name, mutation) -> hook_add.GateRun:
            _backup_in(root).unlink(missing_ok=True)
            return super().__call__(root, name, mutation)

    gate = RemovesTheBackup(
        root, _run_of(placeholder="FAILED"), _run_of(placeholder="PASSED")
    )

    line = hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate)

    assert line == _PROOF_LINE
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_backup_that_cannot_be_removed_is_reported_with_the_hook_back_as_it_was(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    original = _hook_in(root).read_bytes()

    class ReplacesTheBackupWithADirectory(_ScriptedGate):
        def __call__(self, root, name, mutation) -> hook_add.GateRun:
            _backup_in(root).unlink()
            _backup_in(root).mkdir()
            return super().__call__(root, name, mutation)

    gate = ReplacesTheBackupWithADirectory(root, _run_of(placeholder="FAILED"))

    with pytest.raises(hook_add.Unrestored) as failed:
        hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate)

    assert failed.value.paths == [str(_backup_in(root))]
    assert _hook_in(root).read_bytes() == original


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
@pytest.mark.parametrize(
    "interrupt",
    [
        pytest.param(KeyboardInterrupt(), id="keyboard-interrupt"),
        pytest.param(
            hook_add.ProofFailure("gate-timeout", "the gate ran too long"), id="timeout"
        ),
    ],
)
def test_a_gate_that_is_interrupted_leaves_the_hook_original_and_the_backup_gone(
    scaffolded: Scaffolded, tmp_path: Path, interrupt: BaseException
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    original = _hook_in(root).read_bytes()

    # double-waiver: B1 - the real gate starts a pytest subprocess
    def interrupted(*_args: object) -> hook_add.GateRun:
        assert _backup_in(root).read_bytes() == original
        raise interrupt

    with pytest.raises(type(interrupt)) as raised:
        hook_add.prove(
            _HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=interrupted
        )

    assert raised.value is interrupt
    assert _hook_in(root).read_bytes() == original
    assert not _backup_in(root).exists()
    assert _snapshot(root) == before


def test_the_gate_run_that_times_out_is_a_proof_failure_with_its_own_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def too_slow(argv, **_kwargs):
        raise subprocess.TimeoutExpired(argv, 1)

    # double-waiver: B3 - a real gate timeout takes the full 600 seconds
    monkeypatch.setattr(hook_add.subprocess, "run", too_slow)

    with pytest.raises(hook_add.ProofFailure) as failed:
        hook_add.run_gate(tmp_path, _HOOK_NAME, ADVISORY_MUTATION)

    assert failed.value.reason == "gate-timeout"


def test_a_scaffold_that_is_interrupted_restores_every_file_and_re_raises(
    tree: Path,
) -> None:
    before = _snapshot(tree)
    calls = []

    # double-waiver: B1 - write_atomic opens file handles; a real interrupt
    # needs a signal at the right instant
    def interrupted(path: Path, data: bytes) -> None:
        calls.append(path)
        hook_add.write_atomic(path, data)
        if len(calls) == 3:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        hook_add.scaffold(hook_add.Request(**VALID), tree, write=interrupted)

    assert calls[:3] == [
        tree / PLUGIN_REL / "hooks" / f"{_HOOK_NAME}.py",
        tree / UNIT_TESTS_REL / f"test_{_HOOK_NAME}.py",
        tree / HOOKS_JSON,
    ]
    assert _snapshot(tree) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
@pytest.mark.parametrize(
    "healthy",
    [
        pytest.param(hook_add.GateRun({}, "collected 0 items"), id="nothing-selected"),
        pytest.param(
            hook_add.GateRun({f"{_WARNING_GATE_TEST}[other_hook:x]": "PASSED"}, ""),
            id="only-another-hook",
        ),
    ],
)
def test_a_healthy_run_that_selects_no_test_of_this_hook_is_its_own_failure(
    scaffolded: Scaffolded, tmp_path: Path, healthy: hook_add.GateRun
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    gate = _ScriptedGate(root, _run_of(placeholder="FAILED"), healthy)

    with pytest.raises(hook_add.ProofFailure) as failed:
        hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate)

    assert failed.value.reason == "no-test-selected-after-restore"
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_red_test_of_another_hook_is_not_blamed_on_this_one(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    healthy = hook_add.GateRun(
        {
            **_run_of(placeholder="PASSED").status,
            f"{_WARNING_GATE_TEST}[other_hook:x]": "FAILED",
        },
        "",
    )
    gate = _ScriptedGate(root, _run_of(placeholder="FAILED"), healthy)

    assert (
        hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate)
        == _PROOF_LINE
    )
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_missing_hook_file_is_reported_and_nothing_is_written(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    _hook_in(root).unlink()
    before = _snapshot(root)
    gate = _ScriptedGate(root)

    with pytest.raises(hook_add.ProofFailure) as failed:
        hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate)

    assert failed.value.reason == "no-hook-file"
    assert gate.seen == []
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_backup_that_cannot_be_written_whole_never_replaces_an_intact_hook(
    scaffolded: Scaffolded, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    real_write_bytes = Path.write_bytes

    def fails_midway(self: Path, data: bytes) -> int:
        if "prove-backup" in self.name:
            real_write_bytes(self, data[: len(data) // 2])
            raise OSError("disk full")
        return real_write_bytes(self, data)

    monkeypatch.setattr(Path, "write_bytes", fails_midway)
    gate = _ScriptedGate(root)
    with pytest.raises(hook_add.ProofFailure) as failed:
        hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate)
    monkeypatch.undo()

    assert failed.value.reason == "backup-unwritable"
    assert gate.seen == []
    assert _snapshot(root) == before

    healthy = _ScriptedGate(
        root, _run_of(placeholder="FAILED"), _run_of(placeholder="PASSED")
    )
    hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=healthy)
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
@pytest.mark.parametrize("hook_state", ["edited", "deleted", "original"])
def test_a_leftover_backup_never_overwrites_a_hook_that_is_not_the_broken_form(
    scaffolded: Scaffolded,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    hook_state: str,
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    original = _hook_in(root).read_bytes()
    _backup_in(root).write_bytes(original)
    if hook_state == "edited":
        _hook_in(root).write_bytes(original + b"# a hand edit\n")
    elif hook_state == "deleted":
        _hook_in(root).unlink()
    hook_before = _hook_in(root).read_bytes() if _hook_in(root).exists() else None

    restored = hook_add.restore_leftover_backups(root)

    assert restored == []
    assert not _backup_in(root).exists()
    assert (_hook_in(root).read_bytes() if _hook_in(root).exists() else None) == (
        hook_before
    )
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and f"{_HOOK_NAME}.py.prove-backup" in err


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_truncated_leftover_backup_is_removed_and_the_intact_hook_kept(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    original = _hook_in(root).read_bytes()
    _backup_in(root).write_bytes(original[: len(original) // 2])

    assert hook_add.restore_leftover_backups(root) == []
    assert _snapshot(root) == before


def _leave_a_broken_hook(root: Path) -> Path:
    """A hook a killed proof left broken, with its backup. Returns the hook."""
    hook = root / PLUGIN_REL / "hooks" / "left_broken.py"
    hook.write_bytes(b'advise("PreToolUse", WARNING)\n')
    _leave_a_killed_proof(root, "left_broken", "PreToolUse")
    return hook


def test_a_leftover_backup_that_cannot_be_put_back_is_reported_with_the_hook_left_broken(
    tree: Path,
) -> None:
    hook = _leave_a_broken_hook(tree)
    backup = hook.with_name("left_broken.py.prove-backup")
    before = _snapshot(tree)

    with pytest.raises(hook_add.Unrestored) as failed:
        hook_add.restore_leftover_backups(tree, write=_FailAt(1, False))

    assert failed.value.paths == [str(hook), str(backup)]
    assert _snapshot(tree) == before


def test_a_leftover_backup_that_cannot_be_removed_is_reported_after_the_hook_is_put_back(
    tree: Path,
) -> None:
    hook = _leave_a_broken_hook(tree)
    backup = hook.with_name("left_broken.py.prove-backup")
    backup.unlink()
    backup.mkdir()  # cannot be read as a file or removed as one

    with pytest.raises(hook_add.Unrestored) as failed:
        hook_add.restore_leftover_backups(tree)

    assert failed.value.paths == [str(backup)]


def test_the_command_names_the_files_a_failed_repair_left_and_not_that_all_is_well(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hook = _leave_a_broken_hook(tree)
    backup = hook.with_name("left_broken.py.prove-backup")

    code = _main(*_request_argv("prove", tree), write=_FailAt(1, False))

    err = capsys.readouterr().err
    assert code == 1
    assert err.startswith("FAILED ")
    assert "every file is as it was" not in err
    assert err.split("these files were left changed: ", 1)[1].strip() == (
        f"{hook}, {backup}"
    )


def test_a_leftover_backup_is_restored_through_the_write_it_is_given(
    tree: Path,
) -> None:
    hook = _leave_a_broken_hook(tree)
    original = hook_add.backup_path(hook).read_bytes()
    written: list[Path] = []

    # double-waiver: B1 - write_atomic opens file handles; the spy records the seam call
    def spy(path: Path, data: bytes) -> None:
        written.append(path)
        hook_add.write_atomic(path, data)

    assert hook_add.restore_leftover_backups(tree, write=spy) == [hook]
    assert written == [hook]
    assert hook.read_bytes() == original


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        pytest.param({"name": "../x"}, "invalid-name", id="name-with-path"),
        pytest.param({"name": "json"}, "invalid-name", id="stdlib-module"),
        pytest.param({"event": "Stop"}, "unsupported-event", id="unsupported-event"),
    ],
)
def test_a_proof_of_an_invalid_name_or_event_is_refused_before_it_reads_or_writes(
    scaffolded: Scaffolded, tmp_path: Path, overrides: dict, reason: str
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    _leave_a_broken_hook(root)  # a repair would be a write
    before = _snapshot(root)
    gate = _ScriptedGate(root)
    name = overrides.get("name", _HOOK_NAME)
    event = overrides.get("event", "PreToolUse")

    with pytest.raises(hook_add.ProofFailure) as failed:
        hook_add.prove(name, event, root, ADVISORY_MUTATION, gate=gate)

    assert failed.value.reason == reason
    assert gate.seen == []
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_the_prove_command_refuses_a_name_with_a_path_and_leaves_the_tree_as_it_was(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    argv = _request_argv("prove", root)
    argv[argv.index(_HOOK_NAME)] = "../x"

    done = subprocess.run(
        [sys.executable, str(SCRIPT), *argv],
        capture_output=True,
        text=True,
        check=False,
        env=_child_env(),
        timeout=_CLI_TIMEOUT,
    )

    assert (done.returncode, done.stdout) == (1, "")
    assert done.stderr.startswith("NOT PROVEN: ")
    assert done.stderr.endswith(" [reason=invalid-name]\n")
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_hook_that_resolves_outside_the_hooks_directory_is_not_proven(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    elsewhere = tmp_path / "elsewhere.py"
    elsewhere.write_bytes(_hook_in(root).read_bytes())
    _hook_in(root).unlink()
    _hook_in(root).symlink_to(elsewhere)
    before = _snapshot(root)
    gate = _ScriptedGate(root)

    with pytest.raises(hook_add.ProofFailure) as failed:
        hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate)

    assert failed.value.reason == "hook-outside-hooks-dir"
    assert gate.seen == []
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_hook_that_is_not_utf8_is_not_proven_and_nothing_is_written(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    _hook_in(root).write_bytes(b"\xff\xfe not utf-8")
    before = _snapshot(root)
    gate = _ScriptedGate(root)

    with pytest.raises(hook_add.ProofFailure) as failed:
        hook_add.prove(_HOOK_NAME, "PreToolUse", root, ADVISORY_MUTATION, gate=gate)

    assert failed.value.reason == "hook-not-utf8"
    assert gate.seen == []
    assert _snapshot(root) == before


@pytest.mark.parametrize("scaffolded", _PRE_TOOL_USE_BASH, indirect=True)
def test_a_leftover_backup_that_is_not_utf8_is_removed_and_the_hook_kept(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    _backup_in(root).write_bytes(b"\xff\xfe not utf-8")

    assert hook_add.restore_leftover_backups(root) == []
    assert _snapshot(root) == before


# --- the skill text -------------------------------------------------------------------

SKILL = REPO_ROOT / ".claude" / "skills" / "hook-add" / "SKILL.md"
CONTRACT = REPO_ROOT / "docs" / "python-hook-contract.md"
_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def _linked_files(text: str, base: Path) -> set[Path]:
    """The files `text` links to with a relative path, resolved against `base`."""
    targets = (match.split("#", 1)[0] for match in _LINK.findall(text))
    return {
        (base / target).resolve()
        for target in targets
        if target and "://" not in target
    }


def test_the_skill_is_user_invocable_and_named_for_its_directory() -> None:
    fields = frontmatter_fields(SKILL.read_text(encoding="utf-8"))

    assert fields["name"] == SKILL.parent.name == "hook-add"
    assert fields["user-invocable"] == "true"
    assert fields["description"]


def test_the_skill_links_the_hook_contract_and_the_file_exists() -> None:
    linked = _linked_files(SKILL.read_text(encoding="utf-8"), SKILL.parent)

    assert CONTRACT.resolve() in linked
    assert CONTRACT.is_file()


def test_the_contract_link_check_fails_when_the_link_is_removed() -> None:
    text = SKILL.read_text(encoding="utf-8")
    without = _LINK.sub(lambda match: match.group(0).split("]")[0][1:], text)

    assert CONTRACT.resolve() not in _linked_files(without, SKILL.parent)


def _skill_calls() -> list[str]:
    return [
        line.strip()
        for block in fenced_blocks(SKILL.read_text(encoding="utf-8"), "bash")
        for line in block.splitlines()
        if line.strip()
    ]


_FILLED = {
    "<name>": "fresh_hook",
    "<event>": "PreToolUse",
    "<matcher>": "Edit|Write",
    "<disposition>": "blocking",
    "[--user-remedy]": "--user-remedy",
}


def _filled(call: str, disposition: str = "blocking") -> str:
    values = {**_FILLED, "<disposition>": disposition}
    if disposition != "blocking":
        values["[--user-remedy]"] = ""
    for placeholder, value in values.items():
        call = call.replace(placeholder, value)
    return call


def _shell_words(call: str) -> list[str]:
    """`call` split as a shell would, where an unquoted `|` is a word of its own."""
    lexer = shlex.shlex(call, posix=True, punctuation_chars=True)
    return list(lexer)


def test_the_skill_calls_check_scaffold_and_prove() -> None:
    commands = [shlex.split(call)[2] for call in _skill_calls()]

    assert commands == ["check", "scaffold", "prove"]


@pytest.mark.parametrize("call", _skill_calls())
def test_each_call_in_the_skill_is_covered_by_its_bash_grant(call: str) -> None:
    grant = frontmatter_fields(SKILL.read_text(encoding="utf-8"))["allowed-tools"]
    (pattern,) = re.findall(r"Bash\(([^)]*)\)", grant)

    assert fnmatch.fnmatchcase(call, pattern), call
    assert fnmatch.fnmatchcase(_filled(call), pattern), _filled(call)


@pytest.mark.parametrize("disposition", ["advisory", "blocking"])
@pytest.mark.parametrize("call", _skill_calls())
def test_each_call_in_the_skill_parses_with_the_script_and_names_it(
    call: str, disposition: str
) -> None:
    interpreter, script, *argv = _shell_words(_filled(call, disposition))

    assert interpreter == "python3"
    assert (REPO_ROOT / script).resolve() == SCRIPT.resolve()
    assert hook_add._parser().parse_args(argv).disposition == disposition


@pytest.mark.parametrize("call", [c for c in _skill_calls() if "--matcher" in c])
def test_a_matcher_that_holds_a_pipe_reaches_the_script_as_one_argument(
    call: str,
) -> None:
    argv = _shell_words(_filled(call))

    assert argv[argv.index("--matcher") + 1] == "Edit|Write"
    assert "|" not in argv


def _cause_table_codes(text: str) -> set[str]:
    """The backticked cause codes in the first column of the cause table."""
    rows = text.split("| Cause code | Say |", 1)[1].split("\n\n", 1)[0].splitlines()
    return {
        code for row in rows[2:] for code in re.findall(r"`([^`]+)`", row.split("|")[1])
    }


def test_the_skill_cause_table_lists_exactly_the_scripts_cause_codes() -> None:
    codes = _cause_table_codes(SKILL.read_text(encoding="utf-8"))

    assert codes == set(hook_add.CAUSES)


def test_the_cause_table_check_fails_when_a_code_is_dropped() -> None:
    text = SKILL.read_text(encoding="utf-8").replace("| `unsupported-filter` |", "| |")

    assert _cause_table_codes(text) != set(hook_add.CAUSES)


def test_the_skill_offers_a_new_request_for_each_cause_the_user_can_correct() -> None:
    text = " ".join(SKILL.read_text(encoding="utf-8").split())
    (offered,) = re.findall(r"Offer a new request only for ([^.]*)\.", text)

    assert set(re.findall(r"`([^`]+)`", offered)) == {
        "invalid-name",
        "invalid-matcher",
        "unsupported-event",
        "duplicate-hook",
    }


def test_the_skill_quotes_the_left_changed_message_the_script_prints() -> None:
    text = " ".join(SKILL.read_text(encoding="utf-8").split())
    prove = text.split("## 4. Prove", 1)[1].split("## 5.", 1)[0]
    quoted = re.findall(r"`([^`]*left changed:)`", prove)

    assert quoted
    for message in quoted:
        assert message.split("; ")[-1] in SCRIPT.read_text(encoding="utf-8")


def test_the_skill_states_its_role_right_after_the_heading() -> None:
    body = SKILL.read_text(encoding="utf-8").split("\n---\n", 1)[1].splitlines()
    heading = next(i for i, line in enumerate(body) if line.startswith("# "))
    role = next(line for line in body[heading + 1 :] if line.strip())

    assert role.startswith("Role: worker")


def test_the_skill_description_has_no_colon() -> None:
    description = frontmatter_fields(SKILL.read_text(encoding="utf-8"))["description"]

    assert description
    assert ":" not in description


# --- the blocking scaffold, end to end --------------------------------------------

# The gate tests a blocking scaffold must satisfy. As for an advisory hook, the
# tests that run each hook are selected by the new hook's name.
_BLOCK_GATE_TESTS = {
    BLOCK_CHANNELS: (_REGISTERED_DECLARED, _DECLARED_REGISTERED, _BLOCKING_ALLOW_STATE),
    CHANNELS: (_PRE_CASE, _POST_CASE),
    WIRING: (_SAME_REGISTRATIONS, _CRASH_ROW),
}
_BLOCKS = "test_it_blocks_with_the_reason_on_stderr_only"
_BLOCK_EXPECTED_PASSING = {
    **_BLOCK_GATE_TESTS,
    REGISTRATION_GATE: (_MIRRORS,),
    _UNIT_TEST: (_BLOCKS,),
}
_BLOCK_MUST_PASS = (
    (
        f"{BLOCK_CHANNELS.name}::test_block_case_explains_itself_on_its_channels"
        f"[{_HOOK_NAME}:placeholder]"
    ),
    (
        f"{BLOCK_CHANNELS.name}::test_an_allowed_call_stays_quiet_on_stderr"
        f"[{_HOOK_NAME}.py]"
    ),
    (
        f"{BLOCK_CHANNELS.name}::test_a_blocking_hook_writes_no_bare_blocking_exit_code"
        f"[{_HOOK_NAME}.py]"
    ),
    f"{WIRING.name}::test_a_crash_is_recorded_and_the_run_is_unchanged[{_HOOK_NAME}]",
    (
        f"{WIRING.name}::test_a_healthy_run_is_the_same_with_and_without_the_runner"
        f"[{_HOOK_NAME}]"
    ),
)
# Literal on purpose: the script's own constants are not the oracle.
_PLACEHOLDER_BLOCK = (
    "[BLOCK] fresh_hook: placeholder block. Replace it with the real reason.\n"
)
_USER_REMEDY_LINE = "Ask the user. Do not lift this guard yourself.\n"
_BLOCKING_CALLS = {
    "Bash": {"command": f"{_HOOK_NAME}_placeholder"},
    "Edit": {"file_path": f"src/{_HOOK_NAME}_placeholder.py"},
}


@dataclass(frozen=True)
class BlockScaffolded:
    request: hook_add.Request
    root: Path
    before: dict[str, tuple[bytes, int] | None]
    after: dict[str, tuple[bytes, int] | None]
    gates: Gates


@pytest.fixture(
    scope="module",
    params=[("PreToolUse", "Bash", True), ("PostToolUse", "Edit", False)],
    ids=["pre-tool-use-bash-user-remedy", "post-tool-use-edit-plain"],
)
def block_scaffolded(request, pristine: Path, tmp_path_factory) -> BlockScaffolded:
    """A copy with a blocking hook scaffolded into it and the gates run once."""
    event, matcher, user_remedy = request.param
    root = shutil.copytree(pristine, tmp_path_factory.mktemp("blocking") / "repo")
    before = _snapshot(root)
    asked = hook_add.Request(
        "dev-team", _HOOK_NAME, event, matcher, "blocking", user_remedy=user_remedy
    )
    hook_add.scaffold(asked, root)
    after = _snapshot(root)
    gates = _run_gates(root, _HOOK_NAME, _BLOCK_GATE_TESTS, full=True)
    return BlockScaffolded(asked, root, before, after, gates)


_BLOCK_PRE_BASH = [
    pytest.param(("PreToolUse", "Bash", True), id="pre-tool-use-bash-user-remedy")
]


def test_blocking_scaffold_output_passes_the_hook_registration_and_channel_gates(
    block_scaffolded: BlockScaffolded,
) -> None:
    gates = block_scaffolded.gates

    assert gates.returncode == 0, gates.output
    assert _gates_not_passing(gates.status, _BLOCK_EXPECTED_PASSING) == []
    assert [key for key in _BLOCK_MUST_PASS if gates.status.get(key) != "PASSED"] == []
    assert set(gates.status.values()) == {"PASSED"}, "a gate was skipped"


def test_the_blocking_scaffold_adds_two_files_and_only_lines_to_four_others(
    block_scaffolded: BlockScaffolded,
) -> None:
    before, after = block_scaffolded.before, block_scaffolded.after
    new = {path for path in after if path not in before}
    changed = {path for path in before if after.get(path) != before[path]}

    assert new == {
        str(PLUGIN_REL / "hooks" / f"{_HOOK_NAME}.py"),
        str(UNIT_TESTS_REL / f"test_{_HOOK_NAME}.py"),
    }
    assert changed == {str(rel) for rel in (HOOKS_JSON, SETTINGS_JSON, CASES, WIRING)}
    for path in changed:
        old = before[path][0].decode("utf-8").splitlines()
        added = after[path][0].decode("utf-8").splitlines()
        if path in (str(HOOKS_JSON), str(SETTINGS_JSON)):
            _added_lines_after_one_comma(old, added)
        else:
            _added_lines(old, added)


def test_each_registration_file_of_a_blocking_hook_holds_one_entry_with_the_event_and_matcher(
    block_scaffolded: BlockScaffolded,
) -> None:
    asked = block_scaffolded.request

    for rel, form in _FORMS.items():
        data = json.loads((block_scaffolded.root / rel).read_text(encoding="utf-8"))
        found = [
            (event, group.get("matcher"), hook["command"])
            for event, groups in data["hooks"].items()
            for group in groups
            for hook in group["hooks"]
            if _HOOK_NAME in hook["command"]
        ]
        assert found == [(asked.event, asked.matcher, form.replace('\\"', '"'))], (
            rel.name
        )


def test_the_blocking_hook_enters_through_guarded_and_blocks_through_the_block_helper(
    block_scaffolded: BlockScaffolded,
) -> None:
    source = _hook_in(block_scaffolded.root).read_text(encoding="utf-8")
    tree = ast.parse(source)
    block_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "block"
    ]

    (entry,) = _guarded_calls(tree)
    assert entry.keywords == [], "on_error would swallow a crash"
    assert [ast.unparse(c) for c in block_calls] == [
        "block(REASON, stdout=False, user_remedy=USER_REMEDY)"
    ]
    reads = [
        ast.unparse(n)
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "read_stdin_json"
    ]
    assert reads == ["read_stdin_json(gate=True)"], (
        "a hook that can block must record an unreadable payload as a fail-open"
    )


def _block_case_keywords(source: str) -> dict[str, ast.expr]:
    table = hook_add.find_table(ast.parse(source), "REGISTRY")
    row = table.values[[k.value for k in table.keys].index(f"{_HOOK_NAME}.py")]
    (case,) = [
        n
        for n in ast.walk(row)
        if isinstance(n, ast.Call) and ast.unparse(n.func) == "BlockCase"
    ]
    return {k.arg: k.value for k in case.keywords}


@pytest.mark.parametrize("user_remedy", [True, False])
def test_the_remedy_flag_sets_the_cases_flag_and_the_hooks_constant(
    tree: Path, user_remedy: bool
) -> None:
    asked = hook_add.Request(
        "dev-team",
        _HOOK_NAME,
        "PreToolUse",
        "Bash",
        "blocking",
        user_remedy=user_remedy,
    )

    plan = hook_add.plan_scaffold(asked, tree)

    case = _block_case_keywords(plan[tree / CASES].decode("utf-8"))
    assert ("user_remedy" in case) is user_remedy
    if user_remedy:
        assert ast.literal_eval(case["user_remedy"]) is True
    assert ast.literal_eval(case["message"]) == _PLACEHOLDER_BLOCK
    assert ast.literal_eval(case["on_stdout"]) is False
    hook = plan[tree / PLUGIN_REL / "hooks" / f"{_HOOK_NAME}.py"].decode("utf-8")
    assert f"USER_REMEDY = {user_remedy}\n" in hook


def test_a_blocking_hook_has_no_warning_or_disposition_row(tree: Path) -> None:
    asked = hook_add.Request("dev-team", _HOOK_NAME, "PreToolUse", "Bash", "blocking")

    plan = hook_add.plan_scaffold(asked, tree)

    cases = plan[tree / CASES].decode("utf-8")
    key = f"{_HOOK_NAME}.py"
    assert key in _source_keys(cases, "REGISTRY")
    assert key in _source_keys(cases, "ALLOW_STATES")
    assert key not in _source_keys(cases, "_WARNING_CASES")
    assert key not in _source_keys(cases, "_POST_TOOL_USE_WARNING_CASES")
    assert tree / CHANNELS not in plan


@pytest.mark.parametrize(
    ("matcher", "helper"),
    [("Bash", "_plain_command"), ("Edit|Write", "_source_write")],
)
def test_the_allowed_state_row_uses_the_matchers_arrange_helper(
    tree: Path, matcher: str, helper: str
) -> None:
    asked = hook_add.Request("dev-team", _HOOK_NAME, "PreToolUse", matcher, "blocking")

    plan = hook_add.plan_scaffold(asked, tree)

    table = hook_add.find_table(
        ast.parse(plan[tree / CASES].decode("utf-8")), "ALLOW_STATES"
    )
    row = table.values[[k.value for k in table.keys].index(f"{_HOOK_NAME}.py")]
    assert isinstance(row, ast.Name) and row.id == helper


def _assert_blocking_removal_fails_its_gate(
    block_scaffolded: BlockScaffolded, tmp_path: Path, row: str
) -> None:
    target, gate_test = {
        "block-case": ("REGISTRY", _REGISTERED_DECLARED),
        "allowed-state": ("ALLOW_STATES", _BLOCKING_ALLOW_STATE),
        "crash": ("_CRASH_ROWS", _CRASH_ROW),
    }[row]
    gate_file = WIRING if target == "_CRASH_ROWS" else BLOCK_CHANNELS
    assert gate_test in _BLOCK_GATE_TESTS[gate_file]
    copy = shutil.copytree(block_scaffolded.root, tmp_path / "repo")
    _drop_row(copy, block_scaffolded.request, target)

    _assert_only_gate_fails_naming_hook(copy, gate_file, gate_test)


@pytest.mark.parametrize("row", ["block-case", "allowed-state", "crash"])
@pytest.mark.parametrize("block_scaffolded", _BLOCK_PRE_BASH, indirect=True)
def test_removing_a_blocking_row_fails_the_matching_gate_naming_the_hook(
    block_scaffolded: BlockScaffolded, tmp_path: Path, row: str
) -> None:
    _assert_blocking_removal_fails_its_gate(block_scaffolded, tmp_path, row)


def _run_blocking_hook(
    block_scaffolded: BlockScaffolded, tmp_path: Path, tool_input: dict
) -> subprocess.CompletedProcess[str]:
    copy = shutil.copytree(block_scaffolded.root, tmp_path / "repo")
    payload = {"session_id": "s", "cwd": str(tmp_path), "tool_input": tool_input}
    return subprocess.run(
        [sys.executable, str(_hook_in(copy))],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={**_child_env(), "CLAUDE_PROJECT_DIR": str(tmp_path)},
        check=False,
        timeout=_QUICK_TIMEOUT,
    )


def test_the_blocking_hook_blocks_with_its_reason_on_stderr_and_nothing_on_stdout(
    block_scaffolded: BlockScaffolded, tmp_path: Path
) -> None:
    asked = block_scaffolded.request

    done = _run_blocking_hook(
        block_scaffolded, tmp_path, _BLOCKING_CALLS[asked.matcher]
    )

    remedy = _USER_REMEDY_LINE if asked.user_remedy else ""
    assert (done.returncode, done.stdout) == (2, "")
    assert done.stderr == _PLACEHOLDER_BLOCK + remedy


@pytest.mark.parametrize("tool_input", [{}, {"command": "ls"}, {"file_path": "a.py"}])
def test_the_blocking_hook_allows_a_call_without_the_marker_silently(
    block_scaffolded: BlockScaffolded, tmp_path: Path, tool_input: dict
) -> None:
    done = _run_blocking_hook(block_scaffolded, tmp_path, tool_input)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_the_blocking_templates_leave_no_placeholder_unfilled() -> None:
    values = {
        "name": "x_hook",
        "event": "PreToolUse",
        "reason": '"r\\n"',
        "stderr": '"r\\n"',
        "user_remedy": "False",
        "marker": "x_hook_placeholder",
    }

    for template in ("blocking_hook.py.tmpl", "blocking_hook_test.py.tmpl"):
        text = hook_add.render(template, values)
        assert "{{" not in text
        compile(text, template, "exec")

    with pytest.raises(ValueError, match="placeholder with no value"):
        hook_add.render("blocking_hook.py.tmpl", {"name": "x_hook"})


def test_the_blocking_scaffold_command_prints_the_files_it_wrote(tree: Path) -> None:
    result = _run_cli(
        tree, {"disposition": "blocking", "user_remedy": True}, SCRIPT, "scaffold"
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "OK scaffolded fresh_hook",
        f"  {PLUGIN_REL / 'hooks' / 'fresh_hook.py'}",
        f"  {UNIT_TESTS_REL / 'test_fresh_hook.py'}",
        f"  {HOOKS_JSON}",
        f"  {SETTINGS_JSON}",
        f"  {CASES}",
        f"  {WIRING}",
    ]
    assert result.stderr == ""


BLOCKING_MUTATION = hook_add.MUTATIONS["blocking"]
_BLOCK_CHANNEL_KEY = (
    f"{BLOCK_CHANNELS}::test_block_case_explains_itself_on_its_channels"
    f"[{_HOOK_NAME}:placeholder]"
)


@pytest.mark.parametrize("block_scaffolded", _BLOCK_PRE_BASH, indirect=True)
def test_the_proof_breaks_a_blocking_hooks_channel_sees_the_gate_fail_then_pass(
    block_scaffolded: BlockScaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(block_scaffolded.root, tmp_path / "repo")
    original = _hook_in(root).read_text(encoding="utf-8")
    before = _snapshot(root)
    gate = _RecordingGate(root)

    line = hook_add.prove(
        _HOOK_NAME, block_scaffolded.request.event, root, BLOCKING_MUTATION, gate=gate
    )

    assert line == _PROOF_LINE
    broken, healthy = gate.seen
    assert "return print(REASON) or 0" in broken and "return block(" not in broken
    assert healthy == original
    under_mutation, after_restore = gate.runs
    assert under_mutation.status.get(_BLOCK_CHANNEL_KEY) == "FAILED"
    assert after_restore.status
    assert set(after_restore.status.values()) == {"PASSED"}
    assert _hook_in(root).read_bytes() == original.encode("utf-8")
    assert _snapshot(root) == before


@pytest.mark.parametrize("block_scaffolded", _BLOCK_PRE_BASH, indirect=True)
def test_the_prove_command_proves_a_blocking_hook_and_leaves_the_tree_as_it_was(
    block_scaffolded: BlockScaffolded, tmp_path: Path
) -> None:
    root = shutil.copytree(block_scaffolded.root, tmp_path / "repo")
    before = _snapshot(root)
    argv = [sys.executable, str(SCRIPT), "prove", "--root", str(root)]
    argv += ["--name", _HOOK_NAME, "--event", block_scaffolded.request.event]
    argv += ["--disposition", "blocking"]

    done = subprocess.run(
        argv,
        capture_output=True,
        text=True,
        check=False,
        env=_child_env(),
        timeout=_PYTEST_TIMEOUT,
    )

    assert (done.returncode, done.stdout, done.stderr) == (0, _PROOF_LINE + "\n", "")
    assert _snapshot(root) == before


_BLOCK_CALL = "return block(REASON, stdout=False, user_remedy=USER_REMEDY)"


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(lambda text: text.replace(_BLOCK_CALL, "return 2"), id="absent"),
        pytest.param(
            lambda text: text + f"\n    {_BLOCK_CALL}\n",
            id="duplicated",
        ),
    ],
)
def test_a_blocking_hook_whose_block_call_is_gone_or_doubled_is_not_proven(
    tree: Path, edit
) -> None:
    asked = hook_add.Request("dev-team", _HOOK_NAME, "PreToolUse", "Bash", "blocking")
    hook_add.scaffold(asked, tree)
    hook = tree / PLUGIN_REL / "hooks" / f"{_HOOK_NAME}.py"
    hook.write_text(edit(hook.read_text(encoding="utf-8")), encoding="utf-8")
    before = _snapshot(tree)
    gate = _ScriptedGate(tree)

    with pytest.raises(hook_add.ProofFailure) as failure:
        hook_add.prove(_HOOK_NAME, "PreToolUse", tree, BLOCKING_MUTATION, gate=gate)

    assert failure.value.reason == "mutation-not-once"
    assert gate.seen == [], "the gate ran against a hook that was not broken"
    assert _snapshot(tree) == before


@pytest.mark.parametrize(
    ("scaffolded_as", "proved_as"),
    [("blocking", "advisory"), ("advisory", "blocking")],
)
def test_proving_with_the_other_disposition_is_refused_and_changes_nothing(
    tree: Path, scaffolded_as: str, proved_as: str
) -> None:
    asked = hook_add.Request(
        "dev-team", _HOOK_NAME, "PreToolUse", "Bash", scaffolded_as
    )
    hook_add.scaffold(asked, tree)
    before = _snapshot(tree)
    gate = _ScriptedGate(tree)

    with pytest.raises(hook_add.ProofFailure) as failure:
        hook_add.prove(
            _HOOK_NAME, "PreToolUse", tree, hook_add.MUTATIONS[proved_as], gate=gate
        )

    assert failure.value.reason == "mutation-not-once"
    assert gate.seen == []
    assert _snapshot(tree) == before


def test_the_interview_offers_the_dispositions_and_user_remedy_flag_the_script_accepts() -> (
    None
):
    text = " ".join(SKILL.read_text(encoding="utf-8").split())
    interview = text.split("## 1. Interview", 1)[1].split("## 2.", 1)[0]
    row = re.search(r"\| Disposition \| ([^|]*) \|", interview)

    assert row
    assert set(re.findall(r"`([a-z]+)`", row.group(1))) == {
        hook_add.ADVISORY,
        hook_add.BLOCKING,
    }
    flags = set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", interview))
    assert flags == {"--user-remedy"}
    for verb in ("check", "scaffold"):
        accepted = subprocess.run(
            [sys.executable, str(SCRIPT), verb, "--help"],
            capture_output=True,
            text=True,
            check=False,
            env=_child_env(),
            timeout=_QUICK_TIMEOUT,
        ).stdout
        assert "--user-remedy" in accepted, verb


def test_user_remedy_belongs_to_the_check_and_scaffold_calls_only() -> None:
    for call in _skill_calls():
        # `prove` rejects `--user-remedy`.
        verb = _shell_words(_filled(call))[2]
        assert ("[--user-remedy]" in call) is (verb in ("check", "scaffold")), verb
