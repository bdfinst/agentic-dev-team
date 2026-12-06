"""Unit tests for hooks/lib/proto_branch.py."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_LIB = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
sys.path.insert(0, str(_LIB))

import proto_branch as pb


def test_prefix_ends_with_a_slash():
    assert pb.PROTO_PREFIX.endswith("/")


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
def test_proto_destinations_are_proto_refs(ref):
    assert pb.is_proto_ref(ref)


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
def test_other_refs_are_not_proto_refs(ref):
    assert not pb.is_proto_ref(ref)


def test_proto_source_to_other_destination_is_not_proto():
    assert not pb.is_proto_ref("proto/login:handoff/login")
    assert not pb.is_proto_ref("refs/heads/proto/login:refs/heads/handoff/login")


def test_cli_exits_zero_for_a_proto_ref_and_one_otherwise():
    def run(ref):
        return subprocess.run(
            [sys.executable, str(_LIB / "proto_branch.py"), "is-proto", ref],
            capture_output=True,
            check=False,
        ).returncode

    assert run("refs/heads/proto/login") == 0
    assert run("handoff/login") == 1


_PLUGIN = _REPO_ROOT / "plugins" / "dev-team"
_PREFIX_LITERAL = re.compile(r"(?<![\w/.-])proto/")


def _shipped_python() -> list[Path]:
    """The hooks, scripts, and skill scripts, apart from the module that
    defines the prefix."""
    found = [
        path
        for root in ("hooks", "scripts", "skills")
        for path in (_PLUGIN / root).rglob("*.py")
        if "tests" not in path.parts and path.name != "proto_branch.py"
    ]
    return sorted(found)


def test_the_push_guard_takes_the_prefix_from_the_shared_module():
    source = (_PLUGIN / "hooks" / "proto_push_guard.py").read_text(encoding="utf-8")

    assert re.search(
        r"^from proto_branch import .*\bPROTO_PREFIX\b", source, re.MULTILINE
    )


def _spelling_the_prefix(paths: list[Path]) -> list[Path]:
    return [
        path
        for path in paths
        if _PREFIX_LITERAL.search(path.read_text(encoding="utf-8"))
    ]


def test_no_shipped_script_spells_the_prototype_prefix():
    assert _spelling_the_prefix(_shipped_python()) == []


def test_the_prefix_scan_can_fail(tmp_path):
    script = tmp_path / "script.py"
    script.write_text('BRANCH = "proto/login"\n', encoding="utf-8")

    assert _spelling_the_prefix([script]) == [script]
