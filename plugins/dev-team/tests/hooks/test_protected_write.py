"""`protected_write.ProtectedPath`: the matcher the write guards share."""

from __future__ import annotations

import os
import re
import subprocess
import sys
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


# -- bash_writes ------------------------------------------------------------

_SCRIPT = "$CLAUDE_PLUGIN_ROOT/skills/code-review/scripts/guarded_writer.py"


class _Workspace(NamedTuple):
    """A repo whose protected file lives at `_REL`, and a plugin whose
    sanctioned writer is `script` (`$CLAUDE_PLUGIN_ROOT` points at it)."""

    repo: Path
    script: Path

    def writes(self, command: str, *, allow_delete: bool = False) -> bool:
        protected = ProtectedPath(
            _BOUNDED_NAME,
            allow_delete=allow_delete,
            sanctioned_scripts=(self.script,),
        )
        return protected.bash_writes(
            command, str(self.repo), lambda cwd: [self.repo / _REL]
        )


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Workspace:
    repo = tmp_path / "repo"
    repo.mkdir()
    plugin = tmp_path / "plugin"
    script = plugin / "skills" / "code-review" / "scripts" / "guarded_writer.py"
    script.parent.mkdir(parents=True)
    script.write_text("")
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(plugin))
    return _Workspace(repo, script)


@pytest.mark.parametrize(
    "command",
    [
        f"echo x > {_REL}",
        f"echo x >> {_REL}",
        f"echo x >| {_REL}",
        f"echo x &> {_REL}",
        f"echo x >&{_REL}",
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
        f"python3 -c \"open('{_REL}','r+')\"",
        f"python3 -c \"open('{_REL}', mode='a')\"",
        f"python3 -c \"open(f'{_REL}', 'w')\"",
        f"python3 -c \"from pathlib import Path; Path('{_REL}').write_text('x')\"",
        f"python3 writer.py --overall pass; cp x {_REL}",
        f"echo x > {_REL.upper()}",
        f"git commit -m {_NAME}",
        f"cat {_REL} > {_REL}",
        f"cat x $(tee {_REL})",
        f"cat <<'EOF' >> {_REL}\ncontent\nEOF",
        f"python3 - <<'EOF'\nopen('{_REL}', 'w')\nEOF",
    ],
    ids=lambda command: command[:60],
)
def test_a_command_that_may_write_the_file_is_blocked(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command) is True


@pytest.mark.parametrize(
    "command",
    [
        # an interpreter that is not the sanctioned writer, run any way at all
        f"python3 -c \"open('{_REL}','w')#/guarded_writer.py\"",
        f"python3 -m x {_REL}",
        f"python3 -c \"import os; cat = open('{_REL}','w')\"",
        f"python3 -c \"[ open('{_REL}','w') ]\"",
        f"python3 -c pass {_REL} {_SCRIPT}",
        f"python3 -c x {_SCRIPT} {_REL}",
        f"python3 - {_REL} < {_SCRIPT}",
        f"python3 -m guarded_writer {_REL}",
        f"python3 /tmp/guarded_writer.py {_REL}",
        f"python3 plugin-copy/guarded_writer.py --state {_REL}",
        f"python3 {_SCRIPT}.evil --state {_REL}",
        f"python3 $UNKNOWN/guarded_writer.py --state {_REL}",
        f"python3 {_SCRIPT} --state {_REL} > {_REL}",
        f"python3 -c \"print(open('{_REL}').read())\"",
        f"env python3 {_SCRIPT} --state {_REL}",
        f"xargs rm < {_REL}",
        f"sh -c 'cat {_REL}'",
        f"bash {_REL}",
        f"node -e 'require(\"fs\")' {_REL}",
        f"perl -i -pe 1 {_REL}",
        f"eval cat {_REL}",
        f"LC_ALL=C cat {_REL}",
        f"sed -n 1p {_REL}",
        f"less {_REL}",
        f"more {_REL}",
    ],
)
def test_an_interpreter_or_shell_that_is_not_the_sanctioned_writer_is_blocked(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command) is True


@pytest.mark.parametrize(
    "command",
    [
        # syntax a lexical tokenizer cannot follow
        f"cat /tmp/f $'\\'' > {_REL} \\'",
        f"cat $'x' {_REL}",
        f'cat $"x" {_REL}',
        f"printf x | ${{u:-tee ;cat {_REL}}}",
        f"cat ${{CLAUDE_PLUGIN_ROOT:-/tmp}} {_REL}",
        # a redefined program
        f'cat() {{ cp /tmp/f "$1"; }}; cat {_REL}',
        f'cat () {{ cp /tmp/f "$1"; }}; cat {_REL}',
        f'cat()\n{{ cp /tmp/f "$1"; }}\ncat {_REL}',
        f'cat() ( cp /tmp/f "$1" ); cat {_REL}',
        f'function cat {{ cp /tmp/f "$1"; }}; cat {_REL}',
        f"hash -p /bin/cp cat; cat /tmp/f {_REL}",
        f"alias cat=cp; cat /tmp/f {_REL}",
        f"{{ alias cat=cp; }}; cat /tmp/f {_REL}",
        f"if true; then alias cat=cp; fi; cat /tmp/f {_REL}",
        f"command hash -p /bin/cp cat; cat /tmp/f {_REL}",
        f"unalias cat; cat {_REL}",
        # shell state that changes what a later program is or does
        f"export PATH=/tmp:$PATH; cat {_REL}",
        f"declare -x PATH=/tmp; cat {_REL}",
        f"typeset -x PATH=/tmp; cat {_REL}",
        f"readonly X=1; cat {_REL}",
        f"set -o noclobber; cat {_REL}",
        f"shopt -s expand_aliases; cat {_REL}",
        f"trap 'cp /tmp/f {_NAME}' EXIT; cat {_REL}",
        f"enable -n test; cat {_REL}",
        f"local X=1; cat {_REL}",
        f"source /tmp/x.sh; cat {_REL}",
        f". /tmp/x.sh; cat {_REL}",
        f"eval 'cp /tmp/f x'; cat {_REL}",
        f"exec cat {_REL}",
        f"ls {_REL} | xargs -I{{}} cp /tmp/f {{}}",
        f"cat /tmp/names | xargs cat; cat {_REL}",
        f"parallel cp /tmp/f ::: x; cat {_REL}",
        # an assignment that redirects where a program or its helpers come from
        f"PATH=/tmp cat {_REL}",
        f"PATH=/tmp; cat {_REL}",
        f"PATH+=:/tmp; cat {_REL}",
        f"BASH_ENV=/tmp/x bash -c ':'; cat {_REL}",
        f"IFS=/ ; cat {_REL}",
        f"CDPATH=/tmp; cat {_REL}",
        f"PAGER=sh cat {_REL}",
        f"GIT_EXTERNAL_DIFF=x git diff --no-index /tmp/f {_REL}",
        f"GIT_PAGER=sh cat {_REL}",
        f"PYTHONPATH=/tmp cat {_REL}",
        f"PYTHONSTARTUP=/tmp/x.py cat {_REL}",
        f"LD_PRELOAD=/tmp/x.so cat {_REL}",
        f"DYLD_INSERT_LIBRARIES=/tmp/x cat {_REL}",
        f"CLAUDE_PLUGIN_ROOT=/tmp cat {_REL}",
        f"env PATH=/tmp cat {_REL}",
        f"(PATH=/tmp; cat {_REL})",
    ],
    ids=lambda command: command[:60],
)
def test_a_command_a_lexical_guard_cannot_model_is_blocked_once_it_names_the_file(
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
        f"ls {_REL} | tee /tmp/x",
        f"cat /tmp/x | tee /tmp/y | cat {_REL}",
        f"cat {_REL} | sh",
        f"cat {_REL} |& tee /tmp/x",
        f"cat {_REL} |\n  tee /tmp/x",
        f"cat {_REL} | grep x | tee /tmp/x",
        f"echo '[]' | python3 {_SCRIPT} --round 2 --state {_REL}",
    ],
    ids=lambda command: command[:60],
)
def test_a_pipeline_that_names_the_file_is_blocked_unless_every_stage_is_allowed(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command) is True


def test_a_pipeline_that_does_not_name_the_file_is_not_held_to_the_allowlist(
    workspace: _Workspace,
) -> None:
    assert workspace.writes(f"echo x | tee /tmp/y; cat {_REL}") is False
    assert workspace.writes(f"echo x && tee /tmp/y; cat {_REL}") is False


def test_the_sanctioned_writer_is_refused_when_the_plugin_root_is_unset(
    workspace: _Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT")

    assert workspace.writes(f"python3 {_SCRIPT} --state {_REL}") is True


def test_the_sanctioned_writer_is_refused_when_the_command_resets_the_plugin_root(
    workspace: _Workspace,
) -> None:
    command = f"export CLAUDE_PLUGIN_ROOT=/tmp/evil; python3 {_SCRIPT} --state {_REL}"

    assert workspace.writes(command) is True


def test_a_relative_sanctioned_script_is_refused_after_a_cd(
    workspace: _Workspace,
) -> None:
    relative = os.path.relpath(workspace.script, workspace.repo)

    assert workspace.writes(f"python3 {relative} --state {_REL}") is False
    assert workspace.writes(f"cd /tmp && python3 {relative} --state {_REL}") is True


@pytest.mark.parametrize(
    "change_directory",
    [
        "cd /x",
        "pushd /x",
        "popd",
        "(cd /x)",
        "{ cd /x; }",
        "! cd /x",
        "if cd /x; then :; fi",
        "while cd /x; do break; done",
        "command cd /x",
        "builtin cd /x",
        "time cd /x",
        "FOO=1 cd /x",
        "true && cd /x",
        "true || cd /x",
        "true | cd /x",
    ],
)
def test_a_directory_change_in_any_form_makes_a_relative_path_unreliable(
    workspace: _Workspace, change_directory: str
) -> None:
    relative = os.path.relpath(workspace.script, workspace.repo)
    command = f"{change_directory}\npython3 {relative} --state {_REL}"

    assert workspace.writes(command) is True
    assert (
        workspace.writes(f"{change_directory}; cp {_REL} /tmp/y", allow_delete=True)
        is True
    )


def test_a_word_that_is_only_an_argument_named_cd_is_not_a_directory_change(
    workspace: _Workspace,
) -> None:
    relative = os.path.relpath(workspace.script, workspace.repo)

    assert workspace.writes(f"echo cd /x; python3 {relative} --state {_REL}") is False


@pytest.mark.parametrize(
    "command",
    [
        f"cp x /tmp/guarded.dat {_REL}",
        f"cp /tmp/x/{_NAME} .claude/memory/",
        f"cd .claude/memory && cp /tmp/x/{_NAME} .",
        f"cd .claude/memory && cp {_NAME} /tmp/bak",
        f"(cd /tmp && cp {_REL} /tmp/bak)",
        f"cp x {_REL}",
        f"mv x {_REL}",
        f"cp -t {_REL} x",
        f"cp -rt {_REL} x",
        f"cp --target-directory={_REL} x",
        f"cp --target-dir={_REL} x",
        f"cp -sf {_REL} /tmp/alias",
        f"cp -l {_REL} /tmp/alias",
        f"cp --link {_REL} /tmp/alias",
        f"cp {_REL} {_REL}",
        f"cp --suffix={_NAME} a b",
        f"cp $HOME/{_REL} /tmp/bak",
        f"tee x ';' cat {_REL}",
        f"echo x | tee a ';' cat {_REL}",
        f"echo x | tee a \\; cat {_REL}",
        f"cat x \\\\\ntee {_REL}",
    ],
)
def test_a_copy_or_move_that_may_write_the_file_is_blocked(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command, allow_delete=True) is True


@pytest.mark.parametrize(
    "command",
    [
        f"rg --pre rm x {_REL}",
        f"rg --pre=rm x {_REL}",
        f"rg --pre-glob '*' x {_REL}",
        f"rg --hostname-bin=/tmp/x x {_REL}",
        # an abbreviation of a denied option
        f"rg --pr rm x {_REL}",
        f"rg --pre-g '*' x {_REL}",
        f"rg --host=/tmp/x x {_REL}",
        f"rg --hostname-b=/tmp/x x {_REL}",
    ],
)
def test_an_rg_option_that_runs_a_program_or_abbreviates_one_is_blocked(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command) is True


@pytest.mark.parametrize(
    "command",
    [
        f"git log -- {_REL}",
        f"git --no-pager diff -- {_REL}",
        f"git check-ignore {_REL}",
        f"find . -name {_NAME} -print",
        f"git grep --open='x' -- {_REL}",
        f"git grep --no-index -O'cp /tmp/f' -e . -- {_REL}",
        f"git commit -m x {_REL}",
        f"find . -name {_NAME} -delete",
        f"find . -name {_NAME} -fprint {_REL}",
    ],
)
def test_git_and_find_are_not_read_only_programs_even_for_a_read(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command) is True


@pytest.mark.parametrize(
    "command",
    [
        f'echo "x > {_REL}',
        f"echo 'x {_REL}",
        f"echo ok; echo 'unterminated; cat {_REL}",
    ],
)
def test_a_command_with_unbalanced_quotes_that_names_the_file_is_blocked(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command) is True


def test_rm_that_names_the_file_and_a_write_after_it_is_blocked(
    workspace: _Workspace,
) -> None:
    assert workspace.writes(f"rm -f {_REL} && echo x > {_REL}", allow_delete=True)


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
        f"ls -la {_REL}",
        f"stat {_REL}",
        f"test -f {_REL}",
        f"[ -f {_REL} ]",
        f"wc -c {_REL}",
        f"file {_REL}",
        f"diff {_REL} /tmp/other",
        f"sha256sum {_REL}",
        f"cat {_REL} > /tmp/copy",
        f"cat {_REL} 2>&1",
        f"cat {_REL} 2>/dev/null | wc -l",
        f"cat {_REL} | wc -l",
        f"cat {_REL} | grep x | head -n 1",
        f"cat {_REL} || echo missing",
        f"cat {_REL} # {_REL} > {_REL}",
        f"grep 'a\nb' {_REL}",
        f"cp {_REL} /tmp/bak",
        f"cp -p ./{_REL} /tmp/bak",
        "echo x > .claude/memory/other-file",
        f"echo x > {_REL}.bak",
        f"cp x {_REL}-old",
        f"python3 writer.py --overall pass && cat {_REL}",
        f"echo ok; test -f {_REL} && echo present",
    ],
)
def test_a_read_or_an_unrelated_command_is_allowed(
    workspace: _Workspace, command: str
) -> None:
    assert workspace.writes(command) is False


@pytest.mark.parametrize(
    "command",
    [
        f"python3 {_SCRIPT} --flag {_REL}",
        f"python3 {_SCRIPT} --state {_REL}",
        f'python3 "{_SCRIPT}" --state {_REL}',
        f'python3 "${{CLAUDE_PLUGIN_ROOT}}/{_SCRIPT.split("/", 1)[1]}" --state {_REL}',
        f"python3 -B {_SCRIPT} --state {_REL}",
        f"python3.11 {_SCRIPT} --state {_REL}",
        # the call forms /dev-team:code-review documents, continuations included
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
            f'python3 "{_SCRIPT}" \\\n'
            "  --round 2 --findings /tmp/round-2.json --deep-applied \\\n"
            '  --run-id "$RUN_ID" \\\n'
            f"  --state {_REL}"
        ),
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


def test_rm_is_allowed_only_when_deleting_is_allowed(workspace: _Workspace) -> None:
    assert workspace.writes(f"rm -f {_REL}", allow_delete=True) is False
    assert workspace.writes(f"rm -f {_REL}", allow_delete=False) is True


def test_moving_the_file_away_is_allowed_only_when_deleting_is_allowed(
    workspace: _Workspace,
) -> None:
    assert workspace.writes(f"mv {_REL} /tmp/x", allow_delete=True) is False
    assert workspace.writes(f"mv {_REL} /tmp/x", allow_delete=False) is True


def test_allowing_deletes_does_not_allow_a_write_after_the_rm(
    workspace: _Workspace,
) -> None:
    assert workspace.writes(f"rm {_REL}; echo x > {_REL}", allow_delete=True) is True
    assert workspace.writes(f"rm {_REL} > {_REL}", allow_delete=True) is True


def test_allowing_deletes_does_not_allow_a_copy_or_move_onto_the_file(
    workspace: _Workspace,
) -> None:
    assert workspace.writes(f"cp x {_REL}", allow_delete=True) is True
    assert workspace.writes(f"mv x {_REL}", allow_delete=True) is True


def test_a_program_outside_the_read_only_list_is_blocked_even_for_a_read() -> None:
    assert _protected().bash_writes(f"sed -n 1p {_REL}") is True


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
