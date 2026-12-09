"""`protected_write.ProtectedPath`: the matcher the write guards share."""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_LIB_DIR = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

from protected_write import ProtectedPath  # type: ignore[import-not-found]

_NAME = "guarded.dat"
_REL = ".claude/memory/guarded.dat"
# Keeps `guarded.dat.bak` and `guarded.dat-old` out, as the gate guard does.
_BOUNDED_NAME = re.escape(_NAME) + r"(?![\w.-])"


def _protected(*, allow_delete: bool = False) -> ProtectedPath:
    return ProtectedPath(_BOUNDED_NAME, allow_delete=allow_delete)


# -- bash_writes ------------------------------------------------------------


@pytest.mark.parametrize(
    "command",
    [
        f"echo x > {_REL}",
        f"echo x >> {_REL}",
        f"echo x > $PWD/{_REL}",
        f"echo x > ./{_REL}",
        f'echo x > "$CLAUDE_PROJECT_DIR/{_REL}"',
        f"cd .claude/memory && echo x > {_NAME}",
        f"echo x | tee {_REL}",
        f"tee /tmp/copy {_REL}",
        f"cp x {_REL}",
        f"mv x {_REL}",
        f"dd of={_REL}",
        f"truncate -s 0 {_REL}",
        f"sed -i s/a/b/ {_REL}",
        f"sed --in-place s/a/b/ {_REL}",
        f"python3 -c \"open('{_REL}','w')\"",
        f"python3 -c \"open('{_REL}','a')\"",
        f"python3 -c \"open('{_REL}','wb')\"",
        f"python3 -c \"open('{_REL}','x')\"",
        f"python3 -c \"open('{_REL}', mode='a')\"",
        f"python3 -c \"open('{_REL}','r+')\"",
        f"python3 writer.py --overall pass; cp x {_REL}",
        f"rm {_REL}",
    ],
)
def test_a_write_shaped_command_is_a_write(command: str) -> None:
    assert _protected().bash_writes(command) is True


@pytest.mark.parametrize(
    "command",
    [
        "",
        f"cat {_REL}",
        f"grep x {_REL}",
        f"python3 -c \"print(open('{_REL}').read())\"",
        f"python3 -c \"open('{_REL}','r')\"",
        f"cat {_REL} | tee /tmp/copy",
        "echo x > .claude/memory/other-file",
        f"echo x > {_REL}.bak",
        f"cp x {_REL}-old",
        "python3 plugins/dev-team/skills/code-review/scripts/write_pr_review_gate.py",
        f"python3 writer.py --overall pass && cat {_REL}",
    ],
)
def test_a_read_look_alike_or_unrelated_command_is_not_a_write(command: str) -> None:
    assert _protected().bash_writes(command) is False


def test_allow_delete_lets_rm_through_and_nothing_else() -> None:
    protected = _protected(allow_delete=True)

    assert protected.bash_writes(f"rm -f {_REL}") is False
    assert protected.bash_writes(f"rm {_REL}; echo x > {_REL}") is True
    assert protected.bash_writes(f"cp x {_REL}") is True


def test_rm_is_a_write_when_deletes_are_not_allowed() -> None:
    assert _protected(allow_delete=False).bash_writes(f"rm -f {_REL}") is True


def test_a_long_command_that_never_names_the_file_is_scanned_in_linear_time() -> None:
    long_command = "rm " + "a" * 200_000 + " ; echo done"

    start = time.monotonic()
    result = _protected().bash_writes(long_command)
    elapsed = time.monotonic() - start

    assert result is False
    assert elapsed < 1.0


# -- targets_path -----------------------------------------------------------


def _locations_in(root: Path):
    return lambda cwd: [root / _REL]


def test_a_relative_path_is_joined_to_cwd_and_matched(tmp_path: Path) -> None:
    assert _protected().targets_path(_REL, str(tmp_path), _locations_in(tmp_path))
    assert _protected().targets_path(
        "./" + _REL, str(tmp_path), _locations_in(tmp_path)
    )
    assert _protected().targets_path(
        str(tmp_path / _REL), "/elsewhere", _locations_in(tmp_path)
    )


def test_a_dotdot_path_that_collapses_onto_the_file_is_matched(tmp_path: Path) -> None:
    assert _protected().targets_path(
        ".claude/x/../memory/guarded.dat", str(tmp_path), _locations_in(tmp_path)
    )


@pytest.mark.parametrize(
    "file_path",
    ["", ".claude/memory/other.dat", ".claude/memory/guarded.dat.bak", "guarded.dat"],
    ids=["empty", "other-name", "look-alike", "same-name-elsewhere"],
)
def test_another_path_is_not_the_file(tmp_path: Path, file_path: str) -> None:
    assert not _protected().targets_path(
        file_path, str(tmp_path), _locations_in(tmp_path)
    )


def test_locations_are_not_looked_up_for_a_file_with_another_name(
    tmp_path: Path,
) -> None:
    def locations(cwd: str):
        raise AssertionError("looked up locations for an unrelated file name")

    assert not _protected().targets_path("notes.txt", str(tmp_path), locations)


def test_every_location_is_a_match(tmp_path: Path) -> None:
    legacy = tmp_path / "memory" / _NAME

    assert _protected().targets_path(
        str(legacy), str(tmp_path), lambda cwd: [tmp_path / _REL, legacy]
    )


def test_a_symlinked_cwd_matches_the_resolved_location(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)

    assert _protected().targets_path(_REL, str(link), _locations_in(real.resolve()))
