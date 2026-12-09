"""`protected_write.ProtectedPath`: the matcher the write guards share."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_LIB_DIR = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
_TESTS_LIB = _REPO_ROOT / "plugins" / "dev-team" / "tests" / "lib"
for _path in (_LIB_DIR, _TESTS_LIB):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from hermetic import hermetic_git_env  # type: ignore[import-not-found]
from protected_write import (  # type: ignore[import-not-found]
    ProtectedPath,
    artifact_locations,
    write_target_path,
)

_NAME = "guarded.dat"
_REL = ".claude/memory/guarded.dat"
# Keeps `guarded.dat.bak` and `guarded.dat-old` out, as the gate guard does.
_BOUNDED_NAME = re.escape(_NAME) + r"(?![\w.-])"


def _protected(*, allow_delete: bool = False) -> ProtectedPath:
    return ProtectedPath(_BOUNDED_NAME, allow_delete=allow_delete)


# -- bash_writes ------------------------------------------------------------

_WRITER = "plugins/dev-team/skills/code-review/scripts/guarded_writer.py"


def _protected_with_writer(*, allow_delete: bool = False) -> ProtectedPath:
    return ProtectedPath(
        _BOUNDED_NAME,
        allow_delete=allow_delete,
        sanctioned_scripts=("guarded_writer.py",),
    )


@pytest.mark.parametrize(
    "command",
    [
        f"echo x > {_REL}",
        f"echo x >> {_REL}",
        f"echo x >| {_REL}",
        f"echo x &> {_REL}",
        f"echo x > $PWD/{_REL}",
        f"echo x > ./{_REL}",
        f"echo x > ~/{_REL}",
        f'echo x > "$CLAUDE_PROJECT_DIR"/{_REL}',
        f'echo x > "$CLAUDE_PROJECT_DIR/{_REL}"',
        f'echo x > "$(git rev-parse --show-toplevel)/{_REL}"',
        f"echo x > $(git rev-parse --show-toplevel)/{_REL}",
        f"echo x > `git rev-parse --show-toplevel`/{_REL}",
        f"cd .claude/memory && echo x > {_NAME}",
        f"F={_REL}; echo x > $F",
        f"F={_REL} sh -c 'echo x > $F'",
        f"echo x | tee {_REL}",
        f"tee /tmp/copy {_REL}",
        f"cp x {_REL}",
        f"mv x {_REL}",
        f"install -m 600 x {_REL}",
        f"rsync x {_REL}",
        f"ln -sf x {_REL}",
        f"ln -s {_REL} /tmp/alias",
        f"dd of={_REL}",
        f"truncate -s 0 {_REL}",
        f"sed -i s/a/b/ {_REL}",
        f"sed -Ei s/a/b/ {_REL}",
        f"sed --in-place s/a/b/ {_REL}",
        f"python3 -c \"open('{_REL}','w')\"",
        f"python3 -c \"open('{_REL}','a')\"",
        f"python3 -c \"open('{_REL}','wb')\"",
        f"python3 -c \"open('{_REL}','x')\"",
        f"python3 -c \"open('{_REL}', mode='a')\"",
        f"python3 -c \"open('{_REL}','r+')\"",
        f"python3 -c \"open(f'{_REL}', 'w')\"",
        f"python3 -c \"from pathlib import Path; Path('{_REL}').write_text('x')\"",
        f"python3 writer.py --overall pass; cp x {_REL}",
        f"{_REL.upper()}",
        f"echo x > {_REL.upper()}",
        f"find . -name {_NAME} -delete",
        f"find . -name {_NAME} -exec rm {{}} +",
        f"git log --output={_REL} -- x",
        f"git commit -m {_NAME}",
        f"cat {_REL} > {_REL}",
        f"cat x $(tee {_REL})",
        f"cat <<'EOF' >> {_REL}\ncontent\nEOF",
        f"mv {_REL} /tmp/x",
        f"rm {_REL}",
        f"cp -t {_REL} x",
        f"python3 {_WRITER} -c x > {_REL}",
        f"python3 -c pass {_REL} {_WRITER.replace('guarded_writer', 'other')}",
    ],
)
def test_a_command_that_may_write_the_file_is_blocked(command: str) -> None:
    assert _protected_with_writer().bash_writes(command) is True


@pytest.mark.parametrize(
    "command",
    [
        "",
        f"cat {_REL}",
        f"head -c 10 {_REL}",
        f"tail -f {_REL}",
        f"grep x {_REL}",
        f"rg x {_REL}",
        f"ls -l {_REL}",
        f"stat {_REL}",
        f"test -f {_REL}",
        f"[ -f {_REL} ]",
        f"wc -c {_REL}",
        f"file {_REL}",
        f"diff {_REL} /tmp/other",
        f"sha256sum {_REL}",
        f"find . -name {_NAME} -print",
        f"git log -- {_REL}",
        f"git --no-pager diff -- {_REL}",
        f"git check-ignore {_REL}",
        f"cat {_REL} > /tmp/copy",
        f"cat {_REL} 2>&1",
        f"cat {_REL} 2>/dev/null | wc -l",
        f"cat {_REL} | tee /tmp/copy",
        f"cp {_REL} /tmp/bak",
        f"python3 {_WRITER} --flag",
        f"python3 {_WRITER} --state {_REL}",
        f'python3 "${{CLAUDE_PLUGIN_ROOT}}/{_WRITER}" --state {_REL}',
        "echo x > .claude/memory/other-file",
        f"echo x > {_REL}.bak",
        f"cp x {_REL}-old",
        f"python3 writer.py --overall pass && cat {_REL}",
        f"echo ok; test -f {_REL} && echo present",
    ],
)
def test_a_read_a_sanctioned_script_or_an_unrelated_command_is_allowed(
    command: str,
) -> None:
    assert _protected_with_writer().bash_writes(command) is False


@pytest.mark.parametrize(
    "command",
    [
        f"python3 -c \"print(open('{_REL}').read())\"",
        f"LC_ALL=C cat {_REL}",
        f"sed -n 1p {_REL}",
    ],
)
def test_a_program_outside_the_read_only_list_is_blocked_even_for_a_read(
    command: str,
) -> None:
    assert _protected().bash_writes(command) is True


def test_allow_delete_lets_rm_and_a_move_away_through_and_nothing_else() -> None:
    protected = _protected(allow_delete=True)

    assert protected.bash_writes(f"rm -f {_REL}") is False
    assert protected.bash_writes(f"mv {_REL} /tmp/x") is False
    assert protected.bash_writes(f"rm {_REL}; echo x > {_REL}") is True
    assert protected.bash_writes(f"rm {_REL} > {_REL}") is True
    assert protected.bash_writes(f"cp x {_REL}") is True
    assert protected.bash_writes(f"mv x {_REL}") is True


def test_rm_and_a_move_away_are_writes_when_deletes_are_not_allowed() -> None:
    protected = _protected(allow_delete=False)

    assert protected.bash_writes(f"rm -f {_REL}") is True
    assert protected.bash_writes(f"mv {_REL} /tmp/x") is True


def test_the_name_matches_in_any_letter_case() -> None:
    assert _protected().bash_writes(f"echo x > {_REL.upper()}") is True


def test_a_long_command_that_never_names_the_file_is_not_parsed() -> None:
    long_command = "rm " + "a" * 200_000 + " ; echo done"

    assert _protected().bash_writes(long_command) is False


def test_a_long_padded_statement_ahead_of_a_read_of_the_file_is_allowed() -> None:
    """Under the length bound, padding before a read is not a block."""
    command = "rm " + "a" * 60_000 + f" ; cat {_REL}"

    assert _protected().bash_writes(command) is False


def test_a_command_over_the_length_bound_that_names_the_file_is_blocked() -> None:
    command = "rm " + "a" * 200_000 + f" ; cat {_REL}"

    assert _protected().bash_writes(command) is True


# -- targets_path -----------------------------------------------------------


def _locations_in(root: Path):
    return lambda cwd: [root / _REL]


@pytest.mark.parametrize(
    ("file_path", "cwd_kind"),
    [
        (_REL, "root"),
        ("./" + _REL, "root"),
        ("memory/guarded.dat", "claude-dir"),
        ("@ABSOLUTE@", "elsewhere"),
    ],
    ids=["relative", "dot-slash", "relative-from-subdir", "absolute"],
)
def test_a_path_is_joined_to_cwd_and_matched(
    tmp_path: Path, file_path: str, cwd_kind: str
) -> None:
    cwd = {
        "root": tmp_path,
        "claude-dir": tmp_path / ".claude",
        "elsewhere": Path("/elsewhere"),
    }[cwd_kind]
    file_path = file_path.replace("@ABSOLUTE@", str(tmp_path / _REL))

    assert _protected().targets_path(file_path, str(cwd), _locations_in(tmp_path))


def test_a_tilde_path_is_expanded(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))

    assert _protected().targets_path("~/" + _REL, "/elsewhere", _locations_in(tmp_path))


def test_a_symlink_with_another_name_that_points_at_the_file_is_matched(
    tmp_path: Path,
) -> None:
    (tmp_path / ".claude" / "memory").mkdir(parents=True)
    (tmp_path / _REL).write_text("x")
    link = tmp_path / "innocent.txt"
    link.symlink_to(tmp_path / _REL)

    assert _protected().targets_path(str(link), str(tmp_path), _locations_in(tmp_path))


def test_a_path_through_a_symlinked_directory_is_matched(tmp_path: Path) -> None:
    real = tmp_path / "real"
    (real / ".claude" / "memory").mkdir(parents=True)
    alias = tmp_path / "alias"
    alias.symlink_to(real, target_is_directory=True)

    assert _protected().targets_path(
        str(alias / _REL), "/elsewhere", _locations_in(real)
    )


def test_the_file_name_matches_in_any_letter_case(tmp_path: Path) -> None:
    """The name filter is case-insensitive. The location compare is too only on
    a case-insensitive filesystem, so a case variant matches on macOS and
    Windows and is another file elsewhere."""
    matched = _protected().targets_path(
        ".CLAUDE/Memory/GUARDED.DAT", str(tmp_path), _locations_in(tmp_path)
    )

    assert matched is (sys.platform in ("darwin", "win32"))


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


# -- write_target_path / artifact_locations ---------------------------------


@pytest.mark.parametrize(
    ("tool_input", "expected"),
    [
        ({"file_path": "a.py", "path": "b.py"}, "a.py"),
        ({"path": "b.py"}, "b.py"),
        ({"notebook_path": "n.ipynb"}, "n.ipynb"),
        ({"file_path": "", "path": "b.py"}, "b.py"),
        ({}, ""),
        ({"file_path": 3}, ""),
        ("a.py", ""),
        (None, ""),
    ],
)
def test_the_written_path_is_the_first_non_empty_path_field(
    tool_input: object, expected: str
) -> None:
    assert write_target_path(tool_input) == expected


def test_artifact_locations_are_the_resolved_file_and_the_legacy_path(
    tmp_path: Path,
) -> None:
    root = tmp_path.resolve()
    subprocess.run(
        ["git", "init", "-q", str(root)],
        check=True,
        env=hermetic_git_env(root),
    )

    assert artifact_locations("memory", _NAME, str(root)) == [
        root / ".claude" / "memory" / _NAME,
        root / "memory" / _NAME,
    ]
