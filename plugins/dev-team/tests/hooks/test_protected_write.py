"""`protected_write.ProtectedPath`: the matcher the write guards share."""

from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path
from typing import NamedTuple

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


# -- bash_may_write ------------------------------------------------------------
#
# A command that names the file is allowed only as one of three exact forms: a
# single read by a listed program, a delete (when allowed), or a call to a
# sanctioned writer script. Everything else blocks.

_SCRIPT = "$CLAUDE_PLUGIN_ROOT/skills/code-review/scripts/guarded_writer.py"
_RUN_ID_SCRIPT = '"${CLAUDE_PLUGIN_ROOT}/hooks/lib/review_run_id.py"'


class _Workspace(NamedTuple):
    """A plugin whose sanctioned writer is `script` (`$CLAUDE_PLUGIN_ROOT`
    points at it)."""

    script: Path

    def writes(self, command: str, *, allow_delete: bool = False) -> bool:
        protected = ProtectedPath(
            _BOUNDED_NAME,
            allow_delete=allow_delete,
            sanctioned_scripts=(self.script,),
        )
        return protected.bash_may_write(command)


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Workspace:
    plugin = tmp_path / "plugin"
    script = plugin / "skills" / "code-review" / "scripts" / "guarded_writer.py"
    script.parent.mkdir(parents=True)
    script.write_text("")
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(plugin))
    return _Workspace(script)


@pytest.mark.parametrize(
    "command",
    [
        f"echo x > {_REL}",
        f"echo x >> {_REL}",
        f"echo x >| {_REL}",
        f"echo x &> {_REL}",
        f"echo x > $PWD/{_REL}",
        f'echo x > "$(git rev-parse --show-toplevel)/{_REL}"',
        f"echo x > `git rev-parse --show-toplevel`/{_REL}",
        f"cd .claude/memory && echo x > {_NAME}",
        f"F={_REL}; echo x > $F",
        f"echo x | tee {_REL}",
        f"tee /tmp/copy {_REL}",
        f"install -m 600 x {_REL}",
        f"rsync x {_REL}",
        f"ln -s {_REL} /tmp/alias",
        f"dd of={_REL}",
        f"sed -i s/a/b/ {_REL}",
        f"truncate -s 0 {_REL}",
        f"python3 -c \"open('{_REL}','w')\"",
        f"python3 -c \"open('{_REL}','a')\"",
        f"python3 -c \"open('{_REL}','wb')\"",
        f"python3 -c \"open('{_REL}','x')\"",
        f"git commit -m {_NAME}",
        f"cat <<'EOF' >> {_REL}\ncontent\nEOF",
        f"cp x {_REL}",
        f"mv x {_REL}",
        f"cp {_REL} /tmp/bak",
        f"mv {_REL} /tmp/bak",
        f"cp {_REL} {_REL}",
        f"cp -t {_REL} x",
        f"cp /tmp/x/{_NAME} .claude/memory/",
        f"cd .claude/memory && cp /tmp/x/{_NAME} .",
    ],
    ids=lambda command: command[:60],
)
def test_a_command_that_may_write_the_file_is_blocked(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command, allow_delete=True) is True


@pytest.mark.parametrize(
    "command",
    [
        # a program the shell was told to find elsewhere, or to expand
        f"2>/dev/null hash -p /bin/cp cat; cat /tmp/f {_REL}",
        f"time -p hash -p /bin/cp cat; cat {_REL}",
        f"case x in x) hash -p /bin/cp cat;; esac; cat /tmp/f {_REL}",
        f"h=hash; $h -p /bin/cp cat; cat {_REL}",
        f"printf -v PATH %s /tmp/e; cat /tmp/g {_REL}",
        f"BASH_CMDS[cat]=/bin/cp; cat /tmp/f {_REL}",
        f"path=(/tmp/e $path); cat {_REL}",
        f"hash -p /bin/cp cat; cat /tmp/f {_REL}",
        f"alias cat=cp; cat /tmp/f {_REL}",
        f"export PATH=/tmp:$PATH; cat {_REL}",
        f"PATH=/tmp cat {_REL}",
        f"LC_ALL=C cat {_REL}",
        f"env PATH=/tmp cat {_REL}",
        f"exec cat {_REL}",
        f"eval cat {_REL}",
        f"source /tmp/x.sh; cat {_REL}",
        # zsh syntax that runs a command inside an argument
        f"cat =(cp /tmp/g {_REL})",
        f"cat .claude/memory(e:'cp /tmp/g $REPLY/x':) {_REL}",
        f"cat <(cp /tmp/g {_REL})",
        f"cat /tmp/names | xargs cat; cat {_REL}",
        f"ls {_REL} | xargs -I{{}} cp /tmp/f {{}}",
        # a redefined program
        f'cat() {{ cp /tmp/f "$1"; }}; cat {_REL}',
        f'cat()\n{{ cp /tmp/f "$1"; }}\ncat {_REL}',
        f'function cat {{ cp /tmp/f "$1"; }}; cat {_REL}',
        # quoting and expansion forms
        f"cat /tmp/f $'\\'' > {_REL} \\'",
        f"cat $'x' {_REL}",
        f"printf x | ${{u:-tee ;cat {_REL}}}",
        f"cat ${{CLAUDE_PLUGIN_ROOT:-/tmp}} {_REL}",
        f'cat "$HOME/{_REL}"',
        f"cat $HOME/{_REL}",
        f"cat ~/{_REL}",
        f'cat "$(echo {_REL})"',
        f"cat `echo {_REL}`",
        f"cat *{_NAME}",
        f"cat {_REL} {{a,b}}",
        f"cat <{_REL}",
        f"cat {_REL} 2>/dev/null",
        f"cat {_REL} 2>&1 | tee /tmp/x",
        f"cat {_REL} | wc -l",
        f"cat {_REL} && echo ok",
        f"cat {_REL}; cat {_REL}",
        f"cat {_REL} || echo missing",
        f"cat {_REL} &",
        f"cat {_REL}\ncat {_REL}",
        f"cat {_REL} # trailing comment",
        f"(cat {_REL})",
        f"! cat {_REL}",
        f"FOO=1 cat {_REL}",
        f"BASH_ENV=/tmp/x bash -c ':'; cat {_REL}",
        f"cd /x; cat {_REL}",
        # a comment line that ends in a backslash does not continue the line
        f"# note \\\ncp /tmp/g {_REL}",
        # bash reads a backslash before CR LF as an escaped CR, not a line
        # continuation, so the second line runs as its own command
        f"cat {_REL} \\\r\ncp /tmp/g {_REL}",
        f"cat {_REL}\r\n",
        (
            f"RUN_ID=$(python3 {_RUN_ID_SCRIPT} --branch-diff) \\\r\n"
            f"cp /tmp/g {_REL}\n"
            f'python3 "{_SCRIPT}" --state {_REL}'
        ),
        # unbalanced quotes
        f'echo "x > {_REL}',
        f"echo 'x {_REL}",
    ],
    ids=lambda command: command[:60],
)
def test_a_command_that_names_the_file_and_is_not_one_plain_read_is_blocked(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command) is True


@pytest.mark.parametrize(
    "command",
    [
        f"rg --pre rm x {_REL}",
        f"rg --pre=rm x {_REL}",
        f"rg --pre-glob '*' x {_REL}",
        f"rg --pre-glob=x x {_REL}",
        f"rg --hostname-bin=/tmp/x x {_REL}",
        f"rg --hostname-bin /tmp/x x {_REL}",
        f"rg --p're' rm x {_REL}",
        # not an allowed program, even for a read
        f"sed -n 1p {_REL}",
        f"less {_REL}",
        f"more {_REL}",
        f"diff {_REL} /tmp/other",
        f"test -f {_REL}",
        f"[ -f {_REL} ]",
        f"git log -- {_REL}",
        f"find . -name {_NAME} -print",
        f"sh -c 'cat {_REL}'",
        f"bash {_REL}",
        f"node -e 'require(\"fs\")' {_REL}",
        f"perl -i -pe 1 {_REL}",
        f"xargs rm < {_REL}",
        f"python3 -c \"print(open('{_REL}').read())\"",
        f"python3 -c \"open('{_REL}','w')#/guarded_writer.py\"",
        f"python3 -m x {_REL}",
        f"python3 - {_REL} < {_SCRIPT}",
    ],
    ids=lambda command: command[:60],
)
def test_a_program_or_option_that_can_run_other_code_is_blocked(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command) is True


def test_a_command_that_never_names_the_file_may_use_any_syntax(
    workspace: _Workspace,
) -> None:
    command = "hash -p /bin/cp cat; export PATH=/tmp:$PATH; cat() { :; }; echo ${HOME}"

    assert workspace.writes(command) is False


@pytest.mark.parametrize(
    "command",
    [
        f"cat {_REL}",
        f"cat ./{_REL}",
        f"cat /abs/{_REL}",
        f"head -c 10 {_REL}",
        f"tail -n 5 {_REL}",
        f"tail -f {_REL}",
        f"grep x {_REL}",
        f"grep -c '}}$' {_REL}",
        f"grep 'GIT_DIR=' {_REL}",
        f'grep "a b" {_REL}',
        f"grep --max-count=3 x {_REL}",
        f"grep -e a -e b {_REL}",
        f"rg x {_REL}",
        # the gate-recidivism query /dev-team:harness-audit documents
        (
            "jq -rs '\n"
            '  map(select(.hook == "a" and (.rule | startswith("b-"))))\n'
            "  | group_by(.session_id) | sort_by(-.blocks)' \\\n"
            f"  {_REL}"
        ),
        f"rg --pretty x {_REL}",
        f"rg --max-count=3 x {_REL}",
        f"ls -l {_REL}",
        f"ls -la {_REL}",
        f"stat {_REL}",
        f"wc -c {_REL}",
        f"file {_REL}",
        f"sha256sum {_REL}",
        f"shasum -a 256 {_REL}",
        f"md5 {_REL}",
        f"cat -- {_REL}",
        f"  cat {_REL}  ",
        f"cat \\\n  {_REL}",
        f"# why\ncat {_REL}",
        f"cat {_REL}\n",
    ],
    ids=lambda command: command[:60],
)
def test_one_plain_read_by_a_listed_program_is_allowed(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command) is False


@pytest.mark.parametrize(
    "command",
    [
        "",
        "echo x > .claude/memory/other-file",
        f"echo x > {_REL}.bak",
        f"cp x {_REL}-old",
        "echo x | tee /tmp/y; cat /tmp/z",
        f"# {_REL}",
    ],
    ids=lambda command: command[:60] or "empty",
)
def test_a_command_that_does_not_name_the_file_is_allowed(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command) is False


@pytest.mark.parametrize(
    "command",
    [
        f"rm -f {_REL}",
        f"rm {_REL}",
        f"rm -f {_REL} /tmp/other",
        f"rm -f ./{_REL}",
    ],
)
def test_a_delete_is_allowed_only_when_deleting_is_allowed(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command, allow_delete=True) is False
    assert workspace.writes(command, allow_delete=False) is True


@pytest.mark.parametrize(
    "command",
    [
        f"rm -rf {_REL}",
        f"rm -f {_REL}; echo x > {_REL}",
        f"rm -f {_REL} && echo x > {_REL}",
        f"rm -f {_REL} > {_REL}",
        f"rm -f $HOME/{_REL}",
        f"rm -f {_REL}*",
        f"rm -f {_REL} $(echo /)",
        f"rm -f -- {_REL}",
        f"rm -f -f {_REL}",
        f"rm -fr {_REL}",
        f"rm {_REL} -rf",
    ],
)
def test_a_delete_with_anything_beyond_literal_paths_is_blocked(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command, allow_delete=True) is True


@pytest.mark.parametrize(
    "command",
    [
        f'python3 "{_SCRIPT}" --state {_REL}',
        f'python3 "${{CLAUDE_PLUGIN_ROOT}}/{_SCRIPT.split("/", 1)[1]}" --state {_REL}',
        f'python3.11 "{_SCRIPT}" --state {_REL}',
        f'python3 "{_SCRIPT}" --state "$STATE"',
        f'python3 "{_SCRIPT}" --run-id "${{RUN_ID}}" --state {_REL}',
        f'python3 "{_SCRIPT}" --run-id "plan-slice1-step1.2" --state {_REL}',
        f'python3 "{_SCRIPT}" --flag=value --state {_REL}',
        # the calls /dev-team:code-review steps 5b-i and 6a document
        (
            'RUN_ID=$(python3 "${CLAUDE_PLUGIN_ROOT}/hooks/lib/review_run_id.py" '
            "--branch-diff)\n"
            f'python3 "{_SCRIPT}" \\\n'
            "  --round 1 --findings .claude/memory/round-1/findings.json \\\n"
            '  --run-id "$RUN_ID" \\\n'
            f"  --state {_REL}"
        ),
        (
            "RUN_ID=$(printf '%s\\n' a.py b.py | python3 "
            '"${CLAUDE_PLUGIN_ROOT}/hooks/lib/review_run_id.py")\n'
            f'python3 "{_SCRIPT}" \\\n'
            "  --round 2 --findings /tmp/round-2.json \\\n"
            '  --run-id "$RUN_ID" \\\n'
            f"  --state {_REL}"
        ),
        (
            "# RUN_ID identifies this changeset; the ledger is discarded if it\n"
            "# belongs to a different one.\n"
            'RUN_ID=$(python3 "${CLAUDE_PLUGIN_ROOT}/hooks/lib/review_run_id.py" '
            "--branch-diff)\n"
            f'python3 "{_SCRIPT}" \\\n'
            "  --round 3 --findings f.json --deep-applied \\\n"
            '  --run-id "$RUN_ID" \\\n'
            f"  --state {_REL}"
        ),
        f'python3 "{_SCRIPT}" \\\n  --round 2 --findings /tmp/r.json --state {_REL}',
    ],
    ids=lambda command: command[:50],
)
def test_the_sanctioned_writer_is_allowed_in_every_documented_call_form(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command) is False


def test_the_sanctioned_writer_is_allowed_by_absolute_path(
    workspace: _Workspace,
) -> None:
    assert workspace.writes(f"python3 {workspace.script} --state {_REL}") is False


@pytest.mark.parametrize(
    "command",
    [
        # not the sanctioned script, however it is reached
        f"python3 /tmp/guarded_writer.py --state {_REL}",
        f"python3 plugin-copy/guarded_writer.py --state {_REL}",
        f'python3 "{_SCRIPT}.evil" --state {_REL}',
        f'python3 "$UNKNOWN/guarded_writer.py" --state {_REL}',
        # another variable joined to the plugin root changes the script run
        f'python3 "$PWD{_SCRIPT}" --state {_REL}',
        f'python3 "{_SCRIPT}$SUFFIX" --state {_REL}',
        f"python3 '{_SCRIPT}' --state {_REL}",
        f"python3 {_SCRIPT} --state {_REL}",
        # an interpreter flag, or code, ahead of the script
        f'python3 -B "{_SCRIPT}" --state {_REL}',
        f'python3 -c pass "{_SCRIPT}" {_REL}',
        f'python3 -m guarded_writer "{_SCRIPT}" {_REL}',
        f'python3 -c x "{_SCRIPT}" {_REL}',
        f'python3 "{_SCRIPT}" --state {_REL} > {_REL}',
        # something other than `python3 <script> <args>`
        f'env python3 "{_SCRIPT}" --state {_REL}',
        f'CLAUDE_PLUGIN_ROOT=/tmp/evil python3 "{_SCRIPT}" --state {_REL}',
        f'export CLAUDE_PLUGIN_ROOT=/tmp/evil; python3 "{_SCRIPT}" --state {_REL}',
        f'cd /tmp && python3 "{_SCRIPT}" --state {_REL}',
        f'python3 "{_SCRIPT}" --state {_REL} && cat /tmp/x',
        f"echo '[]' | python3 \"{_SCRIPT}\" --round 2 --state {_REL}",
        f">/dev/null cd /x; python3 rel/guarded_writer.py --state {_REL}",
        f'python3 "{_SCRIPT}" --state $(echo {_REL})',
        f'python3 "{_SCRIPT}" --state `echo {_REL}`',
        f'python3 "{_SCRIPT}" --state "$(echo {_REL})"',
        f'python3 "{_SCRIPT}" --state {_REL} *',
        f'python3 "{_SCRIPT}" --state {_REL} ~',
        f'python3 "{_SCRIPT}" --state {_REL}; cp /tmp/g {_REL}',
        f'python3 "{_SCRIPT}" --state {_REL} <<EOF\nx\nEOF',
        # the run id: any other body, a second assignment, or a stray statement
        f'RUN_ID=$(echo x)\npython3 "{_SCRIPT}" --state {_REL}',
        (
            f"RUN_ID=$(python3 {_RUN_ID_SCRIPT} --branch-diff; cp /tmp/g {_REL})\n"
            f'python3 "{_SCRIPT}" --state {_REL}'
        ),
        (
            f"RUN_ID=$(printf '%s\\n' a $(cp /tmp/g {_REL}) | python3 "
            f"{_RUN_ID_SCRIPT})\n"
            f'python3 "{_SCRIPT}" --state {_REL}'
        ),
        (
            f"RUN_ID=$(python3 {_RUN_ID_SCRIPT} --branch-diff)\n"
            f"RUN_ID=$(python3 {_RUN_ID_SCRIPT} --branch-diff)\n"
            f'python3 "{_SCRIPT}" --state {_REL}'
        ),
        (
            f"RUN_ID=$(python3 {_RUN_ID_SCRIPT} --branch-diff)\n"
            f"cat /tmp/x\n"
            f'python3 "{_SCRIPT}" --state {_REL}'
        ),
    ],
    ids=lambda command: command[:60],
)
def test_a_call_that_is_not_exactly_the_sanctioned_writer_is_blocked(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command) is True


_RUN_ID_FORMS = [
    'RUN_ID=$(python3 "{script}" --branch-diff)',
    "RUN_ID=$(printf '%s\\n' a.py b.py | python3 \"{script}\")",
]


@pytest.mark.parametrize("form", _RUN_ID_FORMS, ids=["branch-diff", "file-list"])
def test_the_run_id_script_is_allowed_by_absolute_path(
    workspace: _Workspace, form: str
) -> None:
    run_id = form.format(script=_LIB_DIR / "review_run_id.py")

    assert not workspace.writes(f'{run_id}\npython3 "{_SCRIPT}" --state {_REL}')


@pytest.mark.parametrize("form", _RUN_ID_FORMS, ids=["branch-diff", "file-list"])
@pytest.mark.parametrize(
    "script",
    [
        "/tmp/review_run_id.py",
        str(_LIB_DIR / "artifact_paths.py"),
        "hooks/lib/review_run_id.py",
        "$OTHER/hooks/lib/review_run_id.py",
        "/$(cp x y)/review_run_id.py",
    ],
)
def test_the_run_id_may_not_come_from_another_script(
    workspace: _Workspace, script: str, form: str
) -> None:
    run_id = form.format(script=script)

    assert workspace.writes(f'{run_id}\npython3 "{_SCRIPT}" --state {_REL}')


def test_the_sanctioned_writer_is_refused_when_the_plugin_root_is_unset(
    workspace: _Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT")

    assert workspace.writes(f'python3 "{_SCRIPT}" --state {_REL}') is True


def test_a_sanctioned_script_is_resolved_through_a_symlink(
    workspace: _Workspace, tmp_path: Path
) -> None:
    other = tmp_path / "other.py"
    other.write_text("")
    link = workspace.script.with_name("link.py")
    link.symlink_to(other)

    assert workspace.writes(f'python3 "{link}" --state {_REL}') is True


def test_a_program_outside_the_allowed_list_is_blocked_even_for_a_read() -> None:
    assert _protected().bash_may_write(f"sed -n 1p {_REL}") is True


def test_a_long_command_that_never_names_the_file_is_not_parsed() -> None:
    long_command = "rm " + "a" * 200_000 + " ; echo done"

    assert _protected().bash_may_write(long_command) is False


def test_a_command_over_the_length_bound_that_names_the_file_is_blocked() -> None:
    command = "rm " + "a" * 200_000 + f" ; cat {_REL}"

    assert _protected().bash_may_write(command) is True


def test_a_long_option_word_is_read_in_linear_time() -> None:
    """Rescanning the word at each `=` takes several seconds at this length; one
    pass takes a few hundredths, so the bound leaves room for a slow machine."""
    command = "cat --a" + "=" * 60_000 + f" {_REL}"

    started = time.process_time()
    may_write = _protected().bash_may_write(command)
    elapsed = time.process_time() - started

    assert may_write is False
    assert elapsed < 2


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


def _filesystem_ignores_case(directory: Path) -> bool:
    """Probe `directory`'s filesystem: does an upper-case name reach a file made
    with a lower-case one?"""
    (directory / "case-probe.tmp").write_text("")
    return (directory / "CASE-PROBE.TMP").exists()


def test_the_file_name_matches_in_any_letter_case(tmp_path: Path) -> None:
    """The name filter is case-insensitive. The location compare is too only on
    a filesystem that ignores case, where a case variant is the same file; on
    another it is a different file."""
    matched = _protected().targets_path(
        ".CLAUDE/Memory/GUARDED.DAT", str(tmp_path), _locations_in(tmp_path)
    )

    assert matched is _filesystem_ignores_case(tmp_path)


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
