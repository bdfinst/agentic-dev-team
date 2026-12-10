"""Unit tests for hooks/lib/proto_branch.py."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_LIB = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
sys.path.insert(0, str(_LIB))

import proto_branch as pb


def test_the_prototype_prefix_is_proto_slash():
    # Literal on purpose: the module's own constant is not the oracle.
    assert pb.PROTO_PREFIX == "proto/"


@pytest.mark.parametrize(
    "ref",
    [
        "proto/login",
        "+proto/login",
        "refs/heads/proto/login",
        "+refs/heads/proto/login",
        "heads/proto/login",
        "HEAD:proto/login",
        "feature/x:proto/login",
        "+HEAD:refs/heads/proto/login",
        "proto/login:proto/login",
        ":proto/login",  # deleting the remote ref still names it
    ],
)
def test_proto_destinations_are_proto_destinations(ref):
    assert pb.is_proto_destination(ref)


@pytest.mark.parametrize(
    "ref",
    [
        "protocol-fix",
        "handoff/login",
        "issue-12",
        "refs/heads/protocol/x",
        "refs/tags/proto/v1",
        "proto",
        "",
        "HEAD",
    ],
)
def test_other_refs_are_not_proto_destinations(ref):
    assert not pb.is_proto_destination(ref)


@pytest.mark.parametrize(
    ("ref", "name"),
    [
        ("proto/login", "proto/login"),
        ("+proto/login", "proto/login"),
        ("refs/heads/feature/x", "feature/x"),
        ("+refs/heads/feature/x", "feature/x"),
        ("heads/feature/x", "feature/x"),
        ("refs/tags/v1", "refs/tags/v1"),
        ("", ""),
    ],
)
def test_branch_name_drops_the_force_mark_and_the_heads_prefix(ref, name):
    assert pb.branch_name(ref) == name


def test_proto_source_to_other_destination_is_not_proto():
    assert not pb.is_proto_destination("proto/login:handoff/login")
    assert not pb.is_proto_destination(
        "refs/heads/proto/login:refs/heads/handoff/login"
    )


def _cli(*args):
    return subprocess.run(
        [sys.executable, str(_LIB / "proto_branch.py"), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_exits_zero_for_a_proto_destination_and_one_otherwise():
    assert _cli("is-proto-destination", "refs/heads/proto/login").returncode == 0
    assert _cli("is-proto-destination", "handoff/login").returncode == 1


@pytest.mark.parametrize(
    "args",
    [
        (),
        ("is-proto-destination",),
        ("is-proto-destination", "a", "b"),
        ("other", "proto/login"),
    ],
    ids=["no-args", "no-ref", "extra-ref", "unknown-command"],
)
def test_cli_rejects_a_bad_command_line_with_a_usage_error(args):
    done = _cli(*args)

    assert done.returncode == 2
    assert done.stdout == ""
    assert "usage: proto_branch.py is-proto-destination <ref>" in done.stderr


_PLUGIN = _REPO_ROOT / "plugins" / "dev-team"
# Any `proto/`, wherever it sits: `refs/heads/proto/`, `x-proto/` and `.proto/`
# all spell the prefix. No shipped script has a path-like `proto/` today; a
# future one that does goes in an allow-list here, with the reason.
_PREFIX_LITERAL = re.compile(r"proto/")


def _shipped_python() -> list[Path]:
    """The hooks, scripts, and skill scripts, apart from the module that
    defines the prefix and any `tests` directory below the plugin root."""
    found = [
        path
        for root in ("hooks", "scripts", "skills")
        for path in (_PLUGIN / root).rglob("*.py")
        if "tests" not in path.relative_to(_PLUGIN).parts
        and path.name != "proto_branch.py"
    ]
    return sorted(found)


@pytest.mark.parametrize(
    "relative",
    ["hooks/proto_push_guard.py", "hooks/lib/git_push_args.py"],
)
def test_the_prefix_scan_covers_the_proto_push_modules(relative):
    assert _PLUGIN / relative in _shipped_python()


def test_the_prefix_scan_ignores_a_tests_directory_above_the_plugin_root(
    tmp_path, monkeypatch
):
    plugin = tmp_path / "tests" / "checkout" / "plugins" / "dev-team"
    (plugin / "hooks").mkdir(parents=True)
    (plugin / "hooks" / "guard.py").write_text("X = 1\n", encoding="utf-8")
    (plugin / "hooks" / "proto_branch.py").write_text("X = 1\n", encoding="utf-8")
    (plugin / "scripts" / "tests").mkdir(parents=True)
    (plugin / "scripts" / "tests" / "test_x.py").write_text("X = 1\n", encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "_PLUGIN", plugin)

    assert _shipped_python() == [plugin / "hooks" / "guard.py"]


def _imports_the_prefix(source):
    """True when `source` runs `from proto_branch import ... PROTO_PREFIX`, in
    any layout (parenthesised, multi-line, among other names)."""
    return any(
        isinstance(node, ast.ImportFrom)
        and node.module == "proto_branch"
        and any(alias.name == "PROTO_PREFIX" for alias in node.names)
        for node in ast.walk(ast.parse(source))
    )


def test_the_push_guard_takes_the_prefix_from_the_shared_module():
    source = (_PLUGIN / "hooks" / "proto_push_guard.py").read_text(encoding="utf-8")

    assert _imports_the_prefix(source)


@pytest.mark.parametrize(
    "source",
    [
        "from proto_branch import PROTO_PREFIX\n",
        "from proto_branch import is_proto_destination, PROTO_PREFIX\n",
        "from proto_branch import (\n    is_proto_destination,\n    PROTO_PREFIX,\n)\n",
    ],
)
def test_the_import_check_accepts_every_layout_of_the_import(source):
    assert _imports_the_prefix(source)


@pytest.mark.parametrize(
    "source",
    [
        "",
        "import proto_branch\n",
        "from proto_branch import is_proto_destination\n",
        "# from proto_branch import PROTO_PREFIX\n",
        "from other import PROTO_PREFIX\n",
        "PROTO_PREFIX = 'x'\n",
    ],
)
def test_the_import_check_can_fail(source):
    assert not _imports_the_prefix(source)


def _spelling_the_prefix(paths: list[Path]) -> list[Path]:
    return [
        path
        for path in paths
        if _PREFIX_LITERAL.search(path.read_text(encoding="utf-8"))
    ]


def test_no_shipped_script_spells_the_prototype_prefix():
    assert _spelling_the_prefix(_shipped_python()) == []


@pytest.mark.parametrize(
    "literal",
    [
        "proto/login",
        "refs/heads/proto/",
        "x-proto/y",
        ".proto/y",
        "heads/proto/y",
    ],
)
def test_the_prefix_scan_can_fail(tmp_path, literal):
    script = tmp_path / "script.py"
    script.write_text(f"BRANCH = {literal!r}\n", encoding="utf-8")

    assert _spelling_the_prefix([script]) == [script]


@pytest.mark.parametrize("text", ["protocol-fix", "proto", "proto_branch", "prototype"])
def test_the_prefix_scan_ignores_words_that_only_start_with_proto(tmp_path, text):
    script = tmp_path / "script.py"
    script.write_text(f"NAME = {text!r}\n", encoding="utf-8")

    assert _spelling_the_prefix([script]) == []
