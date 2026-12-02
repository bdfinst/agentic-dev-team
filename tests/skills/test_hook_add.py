"""`/hook-add` scaffold script: request refusals and registry row insertion.

Each test builds a temporary tree from copies of only the files the script
reads and imports, so a run never touches the real registries.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / ".claude" / "skills" / "hook-add" / "scripts" / "hook_add.py"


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
UNSORTED = ("_WARNING_CASES", "_POST_TOOL_USE_WARNING_CASES")
# The neighbors of `mid_hook.py` in the two tables that are not sorted: the row
# goes before the first key that sorts after it.
UNSORTED_NEIGHBORS = {
    "_WARNING_CASES": (None, "pre_tool_guard.py"),
    "_POST_TOOL_USE_WARNING_CASES": ("knowledge_index.py", "skills_index.py"),
}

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


def _snapshot(root: Path) -> dict[str, bytes | None]:
    return {
        str(path.relative_to(root)): path.read_bytes() if path.is_file() else None
        for path in sorted(root.rglob("*"))
    }


def _check(
    root: Path,
    overrides: dict[str, str | None],
    script: Path = SCRIPT,
    command: str = "check",
) -> subprocess.CompletedProcess[str]:
    request = {**VALID, **overrides}
    argv = [sys.executable, str(script), command, "--root", str(root)]
    flags = {"filter": "--if"}
    for key, value in request.items():
        if value is not None:
            argv += [flags.get(key, f"--{key}"), value]
    return subprocess.run(argv, capture_output=True, text=True, check=False)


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


REFUSALS = [
    pytest.param({"name": "../x"}, None, "invalid-name", None, id="name-with-path"),
    pytest.param(
        {"name": "My-Hook"}, None, "invalid-name", None, id="name-not-snake-case"
    ),
    pytest.param({"name": ""}, None, "invalid-name", None, id="name-empty"),
    pytest.param(
        {"name": "9hook"}, None, "invalid-name", None, id="name-leading-digit"
    ),
    pytest.param(
        {"name": "_hook"}, None, "invalid-name", None, id="name-leading-underscore"
    ),
    pytest.param({"name": "HOOK"}, None, "invalid-name", None, id="name-uppercase"),
    pytest.param(
        {"name": "fresh_hook\n"}, None, "invalid-name", None, id="name-trailing-newline"
    ),
    pytest.param({"plugin": "nope"}, None, "unknown-plugin", None, id="unknown-plugin"),
    pytest.param(
        {"plugin": "security-assessment"},
        None,
        "no-shared-hook-library",
        None,
        id="other-plugin",
    ),
    pytest.param({"event": "Stop"}, None, "unsupported-event", None, id="event-stop"),
    pytest.param(
        {"filter": "Bash(git *)"}, None, "unsupported-filter", None, id="if-filter"
    ),
    pytest.param(
        {},
        _hook_file_exists,
        "duplicate-hook",
        "fresh_hook.py exists",
        id="hook-file-exists",
    ),
    pytest.param(
        {},
        _unit_test_file_exists,
        "duplicate-hook",
        "test_fresh_hook.py exists",
        id="unit-test-file-exists",
    ),
    pytest.param(
        {},
        _registered_in_both,
        "duplicate-hook",
        "registered in hooks.json",
        id="registered-without-file",
    ),
    pytest.param(
        {},
        _registered_in(HOOKS_JSON, _HOOKS_JSON_COMMAND),
        "duplicate-hook",
        "registered in hooks.json",
        id="registered-in-hooks-json-only",
    ),
    pytest.param(
        {},
        _registered_in(SETTINGS_JSON, _SETTINGS_COMMAND),
        "duplicate-hook",
        "registered in settings.json",
        id="registered-in-settings-json-only",
    ),
    *[
        pytest.param(
            {},
            _add_row(target),
            "duplicate-hook",
            f"{target} has a row for it",
            id=f"row-only-in-{target}",
        )
        for target in TABLE_FILES
    ],
    *[
        pytest.param(
            {},
            _rename_table(target),
            "registry-unparseable",
            f"{target} is not assigned at module level",
            id=f"table-renamed-{target}",
        )
        for target in TABLE_FILES
    ],
    *[
        pytest.param(
            {},
            _remove(rel),
            "registry-unparseable",
            rel.name,
            id=f"deleted-{rel.name}",
        )
        for rel in (CASES, CHANNELS, WIRING, HOOKS_JSON, SETTINGS_JSON)
    ],
    pytest.param(
        {},
        _truncate(HOOKS_JSON),
        "registry-unparseable",
        "hooks.json",
        id="truncated-hooks-json",
    ),
    pytest.param(
        {},
        _truncate(SETTINGS_JSON),
        "registry-unparseable",
        "settings.json",
        id="truncated-settings-json",
    ),
    pytest.param(
        {},
        lambda root: _rewrite_json(root, SETTINGS_JSON, indent=4),
        "registry-unparseable",
        "settings.json is not formatted as json.dumps(indent=2) writes it",
        id="settings-json-reindented",
    ),
    pytest.param(
        {},
        lambda root: _replace_in(
            root, HOOKS_JSON, '"matcher": "Bash"', '"matcher":"Bash"'
        ),
        "registry-unparseable",
        "hooks.json is not formatted as json.dumps(indent=2) writes it",
        id="hooks-json-compacted-line",
    ),
    pytest.param(
        {},
        lambda root: (root / SETTINGS_JSON).write_bytes(
            (root / SETTINGS_JSON).read_bytes().rstrip(b"\n")
        ),
        "registry-unparseable",
        "settings.json is not formatted as json.dumps(indent=2) writes it",
        id="settings-json-without-final-newline",
    ),
    # Refusals that only a dry run of the row insertion can see.
    *[
        pytest.param(
            {},
            _set_table(target, body),
            "registry-unparseable",
            f"{target} {fragment}",
            id=f"{label}-in-{target}",
        )
        for target in ADVISORY_TARGETS
        for label, body, fragment in (
            ("empty", "", "is empty"),
            ("shared-line", '    "a": 1, "z": 2,\n', "entries share a line"),
            ("no-trailing-comma", '    "a": 1\n', "lacks a trailing comma"),
        )
    ],
    pytest.param(
        {},
        lambda root: _replace_in(
            root,
            CHANNELS,
            "from __future__ import annotations\n",
            "from __future__ import annotations\n\nimport hook_add_missing_module\n",
        ),
        "registry-unparseable",
        "test_hook_warning_channels.py does not import before any change",
        id="unmodified-source-does-not-import",
    ),
]


def _run_refusal(
    script: Path,
    tree: Path,
    overrides: dict,
    arrange,
    code: str,
    fragment: str | None,
    command: str = "check",
) -> None:
    if arrange:
        arrange(tree)
    before = _snapshot(tree)

    result = _check(tree, overrides, script, command)

    assert result.returncode != 0
    assert f"REFUSED {code}:" in result.stderr
    if fragment:
        assert fragment in result.stderr
    assert _snapshot(tree) == before, "tree changed"


@pytest.mark.parametrize("command", ["check", "scaffold"])
@pytest.mark.parametrize(("overrides", "arrange", "code", "fragment"), REFUSALS)
def test_an_invalid_request_is_refused_and_changes_nothing(
    tree: Path, overrides: dict, arrange, code: str, fragment: str | None, command: str
) -> None:
    _run_refusal(SCRIPT, tree, overrides, arrange, code, fragment, command)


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
    anchor = "    if not _NAME.fullmatch(request.name):\n"
    source = SCRIPT.read_text(encoding="utf-8")
    assert source.count(anchor) == 1
    mutated = tmp_path / "mutated_hook_add.py"
    mutated.write_text(source.replace(anchor, stray + anchor), encoding="utf-8")

    with pytest.raises(AssertionError, match="tree changed"):
        _run_refusal(
            mutated, tree, {"name": "../x"}, None, "invalid-name", None, command
        )


def test_a_valid_request_passes_and_changes_nothing(tree: Path) -> None:
    before = _snapshot(tree)

    result = _check(tree, {})

    assert (result.returncode, result.stdout, result.stderr) == (0, "OK\n", "")
    assert _snapshot(tree) == before


def test_a_hook_name_that_ends_like_a_registered_one_is_not_a_duplicate(
    tree: Path,
) -> None:
    # `retry_guard` is a suffix of the registered `bash_retry_guard`.
    for rel in (HOOKS_JSON, SETTINGS_JSON):
        assert "hooks/bash_retry_guard.py" in (tree / rel).read_text(encoding="utf-8")

    assert _check(tree, {"name": "retry_guard"}).returncode == 0


def test_a_candidate_that_stops_importing_is_refused_with_the_bad_name(
    tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hook_add, "_BASH_CALL", "_not_a_helper")
    before = _snapshot(tree)

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.validate(hook_add.Request(**VALID), tree)

    assert refused.value.code == "registry-unparseable"
    assert "hook_cases.py no longer imports" in refused.value.message
    assert "_not_a_helper" in refused.value.message
    assert _snapshot(tree) == before


def test_no_file_is_written_when_a_later_file_refuses(tree: Path) -> None:
    _set_table("_CRASH_ROWS", '    "a": 1, "z": 2,\n')(tree)
    before = _snapshot(tree)
    writes: list[Path] = []

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.apply_rows(
            tree,
            hook_add.advisory_rows(ADVISORY_BASH),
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
        hook_add.apply_rows(
            tree,
            hook_add.advisory_rows(ADVISORY_BASH),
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


def _keys(root: Path, target: str) -> list[str]:
    source = (root / TABLE_FILES[target]).read_text(encoding="utf-8")
    return [
        k.value for k in hook_add.find_table(hook_add.ast.parse(source), target).keys
    ]


def _lines_other_than(new: str, old: str, added: int) -> list[str]:
    """The lines of `new` once the `added` consecutive lines that differ from
    `old` are removed."""
    new_lines, old_lines = new.splitlines(True), old.splitlines(True)
    first = next(
        (i for i, (a, b) in enumerate(zip(new_lines, old_lines)) if a != b),
        len(old_lines),
    )
    return new_lines[:first] + new_lines[first + added :]


@pytest.mark.parametrize("target", sorted(TABLE_FILES))
def test_a_row_lands_at_its_sorted_position_and_no_other_line_changes(
    tree: Path, target: str
) -> None:
    path = tree / TABLE_FILES[target]
    old_source = path.read_text(encoding="utf-8")
    old_keys = _keys(tree, target)
    key = f"mid_hook{KEY_SUFFIX[target]}"
    row = hook_add.row_text(target, ADVISORY_BASH)

    hook_add.insert_row(tree, target, key, row)

    new_source = path.read_text(encoding="utf-8")
    after = next((i for i, k in enumerate(old_keys) if k > key), len(old_keys))
    new_keys = _keys(tree, target)
    assert new_keys == [*old_keys[:after], key, *old_keys[after:]]
    assert _lines_other_than(new_source, old_source, len(row.splitlines())) == (
        old_source.splitlines(True)
    )
    if target in UNSORTED:
        before_key = new_keys[new_keys.index(key) - 1] if after else None
        assert (before_key, new_keys[new_keys.index(key) + 1]) == (
            UNSORTED_NEIGHBORS[target]
        )
    else:
        assert 0 < after < len(old_keys), "the key sorts into the middle"
        assert new_keys == sorted(new_keys)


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
    hook_add.apply_rows(tree, hook_add.advisory_rows(request_))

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
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(tests_dir), str(tree)]),
            "PYTHONDONTWRITEBYTECODE": "1",
        },
        capture_output=True,
        text=True,
        check=False,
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

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.insert_row(
            tree, "_DISPOSITION_ROWS", "mid_hook.py", '"mid_hook.py": not_defined,'
        )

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


def _request(event: str, matcher: str) -> hook_add.Request:
    return hook_add.Request("dev-team", "fresh_hook", event, matcher, "advisory")


def _matchers(path: Path, event: str) -> list[str | None]:
    groups = json.loads(path.read_text(encoding="utf-8"))["hooks"][event]
    return [group.get("matcher") for group in groups]


def _added_lines(old: list[str], new: list[str]) -> list[str]:
    """The lines of `new` that are not part of `old`, which must survive whole
    and in order; fails when a line of `old` was changed or removed."""
    kept, added = 0, []
    for line in new:
        if kept < len(old) and line == old[kept]:
            kept += 1
        else:
            added.append(line)
    assert kept == len(old), f"line changed or removed: {old[kept]!r}"
    return added


@pytest.mark.parametrize(("event", "matcher", "state"), GROUP_STATES)
def test_a_hook_is_registered_in_both_files_and_only_lines_are_added(
    tree: Path, event: str, matcher: str, state: str
) -> None:
    before = {rel: (tree / rel).read_text(encoding="utf-8") for rel in _FORMS}
    before_matchers = {rel: _matchers(tree / rel, event) for rel in _FORMS}

    hook_add.register_hook(_request(event, matcher), tree)

    for rel in _FORMS:
        after = (tree / rel).read_text(encoding="utf-8")
        expected = (
            _entry_lines(rel)
            if state == "existing-group"
            else _group_lines(rel, matcher)
        )
        expected[-1] += ","
        added = _added_lines(before[rel].splitlines(), after.splitlines())
        assert sorted(added) == sorted(expected), rel.name
        assert after.endswith("\n")
        after_matchers = _matchers(tree / rel, event)
        if state == "existing-group":
            assert after_matchers == before_matchers[rel]
        else:
            assert sorted(after_matchers, key=str) == sorted(
                [*before_matchers[rel], matcher], key=str
            )
    assert _matchers(tree / HOOKS_JSON, event) == _matchers(tree / SETTINGS_JSON, event)


def test_the_added_lines_check_fails_when_a_line_is_changed() -> None:
    with pytest.raises(AssertionError, match="line changed or removed"):
        _added_lines(["a", "b }", "c"], ["a", "b },", "x", "c"])


@pytest.mark.parametrize(("event", "matcher", "state"), GROUP_STATES)
def test_each_file_holds_one_entry_in_its_own_command_form(
    tree: Path, event: str, matcher: str, state: str
) -> None:
    hook_add.register_hook(_request(event, matcher), tree)

    for rel, form in _FORMS.items():
        data = json.loads((tree / rel).read_text(encoding="utf-8"))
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


def test_a_group_with_a_different_matcher_is_left_as_it_was(tree: Path) -> None:
    def group(root: Path) -> dict:
        groups = json.loads((root / HOOKS_JSON).read_text(encoding="utf-8"))["hooks"]
        return next(g for g in groups["PostToolUse"] if g["matcher"] == "Edit|Write")

    before = group(tree)

    hook_add.register_hook(_request("PostToolUse", "Edit"), tree)

    assert group(tree) == before


def test_nothing_is_written_when_the_second_file_cannot_be_edited_safely(
    tree: Path,
) -> None:
    _rewrite_json(tree, SETTINGS_JSON, indent=4)
    before = _snapshot(tree)
    writes: list[Path] = []

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.register_hook(
            _request("PreToolUse", "Bash"),
            tree,
            write=lambda path, data: writes.append(path),
        )

    assert refused.value.code == "registry-unparseable"
    assert writes == []
    assert _snapshot(tree) == before


def test_files_that_disagree_on_the_groups_are_refused(tree: Path) -> None:
    _rewrite_json(
        tree, SETTINGS_JSON, indent=2, edit=lambda d: d["hooks"]["PostToolUse"].pop()
    )

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.registration_edits(_request("PostToolUse", "Edit"), tree)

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
def test_an_event_list_that_cannot_be_edited_is_refused(tree: Path, edit) -> None:
    for rel in (HOOKS_JSON, SETTINGS_JSON):
        _rewrite_json(tree, rel, indent=2, edit=edit)

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.registration_edits(_request("PreToolUse", "Bash"), tree)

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
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(("event", "matcher", "state"), GROUP_STATES)
def test_the_registration_gate_passes_on_a_copy_with_the_hook_registered(
    tree: Path, event: str, matcher: str, state: str
) -> None:
    hook_add.register_hook(_request(event, matcher), tree)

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

import ast
import time
from dataclasses import dataclass

# The gate tests the scaffold must satisfy, by file. A test named here without a
# parameter runs for every hook and is cheap. The tests that run each hook are
# selected by the new hook's name, so the copy does not run the other 50 hooks.
_NAME = VALID["name"]
_GATE_TESTS = {
    BLOCK_CHANNELS: (
        "test_every_registered_hook_is_declared",
        "test_every_declared_hook_is_registered",
        "test_every_blocking_hook_has_an_allow_state",
    ),
    CHANNELS: (
        "test_every_pre_tool_use_hook_declares_a_non_block_case",
        "test_every_post_tool_use_hook_declares_a_non_block_case",
        "test_a_hook_that_advises_has_a_warning_case_and_the_reverse",
        "test_a_hook_advises_exactly_when_the_disposition_table_says_deliver",
    ),
    WIRING: (
        "test_registration_files_list_the_same_hooks",
        "test_every_registered_hook_has_a_crash_row",
    ),
}
_UNIT_TEST = UNIT_TESTS_REL / f"test_{_NAME}.py"
# What a passing run must show, so that a selection that matched nothing fails.
_MUST_PASS = (
    f"{_UNIT_TEST.name}::test_it_warns_through_one_json_object_naming_the_event",
    f"{REGISTRATION_GATE.name}::test_hooks_json_mirrors_settings_json_registrations",
    (
        f"{CHANNELS.name}::test_a_non_block_run_writes_its_declared_warning_or_nothing"
        f"[{_NAME}:placeholder]"
    ),
    f"{CHANNELS.name}::test_a_hook_advises_exactly_when_the_disposition_table_says_deliver",
    (
        f"{BLOCK_CHANNELS.name}::test_a_never_blocking_hook_writes_no_literal_blocking_exit_code"
        f"[{_NAME}.py]"
    ),
    f"{WIRING.name}::test_a_crash_is_recorded_and_the_run_is_unchanged[{_NAME}]",
    f"{WIRING.name}::test_a_healthy_run_is_the_same_with_and_without_the_runner[{_NAME}]",
)
_RESULT = re.compile(
    r"^(\S+?)::(\S+) (PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)", re.MULTILINE
)


@dataclass(frozen=True)
class Gates:
    returncode: int
    status: dict[str, str]  # "file::test[param]" -> PASSED, FAILED, ...
    output: str


def _pytest(root: Path, args: list[str]) -> Gates:
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "-p", "no:cacheprovider", *args],
        cwd=root,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    status = {
        f"{Path(path).name}::{test}": result
        for path, test, result in _RESULT.findall(done.stdout)
    }
    return Gates(done.returncode, status, done.stdout + done.stderr)


def _run_gates(root: Path, name: str, tests: dict[Path, tuple[str, ...]]) -> Gates:
    """The tests of `tests`, plus every test of those files that names `name`."""
    selection = " or ".join([name, *(t for names in tests.values() for t in names)])
    runs = [_pytest(root, [str(rel) for rel in tests] + ["-k", selection])]
    if tests is _GATE_TESTS:
        runs.append(_pytest(root, [str(UNIT_TESTS_REL / f"test_{name}.py")]))
        runs.append(_pytest(root, [str(REGISTRATION_GATE)]))
    return Gates(
        max(run.returncode for run in runs),
        {key: value for run in runs for key, value in run.status.items()},
        "\n".join(run.output for run in runs),
    )


@dataclass(frozen=True)
class Scaffolded:
    request: hook_add.Request
    root: Path
    before: dict[str, bytes | None]
    after: dict[str, bytes | None]
    gates: Gates
    seconds: float


@pytest.fixture(
    scope="module",
    params=[("PreToolUse", "Bash"), ("PostToolUse", "Edit")],
    ids=["pre-tool-use-bash", "post-tool-use-edit"],
)
def scaffolded(request, pristine: Path, tmp_path_factory) -> Scaffolded:
    """A copy with a hook scaffolded into it and the gates run once."""
    event, matcher = request.param
    started = time.perf_counter()
    root = shutil.copytree(pristine, tmp_path_factory.mktemp("scaffolded") / "repo")
    before = _snapshot(root)
    asked = hook_add.Request("dev-team", _NAME, event, matcher, "advisory")
    hook_add.scaffold(asked, root)
    after = _snapshot(root)
    gates = _run_gates(root, _NAME, _GATE_TESTS)
    return Scaffolded(asked, root, before, after, gates, time.perf_counter() - started)


def test_scaffold_output_passes_the_hook_registration_and_channel_gates(
    scaffolded: Scaffolded,
) -> None:
    gates = scaffolded.gates

    assert gates.returncode == 0, gates.output
    assert [key for key in _MUST_PASS if gates.status.get(key) != "PASSED"] == []
    assert {v for v in gates.status.values()} == {"PASSED"}, "a gate was skipped"


def test_running_the_gates_leaves_the_copy_as_the_scaffold_wrote_it(
    scaffolded: Scaffolded,
) -> None:
    assert _snapshot(scaffolded.root) == scaffolded.after


def test_the_scaffold_adds_two_files_and_only_lines_to_five_others(
    scaffolded: Scaffolded,
) -> None:
    before, after = scaffolded.before, scaffolded.after
    new = {path for path in after if path not in before}
    changed = {path for path in before if after.get(path) != before[path]}

    assert new == {
        str(PLUGIN_REL / "hooks" / f"{_NAME}.py"),
        str(UNIT_TESTS_REL / f"test_{_NAME}.py"),
    }
    assert changed == {
        str(rel) for rel in (HOOKS_JSON, SETTINGS_JSON, CASES, CHANNELS, WIRING)
    }
    for path in changed:
        _added_lines(
            before[path].decode("utf-8").splitlines(),
            after[path].decode("utf-8").splitlines(),
        )


def test_the_new_hook_file_is_executable_like_the_others(
    scaffolded: Scaffolded,
) -> None:
    hook = scaffolded.root / PLUGIN_REL / "hooks" / f"{_NAME}.py"
    other = scaffolded.root / PLUGIN_REL / "hooks" / "bash_retry_guard.py"

    assert hook.stat().st_mode & 0o777 == other.stat().st_mode & 0o777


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


@pytest.mark.parametrize("row", ["registry", "warning-case", "disposition", "crash"])
def test_removing_a_declared_row_fails_the_matching_gate_naming_the_hook(
    scaffolded: Scaffolded, tmp_path: Path, row: str
) -> None:
    asked = scaffolded.request
    event_gate = (
        "test_every_pre_tool_use_hook_declares_a_non_block_case"
        if asked.event == "PreToolUse"
        else "test_every_post_tool_use_hook_declares_a_non_block_case"
    )
    target, gate_file, gate_test = {
        "registry": (
            "REGISTRY",
            BLOCK_CHANNELS,
            "test_every_registered_hook_is_declared",
        ),
        "warning-case": (_warning_target(asked), CHANNELS, event_gate),
        "disposition": (
            "_DISPOSITION_ROWS",
            CHANNELS,
            "test_a_hook_advises_exactly_when_the_disposition_table_says_deliver",
        ),
        "crash": ("_CRASH_ROWS", WIRING, "test_every_registered_hook_has_a_crash_row"),
    }[row]
    copy = shutil.copytree(scaffolded.root, tmp_path / "repo")
    _drop_row(copy, asked, target)

    gates = _run_gates(copy, _NAME, {gate_file: (gate_test,)})

    assert gates.returncode != 0
    failed = [key for key, value in gates.status.items() if value == "FAILED"]
    assert failed, gates.output
    assert all(key.startswith(f"{gate_file.name}::{gate_test}") for key in failed)
    assert f"{_NAME}.py" in gates.output or f"'{_NAME}'" in gates.output


def test_the_generated_hook_reaches_the_model_only_through_helpers(
    scaffolded: Scaffolded, tmp_path: Path
) -> None:
    hook = scaffolded.root / PLUGIN_REL / "hooks" / f"{_NAME}.py"
    payloads = ["", "   ", "{not json", "[]", '{"cwd": "x"}', '{"tool_name": "Bash"}']

    for stdin in payloads:
        done = subprocess.run(
            [sys.executable, str(hook)],
            input=stdin,
            capture_output=True,
            text=True,
            cwd=tmp_path,
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)},
            check=False,
        )
        assert done.returncode == 0, stdin
        assert done.stderr == "", stdin
        if done.stdout:
            assert done.stdout.count("\n") == 1 and done.stdout.endswith("\n")
            assert set(json.loads(done.stdout)) == {"hookSpecificOutput"}

    source = hook.read_text(encoding="utf-8")
    direct_writes = [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Name) and node.func.id == "print")
            or (isinstance(node.func, ast.Attribute) and node.func.attr == "write")
        )
    ]
    assert direct_writes == []
    assert "guarded(main," in source and "on_error" not in source.split("def main")[1]
    crash = f"{WIRING.name}::test_a_crash_is_recorded_and_the_run_is_unchanged[{_NAME}]"
    assert scaffolded.gates.status[crash] == "PASSED"


def test_the_scaffold_command_prints_the_files_it_wrote(
    pristine: Path, tmp_path: Path
) -> None:
    root = shutil.copytree(pristine, tmp_path / "repo")

    result = _check(root, {}, SCRIPT, "scaffold")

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


# --- a failed write restores every file ---------------------------------------------


class _FailOnLast:
    """A `write` that fails on the last file of the plan, before or after it
    has written that file."""

    def __init__(self, files: int, after_writing: bool) -> None:
        self.files, self.after_writing, self.calls = files, after_writing, 0
        self.writer = hook_add.write_atomic

    def __call__(self, path: Path, data: bytes) -> None:
        self.calls += 1
        if self.calls < self.files or self.after_writing:
            self.writer(path, data)
        if self.calls >= self.files:
            raise OSError("disk full")


@pytest.mark.parametrize("after_writing", [False, True], ids=["before", "after"])
def test_a_forced_last_write_failure_leaves_the_copy_byte_identical(
    pristine: Path, tmp_path: Path, after_writing: bool
) -> None:
    root = shutil.copytree(pristine, tmp_path / "repo")
    before = _snapshot(root)
    asked = hook_add.Request(**{**VALID, "plugin": "dev-team"})
    write = _FailOnLast(files=7, after_writing=after_writing)

    with pytest.raises(OSError, match="disk full"):
        hook_add.scaffold(asked, root, write=write)

    assert write.calls == 7
    assert _snapshot(root) == before


def test_a_failure_to_restore_is_reported_with_the_files_left_behind(
    pristine: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = shutil.copytree(pristine, tmp_path / "repo")
    asked = hook_add.Request(**{**VALID, "plugin": "dev-team"})
    forward = _FailOnLast(files=7, after_writing=False)

    def cannot_restore(path: Path, data: bytes) -> None:
        raise OSError("read-only")

    monkeypatch.setattr(hook_add, "write_atomic", cannot_restore)

    with pytest.raises(RuntimeError, match="could not restore") as failed:
        hook_add.scaffold(asked, root, write=forward)

    for rel in (HOOKS_JSON, SETTINGS_JSON, CASES, CHANNELS):
        assert str(root / rel) in str(failed.value)
    assert not (root / PLUGIN_REL / "hooks" / f"{_NAME}.py").exists()
    assert not (root / UNIT_TESTS_REL / f"test_{_NAME}.py").exists()


def test_a_failed_write_exits_non_zero_through_the_command(
    pristine: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(hook_add, "scaffold", fail)

    code = hook_add.main(
        ["scaffold", "--root", str(pristine), "--name", _NAME]
        + ["--event", "PreToolUse", "--matcher", "Bash", "--disposition", "advisory"]
    )

    assert code == 1
    assert capsys.readouterr().err == "FAILED disk full; every file is as it was\n"
