"""`/hook-add` scaffold script: request refusals and registry row insertion.

Each test builds a temporary tree from copies of only the files the script
reads, so a run never touches the real registries.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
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
COPIED = (HOOKS_JSON, SETTINGS_JSON, CASES, CHANNELS, WIRING)

VALID = {
    "plugin": "dev-team",
    "name": "fresh_hook",
    "event": "PreToolUse",
    "matcher": "Bash",
    "disposition": "advisory",
}


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    for rel in COPIED:
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / rel, target)
    (tmp_path / "plugins" / "security-assessment").mkdir()
    return tmp_path


def _snapshot(root: Path) -> dict[str, bytes | None]:
    return {
        str(path.relative_to(root)): path.read_bytes() if path.is_file() else None
        for path in sorted(root.rglob("*"))
    }


def _check(root: Path, **overrides: str | None) -> subprocess.CompletedProcess[str]:
    request = {**VALID, **overrides}
    argv = [sys.executable, str(SCRIPT), "check", "--root", str(root)]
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


def _hook_file_exists(root: Path) -> None:
    (root / PLUGIN_REL / "hooks" / "fresh_hook.py").write_text("", encoding="utf-8")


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


def _registered_in_both(root: Path) -> None:
    _registered_in(
        HOOKS_JSON,
        'sh \\"${CLAUDE_PLUGIN_ROOT}/hooks/py.sh\\" \\"${CLAUDE_PLUGIN_ROOT}/hooks/fresh_hook.py\\"',
    )(root)
    _registered_in(SETTINGS_JSON, "sh hooks/py.sh hooks/fresh_hook.py")(root)


def _registry_row_only(root: Path) -> None:
    _replace_in(
        root,
        WIRING,
        "_CRASH_ROWS: dict[str, CrashRow] = {",
        '_CRASH_ROWS: dict[str, CrashRow] = {\n    "fresh_hook": CrashRow(),',
    )


def _crash_registry_missing(root: Path) -> None:
    _replace_in(root, WIRING, "_CRASH_ROWS: dict", "_CRASH_ROWS_GONE: dict")


REFUSALS = [
    pytest.param({"name": "../x"}, None, "invalid-name", id="name-with-path"),
    pytest.param({"name": "My-Hook"}, None, "invalid-name", id="name-not-snake-case"),
    pytest.param({"plugin": "nope"}, None, "unknown-plugin", id="unknown-plugin"),
    pytest.param(
        {"plugin": "security-assessment"},
        None,
        "no-shared-hook-library",
        id="other-plugin",
    ),
    pytest.param({"event": "Stop"}, None, "unsupported-event", id="event-stop"),
    pytest.param({"filter": "Bash(git *)"}, None, "unsupported-filter", id="if-filter"),
    pytest.param({}, _hook_file_exists, "duplicate-hook", id="hook-file-exists"),
    pytest.param(
        {}, _registered_in_both, "duplicate-hook", id="registered-without-file"
    ),
    pytest.param(
        {},
        _registered_in(
            HOOKS_JSON,
            'sh \\"${CLAUDE_PLUGIN_ROOT}/hooks/py.sh\\" \\"${CLAUDE_PLUGIN_ROOT}/hooks/fresh_hook.py\\"',
        ),
        "duplicate-hook",
        id="registered-in-hooks-json-only",
    ),
    pytest.param(
        {},
        _registered_in(SETTINGS_JSON, "sh hooks/py.sh hooks/fresh_hook.py"),
        "duplicate-hook",
        id="registered-in-settings-json-only",
    ),
    pytest.param({}, _registry_row_only, "duplicate-hook", id="registry-row-only"),
    pytest.param(
        {},
        _crash_registry_missing,
        "registry-unparseable",
        id="registry-target-missing",
    ),
]


@pytest.mark.parametrize(("overrides", "arrange", "code"), REFUSALS)
def test_an_invalid_request_is_refused_and_changes_nothing(
    tree: Path, overrides: dict, arrange, code: str
) -> None:
    if arrange:
        arrange(tree)
    before = _snapshot(tree)

    result = _check(tree, **overrides)

    assert result.returncode != 0
    assert f"REFUSED {code}:" in result.stderr
    assert _snapshot(tree) == before


def test_a_valid_request_passes_and_changes_nothing(tree: Path) -> None:
    before = _snapshot(tree)

    result = _check(tree)

    assert (result.returncode, result.stdout, result.stderr) == (0, "OK\n", "")
    assert _snapshot(tree) == before


def test_a_hook_name_that_ends_like_a_registered_one_is_not_a_duplicate(
    tree: Path,
) -> None:
    # `retry_guard` is a suffix of the registered `bash_retry_guard`.
    assert _check(tree, name="retry_guard").returncode == 0


# --- registry row insertion ---------------------------------------------------

# What the copied test files import when they run as modules.
IMPORT_DEPS = (
    Path("_repo_root.py"),
    PLUGIN_REL / "hooks" / "lib",
    PLUGIN_REL / "tests" / "lib",
)
ADVISORY_BASH = hook_add.Request(
    "dev-team", "mid_hook", "PreToolUse", "Bash", "advisory"
)
ADVISORY_EDIT = hook_add.Request(
    "dev-team", "mid_hook", "PostToolUse", "Edit", "advisory"
)
UNSORTED = ("_WARNING_CASES", "_POST_TOOL_USE_WARNING_CASES")


@pytest.fixture
def importable_tree(tree: Path) -> Path:
    for rel in IMPORT_DEPS:
        source = REPO_ROOT / rel
        if source.is_dir():
            shutil.copytree(
                source, tree / rel, ignore=shutil.ignore_patterns("__pycache__")
            )
        else:
            shutil.copyfile(source, tree / rel)
    return tree


def _keys(root: Path, target: str) -> list[str]:
    source = hook_add.table_file(root, target).read_text(encoding="utf-8")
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


@pytest.mark.parametrize("target", sorted(hook_add.TABLES))
def test_a_row_lands_at_its_sorted_position_and_no_other_line_changes(
    importable_tree: Path, target: str
) -> None:
    path = hook_add.table_file(importable_tree, target)
    old_source = path.read_text(encoding="utf-8")
    old_keys = _keys(importable_tree, target)
    key = hook_add.table_key(target, "mid_hook")
    row = hook_add.row_text(target, ADVISORY_BASH)

    hook_add.insert_row(importable_tree, target, key, row)

    new_source = path.read_text(encoding="utf-8")
    after = next((i for i, k in enumerate(old_keys) if k > key), len(old_keys))
    assert _keys(importable_tree, target) == [*old_keys[:after], key, *old_keys[after:]]
    assert _lines_other_than(new_source, old_source, len(row.splitlines())) == (
        old_source.splitlines(True)
    )
    if target not in UNSORTED:
        assert 0 < after < len(old_keys), "the key sorts into the middle"
        assert _keys(importable_tree, target) == sorted(_keys(importable_tree, target))


@pytest.mark.parametrize("target", sorted(hook_add.TABLES))
def test_a_row_that_sorts_last_is_added_after_the_last_row(target: str) -> None:
    source = hook_add.table_file(REPO_ROOT, target).read_text(encoding="utf-8")
    old_keys = [
        k.value for k in hook_add.find_table(hook_add.ast.parse(source), target).keys
    ]
    key = hook_add.table_key(target, "zz_last")

    result = hook_add.with_row(source, target, key, f'"{key}": None,')

    new_tree = hook_add.ast.parse(result)
    assert [k.value for k in hook_add.find_table(new_tree, target).keys] == [
        *old_keys,
        key,
    ]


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
def test_the_inserted_rows_become_the_hooks_non_block_case(
    importable_tree: Path, request_, event: str, arrange: str
) -> None:
    for target, key, row in hook_add.advisory_rows(request_):
        hook_add.insert_row(importable_tree, target, key, row)

    tests_dir = hook_add.table_file(importable_tree, "REGISTRY").parent
    probe = (
        "import hook_cases as h; case, = h.NON_BLOCK_CASES['mid_hook.py']; "
        "print(case.event, case.arrange.__name__, case.warning, "
        "h.REGISTRY['mid_hook.py'] is h.NEVER_BLOCKS)"
    )
    done = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=tests_dir,
        env={"PYTHONPATH": str(tests_dir), "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.stdout.strip() == (
        f"{event} {arrange} mid_hook: placeholder warning. Replace it with the real finding. True"
    ), done.stderr


def test_a_computed_target_is_refused() -> None:
    source = hook_add.table_file(REPO_ROOT, "REGISTRY").read_text(encoding="utf-8")

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.with_row(source, "NON_BLOCK_CASES", '"x.py": (),', '"x.py": (),')

    assert refused.value.code == "registry-unparseable"


def test_a_dict_with_a_spread_entry_is_refused() -> None:
    source = hook_add.table_file(REPO_ROOT, "REGISTRY").read_text(encoding="utf-8")

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.with_row(source, "_QUIET_RUNS", "x.py", '"x.py": None,')

    assert refused.value.code == "registry-unparseable"


def test_a_row_that_does_not_import_is_refused_and_the_file_is_unchanged(
    importable_tree: Path,
) -> None:
    path = hook_add.table_file(importable_tree, "_DISPOSITION_ROWS")
    before = path.read_bytes()

    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.insert_row(
            importable_tree,
            "_DISPOSITION_ROWS",
            "mid_hook.py",
            '"mid_hook.py": not_defined,',
        )

    assert refused.value.code == "registry-unparseable"
    assert path.read_bytes() == before


def _table(body: str) -> str:
    return (
        "ROWS: dict[str, int] = {\n"
        + textwrap.indent(textwrap.dedent(body), "    ")
        + "}\n"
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
    "source",
    [
        pytest.param('ROWS = {"a.py": 1}\n', id="single-line"),
        pytest.param('ROWS = {\n    "a.py": 1\n}\n', id="no-trailing-comma"),
        pytest.param("ROWS = {}\n", id="empty"),
        pytest.param("ROWS = dict(a=1)\n", id="call"),
        pytest.param('OTHER = {"a.py": 1,}\n', id="no-such-assignment"),
        pytest.param('ROWS = {\n    "a.py": 1,\n', id="syntax-error"),
        pytest.param('KEY = "a.py"\nROWS = {\n    KEY: 1,\n}\n', id="name-key"),
    ],
)
def test_a_table_that_cannot_be_edited_safely_is_refused(source: str) -> None:
    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.with_row(source, "ROWS", "b.py", '"b.py": 2,')

    assert refused.value.code == "registry-unparseable"


def test_a_key_that_is_already_a_row_is_refused() -> None:
    with pytest.raises(hook_add.Refusal) as refused:
        hook_add.with_row(_table('"a.py": 1,\n'), "ROWS", "a.py", '"a.py": 2,')

    assert refused.value.code == "duplicate-hook"
