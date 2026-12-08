"""Unit tests for hooks/proto_push_guard.py.

The guard is blocking: it exits 2 with the reason on stderr and nothing on
stdout, and exits 0 with no output for a call it allows. Decision tests run
`decide` against real git repositories in a temp directory.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_HOOKS_DIR = _REPO_ROOT / "plugins" / "dev-team" / "hooks"
sys.path.insert(0, str(_HOOKS_DIR))
sys.path.insert(0, str(_HOOKS_DIR / "lib"))

import proto_push_guard as guard

_HOOK = _HOOKS_DIR / "proto_push_guard.py"
_TIMEOUT_SECONDS = 120
_BRANCH = "proto/login"
# Literal on purpose: the hook's own constants are not the oracle.
_GRADUATE = "/web-prototype graduate"
_IDENTITY = ["-c", "user.name=t", "-c", "user.email=t@t"]


@pytest.fixture(autouse=True)
def _isolated_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep ambient git config and any enclosing repository out of the probes."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(name, raising=False)


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *_IDENTITY, *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        timeout=_TIMEOUT_SECONDS,
    )


def _repo(tmp_path: Path, current: str, *, with_proto: bool = True) -> Path:
    """`tmp_path/repo` on branch `current`, plus a worktree `../wt`. With
    `with_proto`, a local `proto/login` exists; when it is not the current
    branch, `../repo-proto-login` is its worktree."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "initial")
    if with_proto:
        _git(repo, "branch", _BRANCH)
    _git(repo, "worktree", "add", "-q", "../wt", "-b", "wt-branch")
    if current == _BRANCH:
        _git(repo, "checkout", "-q", _BRANCH)
    else:
        _git(repo, "checkout", "-q", "-b", current)
        if with_proto:
            _git(repo, "worktree", "add", "-q", "../repo-proto-login", _BRANCH)
    return repo


def _named_ref_block(branch: str = _BRANCH) -> str:
    # Literal on purpose: the hook's own message builder is not the oracle.
    return (
        f"[BLOCK] proto_push_guard: {branch} is a local-only prototype branch and "
        "must not be pushed. Run /web-prototype graduate to publish a handoff "
        "branch for review instead.\n"
    )


def _assert_names_proto_branch(
    message: str | None, command: str, branch: str = _BRANCH
) -> None:
    """The block that every targeted-path row applies to a decision: the exact
    named-ref block, not the "not fully visible" fallback."""
    assert message is not None, f"not blocked: {command}"
    assert message == _named_ref_block(branch), f"not the named-ref block: {message}"


def _assert_blocks_proto_push(command: str, cwd: Path, branch: str = _BRANCH) -> None:
    """Shared by the real rows and the meta-test that proves they can fail."""
    _assert_names_proto_branch(guard.decide(command, str(cwd)), command, branch)


# (current branch, command): every one must be blocked.
_BLOCKED_ROWS = [
    ("feature/x", "git push fork proto/login"),
    ("proto/login", "git push"),
    ("feature/x", "git push origin HEAD:proto/login"),
    ("feature/x", "git push origin +refs/heads/proto/login"),
    ("feature/x", "git push --all fork"),
    ("feature/x", "git push --mirror fork"),
    ("proto/login", "cd ../wt && git push"),
    ("feature/x", 'bash -c "git push fork proto/login"'),
    ("proto/login", "env GIT_TRACE=1 git push"),
    ("feature/x", "git -C ../repo-proto-login push"),
    ("feature/x", "cd ../repo-proto-login && git push"),
    ("feature/x", "pushd ../repo-proto-login && git push"),
    ("feature/x", "cd -P ../repo-proto-login && git push"),
    ("feature/x", "cd -- ../repo-proto-login && git push"),
    ("proto/login", "git push origin"),
    ("proto/login", "git push -u origin HEAD"),
    ("feature/x", "git push origin :proto/login"),
    ("feature/x", 'eval "git push fork proto/login"'),
]


@pytest.mark.parametrize(("current", "command"), _BLOCKED_ROWS)
def test_a_push_that_could_send_a_prototype_ref_is_blocked(
    current: str, command: str, tmp_path: Path
) -> None:
    _assert_blocks_proto_push(command, _repo(tmp_path, current))


_FALLBACK_BLOCK = (
    "[BLOCK] proto_push_guard: proto/login is a local-only prototype branch "
    "and must not be pushed, and this command is not fully visible (git runs "
    "inside another command) so it may push it. Run /web-prototype graduate to "
    "publish a handoff branch for review instead.\n"
)


@pytest.mark.parametrize(
    "decision",
    [
        None,
        "[BLOCK] proto_push_guard: some other reason",
        _named_ref_block("handoff/login"),
        _FALLBACK_BLOCK,
    ],
    ids=["allowed", "unrelated-block", "other-branch", "not-fully-visible-fallback"],
)
def test_the_blocked_row_assertions_fail_when_the_decision_is_wrong(
    decision: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(guard, "decide", lambda *_args, **_kwargs: decision)

    with pytest.raises(AssertionError):
        _assert_blocks_proto_push("git push fork proto/login", Path("."))


def test_the_blocked_row_assertions_accept_the_named_ref_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(guard, "decide", lambda *_args, **_kwargs: _named_ref_block())

    _assert_blocks_proto_push("git push fork proto/login", Path("."))


@pytest.mark.parametrize(
    "command",
    [
        "git push -u fork issue-12",
        "git push fork protocol-fix",
        "git push fork handoff/login",
        'echo "git push fork proto/login"',
        "git status",
        "ls $(pwd)",
        "echo $(date)",
        # `push` is a word here, not the git subcommand.
        "echo push $(date)",
        "git commit --allow-empty -m push $(date)",
        'git log --grep=push "$(date)"',
        # Not parseable, and no git command in the text.
        "echo hi; ((1))",
        # A command string that runs no git push.
        "watch ls",
        "fish -c 'echo hi'",
        "git submodule foreach 'echo hi'",
        "find . -exec ls {} \\;",
        "echo digit",
        # `-e`/`-c` on a command that only prints its arguments.
        'echo -e "git push fork proto/login"',
        "printf -c 'git push fork proto/login'",
        # `git` and `push` as parts of other words, in a command the parser rejects.
        "echo digit; ((1))",
        "for ((i=0;i<3;i++)); do cat .gitignore; done",
        # Commands that only print or look up the words `git push`.
        "echo git push",
        "man git-push",
        "grep -rn git-push docs/",
        "rg 'git push' docs/",
        "which git-push",
        # A shell or interpreter script that names no git push, or a script file.
        "bash <<'EOF'\nls\nEOF",
        "python3 - <<EOF\nprint(1)\nEOF",
        "bash ./deploy.sh",
        "bash -euo pipefail ./deploy.sh",
        # A long run of sudo options must not make the redirect scan backtrack
        # exponentially (this row hangs the suite if it does).
        "sudo " + "-u " * 40 + "ls",
        "echo x | xargs git status",
        # Segments with no command word run nothing.
        "> out.log",
        "i=$((i+1))",
        "PATH=/opt/bin:$PATH",
        # `-C` is a directory and `-e`/`-x` name an expression or a flag here,
        # and `git_push` inside a file name is not the words `git push`.
        "git -C ../wt commit -m 'docs: git push guard'",
        "python3 -m pytest -x tests/test_git_push_args.py",
        "sed -i -e 's/git push/git pull/' README.md",
        # For git, `-c` sets config: the message is not a command string.
        "git -c user.name=t commit -m 'docs: git push guard'",
        # `rg` and `man` without an option that runs a program.
        "rg --pretty 'git push' docs/",
    ],
)
def test_other_commands_pass(command: str, tmp_path: Path) -> None:
    repo = _repo(tmp_path, "issue-12")

    assert guard.decide(command, str(repo)) is None


@pytest.mark.parametrize(
    "command",
    [
        "git -c remote.fork.mirror=false push fork feature/x",
        "git -c alias.push=status push fork feature/x",
        "git push --no-verify fork feature/x",
        "git push --recurse-submodules=check fork feature/x",
        "git --attr-source HEAD push fork feature/x",
        "git push --repo=fork origin feature/x",
        "GIT push fork feature/x",
        "=git push fork feature/x",
        "git-push fork feature/x",
        "git.exe push fork feature/x",
        "git push -fo ci.skip fork feature/x",
        "git push -ofoo fork feature/x",
    ],
)
def test_a_push_of_another_branch_passes_however_the_command_is_spelled(
    command: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, "feature/x")

    assert guard.decide(command, str(repo)) is None


def test_a_bulk_push_passes_when_no_prototype_branch_exists(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "issue-12", with_proto=False)

    assert guard.decide("git push --all fork", str(repo)) is None
    assert guard.decide("git push --mirror fork", str(repo)) is None


@pytest.mark.parametrize(
    ("command", "with_proto", "branch"),
    [
        # The destination is proto/*, though no local branch is: git creates it.
        ("git push fork 'refs/heads/*:refs/heads/proto/*'", False, "proto/feature/x"),
        ("git push fork 'refs/heads/*:refs/heads/*'", True, _BRANCH),
        ("git push fork 'refs/heads/pro*:refs/heads/pro*'", True, _BRANCH),
        ("git push fork 'refs/heads/proto/*'", True, _BRANCH),
    ],
)
def test_a_glob_refspec_is_judged_by_where_it_sends_the_refs(
    command: str, with_proto: bool, branch: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, "feature/x", with_proto=with_proto)

    _assert_blocks_proto_push(command, repo, branch)


@pytest.mark.parametrize(
    "command",
    [
        "git push fork 'refs/heads/proto/*:refs/heads/handoff/*'",
        "git push fork 'refs/heads/feature/*:refs/heads/handoff/*'",
    ],
)
def test_a_glob_refspec_that_sends_a_prototype_source_elsewhere_passes(
    command: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, "feature/x")

    assert guard.decide(command, str(repo)) is None


@pytest.mark.parametrize("command", ["git push fork :", "git push fork +:"])
def test_a_matching_refspec_is_a_bulk_push(command: str, tmp_path: Path) -> None:
    repo = _repo(tmp_path, "feature/x")

    _assert_blocks_proto_push(command, repo)


def test_a_matching_refspec_passes_when_no_prototype_branch_exists(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path, "feature/x", with_proto=False)

    assert guard.decide("git push fork :", str(repo)) is None


def test_a_bare_push_fails_closed_when_the_branch_cannot_be_read(
    tmp_path: Path,
) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()

    message = guard.decide("git push", str(plain))

    assert message == _could_not_be_checked("the current branch could not be read")


_OTHER_BLOCKED_ROWS = [
    # A segment with no command word before the push must not stop the scan.
    ("feature/x", "PATH=/opt/bin:$PATH; git push fork proto/login"),
    ("feature/x", "> out.log; git push fork proto/login"),
    ("proto/login", "git push origin HEAD"),
    ("proto/login", "(cd /tmp); git push"),
    ("feature/x", "git push --delete fork proto/login"),
    ("feature/x", "git -c alias.p=push p fork proto/login"),
    ("feature/x", "git push origin 'refs/heads/*:refs/heads/*'"),
    ("feature/x", "git push --force-with-lease=proto/login origin proto/login"),
    ("feature/x", "git --no-pager push fork proto/login"),
    ("feature/x", "/usr/bin/git push fork proto/login"),
    ("feature/x", "git push fork heads/proto/login"),
    ("feature/x", "git -c push.default=matching push"),
    ("feature/x", "git -c remote.fork.push=refs/heads/*:refs/heads/* push fork"),
    # An empty destination keeps the source name.
    ("proto/login", "git push origin HEAD:"),
    ("proto/login", "git push origin @:"),
    ("proto/login", "git push origin +HEAD:"),
    ("feature/x", "git push origin proto/login:"),
    # git does not expand an alias that shadows a builtin.
    ("feature/x", "git -c alias.push=status push fork proto/login"),
    # Options that take a value.
    ("proto/login", "git push --recurse-submodules on-demand origin"),
    ("feature/x", "git --attr-source HEAD push fork proto/login"),
    # A positional repository takes precedence over --repo.
    ("proto/login", "git push --repo=fork origin"),
    ("proto/login", "git push --repo fork origin"),
    # Config that makes the push a mirror push.
    ("feature/x", "git -c remote.fork.mirror=true push fork"),
    ("feature/x", "git --config-env=remote.fork.mirror=MIRROR push fork"),
    # Abbreviated long options.
    ("feature/x", "git push --mirr fork"),
    ("feature/x", "git push --al fork"),
    ("feature/x", "git push --bra fork"),
    ("proto/login", "git push --recurse on-demand origin"),
    ("feature/x", "git push --frobnicate fork"),
    # A command word that is not spelled `git`.
    ("feature/x", "GIT push fork proto/login"),
    ("feature/x", "git-push fork proto/login"),
    # zsh runs `=git` as the git on PATH.
    ("feature/x", "=git push fork proto/login"),
    ("feature/x", "=GIT.EXE push fork proto/login"),
    ("feature/x", "/usr/lib/git-core/git-push fork proto/login"),
    ("proto/login", "GIT push"),
    ("feature/x", "git.exe push fork proto/login"),
    ("feature/x", "GIT.EXE push fork proto/login"),
    ("feature/x", "/usr/bin/git.exe push fork proto/login"),
    ("feature/x", "git-push.exe fork proto/login"),
    # A git that a wrapper runs, however the wrapper is spelled.
    ("feature/x", "xcrun git push fork proto/login"),
    ("feature/x", "uv run git push fork proto/login"),
    ("feature/x", "sudo xcrun git push fork proto/login"),
    ("feature/x", "FOO=1 xcrun git push fork proto/login"),
    ("feature/x", "env xcrun git push fork proto/login"),
    ("feature/x", "xcrun GIT.EXE push fork proto/login"),
    ("feature/x", "xcrun git-push fork proto/login"),
    ("proto/login", "xcrun git push"),
    ("proto/login", "sudo xcrun git push"),
    # A short-option cluster that ends in `-o` takes the next word as its value.
    ("proto/login", "git push -fo ci.skip origin"),
    ("proto/login", "git push -uo ci.skip origin"),
]


@pytest.mark.parametrize(("current", "command"), _OTHER_BLOCKED_ROWS)
def test_other_ways_to_name_a_prototype_ref_are_blocked(
    current: str, command: str, tmp_path: Path
) -> None:
    _assert_blocks_proto_push(command, _repo(tmp_path, current))


def _could_not_be_checked(why: str) -> str:
    # Literal on purpose: the hook's own message builder is not the oracle.
    return (
        f"[BLOCK] proto_push_guard: the branch could not be checked ({why}), so "
        "this push is blocked in case it sends a local-only prototype branch. "
        "Name the branch to push, or run it where the current branch can be "
        "read.\n"
    )


_UNSEEN_ALIAS = "a git alias runs a command the scan cannot see"
_UNSEEN_ALIAS_CHAIN = "a git alias chain is too deep to follow"
_UNSEEN_UPSTREAM = "the upstream a bare push follows is set in this command"
_UNPARSEABLE_ARITHMETIC = "the command could not be parsed: arithmetic command ((...))"
_DESTINATION_EXPANSION = "a refspec destination is built by an expansion"

# (command, why): blocked because the guard cannot tell, with that exact reason.
_FAIL_CLOSED_ROWS = [
    # A command the parser cannot read that names git and a prototype branch,
    # however it is quoted: it may create the branch on the remote.
    ("git pu''sh fork proto/login; ((1))", _UNPARSEABLE_ARITHMETIC),
    ("GIT push fork proto/login; ((1))", _UNPARSEABLE_ARITHMETIC),
    ("g''it push fork proto/login; ((1))", _UNPARSEABLE_ARITHMETIC),
    ("git push fork HEAD:proto/login; ((1))", _UNPARSEABLE_ARITHMETIC),
    ("P=pro; git push fork HEAD:${P}to/x; ((1))", _UNPARSEABLE_ARITHMETIC),
    ("$GIT push fork proto/login; ((1))", _UNPARSEABLE_ARITHMETIC),
    # A refspec destination that braces build.
    ('git push fork "main:{proto,x}/login"', _DESTINATION_EXPANSION),
    ("git push fork main:proto/{login,x}", _DESTINATION_EXPANSION),
    ("git push fork main:proto/{1..3}", _DESTINATION_EXPANSION),
    # An alias that starts with an option changes the git invocation itself.
    ("git -c 'alias.p=-C ../repo-proto-login push' p", _UNSEEN_ALIAS),
    ("xcrun git -c alias.p='!true' p", _UNSEEN_ALIAS),
    # An upstream set on the command line is not the one the scan reads.
    (
        (
            "git -c push.default=upstream "
            "-c branch.feature/x.merge=refs/heads/proto/login push fork"
        ),
        _UNSEEN_UPSTREAM,
    ),
    (
        "git -c push.default=upstream --config-env=branch.feature/x.merge=V push fork",
        _UNSEEN_UPSTREAM,
    ),
    ("git -c alias.a=b -c alias.b=a a fork proto/login", _UNSEEN_ALIAS_CHAIN),
    ("git -c alias.p='!true' p", _UNSEEN_ALIAS),
    ("git -c alias.p='!true' p fork feature/x", _UNSEEN_ALIAS),
    ('git -C "$X" push', "the current branch could not be read"),
    ('P=proto; git push fork "main:$P/x"', _DESTINATION_EXPANSION),
]


@pytest.mark.parametrize(("command", "why"), _FAIL_CLOSED_ROWS)
def test_a_push_the_guard_cannot_judge_is_blocked_with_the_reason(
    command: str, why: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, "feature/x", with_proto=False)

    assert guard.decide(command, str(repo)) == _could_not_be_checked(why)


def test_a_bulk_push_outside_a_repository_fails_closed(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()

    message = guard.decide("git push --all fork", str(plain))

    assert message == _could_not_be_checked(
        "the local prototype branches could not be listed"
    )


def test_a_reflog_name_that_does_not_resolve_fails_closed(tmp_path: Path) -> None:
    other = _other_repo(tmp_path)

    message = guard.decide("git push fork @{-1}", str(other))

    assert message == _could_not_be_checked("@{-1} could not be resolved")


def test_a_glob_refspec_passes_when_it_sends_nothing_to_a_prototype_branch(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path, "feature/x", with_proto=False)

    assert guard.decide("git push fork 'refs/heads/*:refs/heads/*'", str(repo)) is None


def _not_fully_visible(why: str) -> str:
    # Literal on purpose: the hook's own message builder is not the oracle.
    return (
        "[BLOCK] proto_push_guard: proto/login is a local-only prototype branch "
        f"and must not be pushed, and this command is not fully visible ({why}) "
        "so it may push it. Run /web-prototype graduate to publish a handoff "
        "branch for review instead.\n"
    )


_GIT_RUNS_INSIDE = "git runs inside another command"
_CONFIG_SET = "git configuration is set in this command"
_REFSPEC_GLOB = "a refspec word holds a shell glob"
_UNREADABLE_COMMAND_WORD = "the command word is an expansion or glob"
_UNREADABLE_SCRIPT = "the script is built from an expansion or glob"
_COMMAND_STRING = "a command string runs git inside another command"
_XARGS = "xargs changes what runs or adds arguments"
_ASSIGNMENT_PREFIX = "an environment assignment prefix can change what runs"
_EXPANDED_ARGUMENT = "an argument uses an expansion"
_SHELL_STDIN = "a shell runs a script file or stdin"
_STDIN_SCRIPT = "a script is read from stdin"

# (command, why): a push the scan cannot read, with a prototype branch present.
_NOT_FULLY_VISIBLE_ROWS = [
    ("xcrun git push fork feature/x", _GIT_RUNS_INSIDE),
    ("xcrun GIT -C . push fork feature/x", _GIT_RUNS_INSIDE),
    ("uv run git push fork feature/x", _GIT_RUNS_INSIDE),
    ("sudo xcrun git push fork feature/x", _GIT_RUNS_INSIDE),
    ("FOO=1 xcrun git push fork feature/x", _GIT_RUNS_INSIDE),
    ("env xcrun git push fork feature/x", _GIT_RUNS_INSIDE),
    # A command string another command runs, with git in it.
    ("env -S 'git push fork feature/x'", "env -S runs a command string"),
    (
        "flock /tmp/l -c 'git push fork feature/x'",
        "flock FILE -c runs a command string",
    ),
    (
        "watch 'git push fork feature/x'",
        "watch runs its arguments as a shell command string",
    ),
    ("fish -c 'git push fork feature/x'", "fish options are not parsed"),
    (
        "bash --rcfile=x -c 'git push fork feature/x'",
        "a shell runs a script file or stdin",
    ),
    (
        "git submodule foreach 'git push fork feature/x'",
        _COMMAND_STRING,
    ),
    ("find . -exec sh -c 'git push fork feature/x' \\;", _COMMAND_STRING),
    # A command string attached to its option, or given by another option.
    ('git rebase --exec="git push fork feature/x" main', _COMMAND_STRING),
    ("git rebase -x'git push fork feature/x' main", _COMMAND_STRING),
    ("git rebase -x 'git push fork feature/x' main", _COMMAND_STRING),
    (
        "node -e \"require('child_process').execSync('git push fork feature/x')\"",
        _COMMAND_STRING,
    ),
    ("node --eval 'run(\"git push fork feature/x\")'", _COMMAND_STRING),
    ("perl -e 'system(\"git push fork feature/x\")'", _COMMAND_STRING),
    ("perl -E 'system(\"git push fork feature/x\")'", _COMMAND_STRING),
    ("ruby -e 'system(\"git push fork feature/x\")'", _COMMAND_STRING),
    ("osascript -e 'do shell script \"git push fork feature/x\"'", _COMMAND_STRING),
    ("pwsh -Command 'git push fork feature/x'", _COMMAND_STRING),
    ("tool --command='git push fork feature/x'", _COMMAND_STRING),
    # Config set in the same command that can change what a push sends.
    ("git remote add --mirror=push fork2 /x && git push fork2", _CONFIG_SET),
    ("git config alias.q push; git push fork feature/x", _CONFIG_SET),
    ("git config remote.pushDefault fork && git push", _CONFIG_SET),
    (
        (
            "git config branch.feature/x.merge refs/heads/proto/login "
            "&& git -c push.default=upstream push fork"
        ),
        _CONFIG_SET,
    ),
    ("export GIT_CONFIG_GLOBAL=/dev/null; git push fork feature/x", _CONFIG_SET),
    ("export GIT_CONFIG_SYSTEM=/dev/null; git push fork feature/x", _CONFIG_SET),
    ("export GIT_CONFIG=/dev/null; git push fork feature/x", _CONFIG_SET),
    ("export GIT_CONFIG_COUNT=0; git push fork feature/x", _CONFIG_SET),
    ("export GIT_CONFIG_PARAMETERS=\"'x.y=z'\"; git push fork feature/x", _CONFIG_SET),
    (
        "git config remote.fork.push 'refs/heads/*:refs/heads/*' && git push fork",
        _CONFIG_SET,
    ),
    ("git config remote.fork.mirror true && git push fork", _CONFIG_SET),
    ("git config --local push.default matching; git push", _CONFIG_SET),
    # An unknown subcommand after config set in the same command, found in
    # assignment words however quoted: it may be an alias for a push.
    ("git config alias.p push && git p fork proto/login", _CONFIG_SET),
    ("GIT.EXE config alias.p push && git p fork proto/login", _CONFIG_SET),
    (
        (
            "GIT_CONF''IG_COUNT=1 GIT_CONFIG_KEY_0=al''ias.p GIT_CONFIG_VALUE_0=push "
            "git p fork proto/login"
        ),
        _CONFIG_SET,
    ),
    (
        (
            "export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=alias.p GIT_CONFIG_VALUE_0=push; "
            "xcrun git p fork proto/login"
        ),
        _CONFIG_SET,
    ),
    (
        (
            'bash -c "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=alias.p '
            'GIT_CONFIG_VALUE_0=push git p fork proto/login"'
        ),
        _CONFIG_SET,
    ),
    (
        (
            "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=alias.p GIT_CONFIG_VALUE_0=push "
            "git p fork proto/login"
        ),
        _CONFIG_SET,
    ),
    (
        "env GIT_CONFIG_PARAMETERS=\"'alias.p=push'\" git p fork proto/login",
        _CONFIG_SET,
    ),
    # Config included from a file the scan cannot read.
    ("git -c include.path=x.cfg frobnicate fork", _CONFIG_SET),
    ("git -c include.path=x.cfg push fork feature/x", _CONFIG_SET),
    ("git -c includeIf.gitdir:/x/.path=y push fork feature/x", _CONFIG_SET),
    ("git --config-env=include.path=V push fork feature/x", _CONFIG_SET),
    # An upstream set in the same command.
    ("git branch -u fork/x; git push fork feature/x", _CONFIG_SET),
    ("git branch --set-upstream-to=fork/x; git push fork feature/x", _CONFIG_SET),
    ("git branch --track y fork/x; git push fork feature/x", _CONFIG_SET),
    ("git checkout -b y --track fork/x; git push fork feature/x", _CONFIG_SET),
    ("git checkout -t fork/x; git push fork feature/x", _CONFIG_SET),
    ("git switch --track fork/x; git push fork feature/x", _CONFIG_SET),
    ("git push fork prot?/login", _REFSPEC_GLOB),
    ("git push fork 'prot[o]/login'", _REFSPEC_GLOB),
    ('bash -c "$CMD"', _UNREADABLE_SCRIPT),
    ("$GIT push fork feature/x", _UNREADABLE_COMMAND_WORD),
    ("$(echo git) push fork proto/login", _UNREADABLE_COMMAND_WORD),
    ("echo proto/login | xargs git push fork", _XARGS),
    # A script fed to a shell or interpreter on stdin.
    ("bash <<'EOF'\ngit push fork feature/x\nEOF", _SHELL_STDIN),
    ("bash -s -- arg <<EOF\ngit push fork feature/x\nEOF", _SHELL_STDIN),
    # A shell option's value is not a script operand.
    ("bash -euo pipefail <<'EOF'\ngit push fork feature/x\nEOF", _SHELL_STDIN),
    ("bash -o errexit <<'EOF'\ngit push fork feature/x\nEOF", _SHELL_STDIN),
    ("echo 'git push fork feature/x' | sh", _SHELL_STDIN),
    (
        'python3 - <<EOF\nimport os\nos.system("git push fork feature/x")\nEOF',
        _STDIN_SCRIPT,
    ),
    ("echo 'git push fork feature/x' | python3 -", _STDIN_SCRIPT),
    ("echo 'git push fork feature/x' | node", _STDIN_SCRIPT),
    # A git subcommand the scan cannot read.
    ("xargs git", _XARGS),
    ("echo x | xargs -I{} git {} fork feature/x", _XARGS),
    ("git $CMD fork feature/x", _EXPANDED_ARGUMENT),
    ('function g { git "$@"; }; g push fork feature/x', _EXPANDED_ARGUMENT),
    # A command the parser cannot read that names git: only a prototype branch
    # that exists can be sent.
    ("git status; ((1))", _UNPARSEABLE_ARITHMETIC),
    ("for f in $(git ls-files); do ((n++)); done", _UNPARSEABLE_ARITHMETIC),
    # A print-or-look-up command given an option that runs a program.
    ("man -P 'git push fork feature/x' ls", _COMMAND_STRING),
    ("man --pager='git push fork feature/x' ls", _COMMAND_STRING),
    ("man -aP 'git push fork feature/x' ls", _COMMAND_STRING),
    ("rg --pre git x push", _COMMAND_STRING),
    # A script read from stdin by its path.
    ("bash /dev/stdin <<EOF\ngit push fork feature/x\nEOF", _SHELL_STDIN),
    (
        'python3 /dev/stdin <<EOF\nimport os\nos.system("git push fork x")\nEOF',
        _STDIN_SCRIPT,
    ),
    # Arithmetic on an expanded value runs a command hidden in a subscript.
    ("declare -i n=$y", _EXPANDED_ARGUMENT),
    ("typeset -ia n=$y", _EXPANDED_ARGUMENT),
    ("let n=$y", _EXPANDED_ARGUMENT),
    # A push that names no prototype ref, but whose command has parts the scan
    # cannot read.
    ("FOO=1 git push fork feature/x", _ASSIGNMENT_PREFIX),
    ('git push fork "$BR"', _EXPANDED_ARGUMENT),
]


@pytest.mark.parametrize(("command", "why"), _NOT_FULLY_VISIBLE_ROWS)
def test_a_push_the_scan_cannot_read_is_blocked_when_a_prototype_branch_exists(
    command: str, why: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, "feature/x")

    assert guard.decide(command, str(repo)) == _not_fully_visible(why)


@pytest.mark.parametrize(
    "command", [command for command, _why in _NOT_FULLY_VISIBLE_ROWS]
)
def test_a_push_the_scan_cannot_read_passes_when_no_prototype_branch_exists(
    command: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, "feature/x", with_proto=False)

    assert guard.decide(command, str(repo)) is None


def test_a_push_refspec_set_on_the_command_line_is_checked_like_a_written_one(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path, "feature/x", with_proto=False)

    message = guard.decide("git -c remote.origin.push=HEAD:proto/login push", str(repo))

    assert message == _named_ref_block()


@pytest.mark.parametrize(
    "command",
    [
        (
            "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=remote.origin.push "
            "GIT_CONFIG_VALUE_0=HEAD:proto/login git push"
        ),
        "git config remote.origin.push HEAD:proto/login && git push",
    ],
)
def test_config_that_maps_a_push_onto_a_prototype_branch_is_blocked(
    command: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, "feature/x", with_proto=False)

    assert guard.decide(command, str(repo)) == _not_fully_visible(_CONFIG_SET)


def test_config_that_maps_a_glob_onto_prototype_branches_is_blocked(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path, "feature/x", with_proto=False)
    command = "git config remote.o.push '+refs/heads/*:refs/heads/proto/*' && git push"

    message = guard.decide(command, str(repo))

    assert message == _not_fully_visible(_CONFIG_SET).replace(_BRANCH, "proto/*")


@pytest.mark.parametrize(
    "command",
    [
        "git config user.name someone && git push fork feature/x",
        "git config --get remote.fork.url; git push fork feature/x",
        # Reading push-related config sets nothing.
        "git config --get push.default && git push fork feature/x",
        "git config --get-all alias.p && git push fork feature/x",
        "git config --get-regexp '^alias[.]' && git push fork feature/x",
        "git config --list && git push fork feature/x",
        "git config -l && git push fork feature/x",
        "git config get push.default && git push fork feature/x",
        "git config list && git push fork feature/x",
        "export GIT_TRACE=1; git push fork feature/x",
        "GIT_TRACE=1 xcrun git status",
        "xcrun git status",
        "git config push.default matching",
        # A git command that is a builtin runs no alias, whatever config is set.
        "export GIT_CONFIG_GLOBAL=/dev/null; git status",
        "GIT_CONFIG_COUNT=0 git pull",
        "git config user.name x && git pull",
        # Builtins that no config can turn into a push.
        "git config alias.p push; git bisect start",
        "git config alias.p push; git gc",
        "git config alias.p push; git cherry-pick abc",
        "git -c include.path=x.cfg status",
        # Not upstream edits.
        "git checkout -b y && git push fork feature/x",
        "git branch --no-track y && git push fork feature/x",
        "git checkout -- file && git push fork feature/x",
    ],
)
def test_config_or_a_wrapper_that_cannot_change_a_push_passes(
    command: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, "feature/x")

    assert guard.decide(command, str(repo)) is None


def test_a_probe_argument_that_git_cannot_take_reads_as_unknown() -> None:
    assert guard.git_probe("a\0b", ["status"]) is None
    assert guard.git_probe(".", ["rev-parse", "a\0b"]) is None


def test_a_bare_push_to_a_repository_named_by_git_dir_fails_closed(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path, "feature/x")

    message = guard.decide("git -C . --git-dir=.git push", str(repo))

    assert message == _could_not_be_checked("the current branch could not be read")


def test_a_reflog_name_for_the_prototype_branch_is_blocked(tmp_path: Path) -> None:
    repo = _repo(tmp_path, _BRANCH)
    _git(repo, "checkout", "-q", "-b", "feature/x")

    _assert_blocks_proto_push("git push origin @{-1}", repo)


@pytest.mark.parametrize(
    ("current", "command"),
    [
        ("feature/x", "git push fork proto/login:handoff/login"),
        ("proto/login", "git push origin HEAD:refs/heads/handoff/login"),
        ("proto/login", "git push --tags"),
        ("proto/login", "git push origin --tags"),
    ],
)
def test_a_prototype_source_sent_elsewhere_and_a_tag_push_pass(
    current: str, command: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, current)

    assert guard.decide(command, str(repo)) is None


@pytest.mark.parametrize(
    "command",
    [
        "git -c alias.a=p -c alias.p=push a fork proto/login",
        "git -c alias.p=push P fork proto/login",
        "git -c alias.p='push fork' p proto/login",
    ],
)
def test_an_alias_chain_or_alias_case_still_names_the_pushed_prototype_ref(
    command: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, "feature/x")

    _assert_blocks_proto_push(command, repo)


@pytest.mark.parametrize(
    "command",
    [
        "git --config-env=alias.p=PUSH_ALIAS p fork proto/login",
        "git --config-env alias.p=PUSH_ALIAS p fork proto/login",
    ],
)
def test_an_alias_the_scan_cannot_expand_fails_closed(
    command: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, "feature/x", with_proto=False)

    message = guard.decide(command, str(repo))

    assert message == _could_not_be_checked(_UNSEEN_ALIAS)


def test_an_environment_alias_does_not_block_a_command_that_never_uses_it(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path, "feature/x", with_proto=False)

    command = "GIT_CONFIG_KEY_0=alias.p git status"

    assert guard.decide(command, str(repo)) is None


def _track(repo: Path, branch: str, upstream: str) -> None:
    _git(repo, "config", f"branch.{branch}.remote", "fork")
    _git(repo, "config", f"branch.{branch}.merge", f"refs/heads/{upstream}")


@pytest.mark.parametrize("default", ["upstream", "tracking"])
def test_an_upstream_push_to_a_prototype_branch_is_blocked(
    default: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, "feature/x")
    _track(repo, "feature/x", _BRANCH)

    _assert_blocks_proto_push(f"git -c push.default={default} push fork", repo)


def test_an_upstream_push_from_a_prototype_branch_is_blocked_by_name(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path, _BRANCH)

    _assert_blocks_proto_push("git -c push.default=upstream push fork", repo)


def test_an_upstream_push_fails_closed_when_the_current_branch_cannot_be_read(
    tmp_path: Path,
) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()

    message = guard.decide("git -c push.default=upstream push fork", str(plain))

    assert message == _could_not_be_checked("the current branch could not be read")


@pytest.mark.parametrize("tracked", [None, "handoff/x"])
def test_an_upstream_push_elsewhere_passes(tracked: str | None, tmp_path: Path) -> None:
    repo = _repo(tmp_path, "feature/x")
    if tracked is not None:
        _track(repo, "feature/x", tracked)

    assert guard.decide("git -c push.default=upstream push fork", str(repo)) is None


def _other_repo(tmp_path: Path) -> Path:
    """A repository with no prototype branch, to run the command from."""
    other = tmp_path / "other"
    other.mkdir()
    _git(other, "init", "-q", "-b", "main")
    _git(other, "commit", "-q", "--allow-empty", "-m", "initial")
    return other


def test_a_push_in_another_directory_the_scan_cannot_read_is_checked_in_that_directory(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path, "feature/x")
    other = _other_repo(tmp_path)
    command = f'git -C {repo} push fork "$BR"'

    message = guard.decide(command, str(other))

    assert message == _not_fully_visible(_EXPANDED_ARGUMENT)


@pytest.mark.parametrize(
    "command_template",
    [
        'GIT_DIR={repo}/.git git push fork "$BR"',
        'env GIT_DIR={repo}/.git git push fork "$BR"',
        'env -C {repo} git push fork "$BR"',
        'git --git-dir={repo}/.git push fork "$BR"',
    ],
)
def test_a_push_to_a_repository_the_scan_cannot_locate_fails_closed(
    command_template: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, "feature/x")
    other = _other_repo(tmp_path)
    command = command_template.format(repo=repo)

    message = guard.decide(command, str(other))

    assert message == _could_not_be_checked(
        "the local prototype branches could not be listed"
    )


@pytest.mark.parametrize(
    "command_template",
    [
        "GIT_DIR={repo}/.git git push",
        "GIT_WORK_TREE={repo} git push",
        "env -C {repo} git push",
        "env --chdir={repo} git push",
        "env -i -C {repo} git push",
        "env -C{repo} git push",
        "env -iC {repo} git push",
        "env -iC{repo} git push",
        "sudo -D {repo} git push",
        "sudo --chdir={repo} git push",
        "sudo -u root -D {repo} git push",
        "GIT_COMMON_DIR={repo}/.git git push",
    ],
)
def test_a_bare_push_that_the_environment_redirects_fails_closed(
    command_template: str, tmp_path: Path
) -> None:
    repo = _repo(tmp_path, _BRANCH)
    other = _other_repo(tmp_path)
    command = command_template.format(repo=repo)

    message = guard.decide(command, str(other))

    assert message == _could_not_be_checked("the current branch could not be read")


@pytest.mark.parametrize(
    "command",
    ["env -Crepo git push", "env -iCrepo git push", "env -u X -Crepo git push"],
)
def test_an_env_directory_attached_to_its_option_redirects_a_bare_push(
    command: str, tmp_path: Path
) -> None:
    other = _other_repo(tmp_path)

    message = guard.decide(command, str(other))

    assert message == _could_not_be_checked("the current branch could not be read")


def test_an_env_wrapper_that_changes_no_directory_does_not_redirect_a_push(
    tmp_path: Path,
) -> None:
    other = _other_repo(tmp_path)

    assert guard.decide("env GIT_TRACE=1 git -C . push", str(other)) is None


def test_a_cd_the_scan_cannot_read_fails_closed(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "feature/x")

    message = guard.decide('cd "$X" && git push', str(repo))

    assert message == _could_not_be_checked("the current branch could not be read")


_TOO_DEEP = '"$( ' * 400 + "x" + ' )"' * 400


def test_a_command_the_parser_overflows_on_fails_closed_when_it_names_git(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path, "feature/x")

    message = guard.decide(f"git push fork proto/login {_TOO_DEEP}", str(repo))

    assert message == _could_not_be_checked(
        "the command could not be parsed: the command nests too deeply"
    )


def test_a_command_the_parser_overflows_on_passes_when_it_names_no_git(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path, "feature/x")

    assert guard.decide(f"echo {_TOO_DEEP}", str(repo)) is None


def _hook_env(base: Path, project: Path) -> dict[str, str]:
    """Only PATH comes from the caller: no ambient bypass variable, git redirect
    or user config reaches the hook (the shape of `Sandbox` in hook_cases.py)."""
    home, tmp = base / "hook-home", base / "hook-tmp"
    home.mkdir(exist_ok=True)
    tmp.mkdir(exist_ok=True)
    return {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": str(home),
        "TMPDIR": str(tmp),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_CEILING_DIRECTORIES": str(base),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUTF8": "1",
        "CLAUDE_PROJECT_DIR": str(project),
    }


def test_the_hook_environment_drops_ambient_variables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEV_TEAM_GUARD_OVERRIDE", "1")
    monkeypatch.setenv("GIT_DIR", "/elsewhere")

    env = _hook_env(tmp_path, tmp_path)

    assert "DEV_TEAM_GUARD_OVERRIDE" not in env
    assert "GIT_DIR" not in env
    assert env["GIT_CEILING_DIRECTORIES"] == str(tmp_path)


def _run_hook(stdin: str, cwd: Path, base: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(_HOOK)],
        input=stdin,
        capture_output=True,
        text=True,
        cwd=cwd,
        env=_hook_env(base, cwd),
        check=False,
        timeout=_TIMEOUT_SECONDS,
    )


def _payload(command: str, cwd: Path) -> str:
    return json.dumps(
        {
            "session_id": "s",
            "cwd": str(cwd),
            "tool_name": "Bash",
            "tool_input": {"command": command},
        }
    )


@pytest.mark.parametrize("stdin", ["", "{not json"], ids=["no-payload", "not-json"])
def test_it_allows_the_call_silently_without_a_usable_payload(
    stdin: str, tmp_path: Path
) -> None:
    done = _run_hook(stdin, tmp_path, tmp_path)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_it_allows_a_call_without_a_command(tmp_path: Path) -> None:
    stdin = json.dumps({"cwd": str(tmp_path), "tool_input": {"file_path": "x"}})

    done = _run_hook(stdin, tmp_path, tmp_path)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_it_allows_an_unrelated_command_silently(tmp_path: Path) -> None:
    done = _run_hook(_payload("ls", tmp_path), tmp_path, tmp_path)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_it_blocks_with_the_reason_on_stderr_only(tmp_path: Path) -> None:
    repo = _repo(tmp_path, "feature/x")

    done = _run_hook(_payload("git push fork proto/login", repo), repo, tmp_path)

    assert done.returncode == 2
    assert done.stdout == ""
    assert done.stderr == (
        "[BLOCK] proto_push_guard: proto/login is a local-only prototype branch "
        "and must not be pushed. Run /web-prototype graduate to publish a "
        "handoff branch for review instead.\n"
    )


def test_it_blocks_a_command_it_cannot_parse_when_it_names_a_push(
    tmp_path: Path,
) -> None:
    done = _run_hook(_payload("git push 'fork", tmp_path), tmp_path, tmp_path)

    assert done.returncode == 2
    assert done.stderr == _could_not_be_checked(
        "the command could not be parsed: unbalanced single quote"
    )
