"""`/hook-add` scaffold script: request refusals.

Each test builds a temporary tree from copies of only the files the script
reads, so a run never touches the real registries.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / ".claude" / "skills" / "hook-add" / "scripts" / "hook_add.py"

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
