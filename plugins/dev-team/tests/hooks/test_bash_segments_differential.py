"""Differential test: bash_segments against what real bash runs.

Each corpus command runs under real bash in a sandbox: an empty temp
directory as cwd and HOME, and a PATH holding only an empty directory, so
no external command resolves. A `command_not_found_handle` loaded through
`BASH_ENV` logs the argv of every external command bash tries to run and
runs nothing. A shell it is asked to run (`bash -c ...`, `sudo sh -c ...`)
is real bash again, under the same stub, so nested scripts are logged too.

A logged argv fails the test unless the parser reports it: as a segment
whose argv ends the logged one, as an untrusted segment with the same
command name, or as any opaque or evaluated segment. A command the parser rejects as
unparseable passes, because the regulator then fails closed. An opaque
or evaluated segment excuses every command in its input: the regulator then
asks, so nothing auto-allows, but a deny rule on a hidden command can weaken
to ask.

The seed corpus is every top-level command the parser and regulator tests
feed `parse`, recorded at run time (`_parse_recorder.py`), plus a seeded
generated set. The corpus is repo-authored: the sandbox confines it, but is
not a jail for hostile input.

Not covered:

* zsh or another shell as the user's shell: only bash runs the corpus, and
  every shell the corpus names runs as bash.
* Interpreter one-liners (`python -c`, `node -e`): the parser does not read
  them, and the stub logs them as one command.
* Builtins (`echo`, `cd`, `eval`, `read`, `printf -v`): only external
  commands reach the stub, so a builtin the parser misses goes unseen.
* Path-qualified commands (`/usr/bin/git`, `./bash`): bash runs them
  without the stub, and absolute paths are moved under the sandbox, so
  they never resolve and are never logged.
* Commands the regulator tests pass to the hook in a child process
  (`_run_hook`): the recorder sees only in-process calls.
* `exec cmd`: bash never calls the stub for it, so it is never logged.
* A shell or `eval` word anywhere after a wrapper (`env x=1 rm sh`): the
  stub runs the rest as that shell, so the wrapper's own command is not
  logged.
* Wrappers neither the parser nor the stub knows (`chpst -u x cmd`): the stub
  logs them as one command, which the parser reports as one segment.
* Assignments that change lookup (`PATH=`, `LD_PRELOAD=`): PATH is read-only
  in the sandbox, so what runs after one is never compared.
"""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import json
import os
import random
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

sys.path.insert(0, str(_REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"))

import bash_segments as bs

_TESTS_DIR = Path(__file__).resolve().parent
_SEED_MODULES = ("test_bash_segments.py", "test_bash_regulator.py")
# Kept apart from the parser's own tables, so a shell or wrapper the parser
# forgets is still run, and its script still logged, by the stub.
_SHELL_CASE_PATTERN = "bash | sh | zsh | dash | ksh | mksh | ash | csh | tcsh | rbash | posh | yash | fish | oksh | loksh | pdksh"
_WRAPPER_CASE_PATTERN = "env | nice | nohup | timeout | xargs | sudo | doas | setsid | stdbuf | ionice | busybox | chrt | taskset | chroot | flock | caffeinate | unbuffer | watch | strace | ltrace | firejail"
# Commands that may run another one after their own words: the stub's
# wrappers, and `command`, which the stub's shell turns off as a builtin.
_PREFIX_COMMANDS = {*_WRAPPER_CASE_PATTERN.split(" | "), "command"}
_MIN_BASH_MAJOR_VERSION = 4  # `command_not_found_handle` arrived in bash 4.0
_SEED_RUN_TIMEOUT_SECONDS = 600
_COMMAND_TIMEOUT_SECONDS = 10
_REAP_TIMEOUT_SECONDS = 5
_CORPUS_RNG_SEED = 2553
# The parser and regulator tests parsed 454 commands when this was written.
_MIN_SEEDS = 400
# Shares of each corpus part that must reach bash: 95% of seeds and 75% of
# generated commands did when this was written. The rest are unparseable or
# unsafe to run. A parser that rejected everything would otherwise pass.
_MIN_SEED_COMPARED_SHARE = 0.9
_MIN_GENERATED_COMPARED_SHARE = 0.65
# Shares of each corpus part where bash ran at least one external command:
# 74% of seeds and 46% of generated commands did when this was
# written. A command that dies on a syntax error logs nothing and proves nothing.
_MIN_SEED_RAN_SHARE = 0.65
_MIN_GENERATED_RAN_SHARE = 0.4

# The stub. Each process that logs appends to a file of its own, named for its
# pid, so processes that log at once (pipeline stages, background jobs) never
# write to the same file. A record is its argument count, then the arguments,
# each ended by a NUL: no argument can forge or end a record early. A wrapper followed by a shell or `eval` runs the rest as real
# bash, so `sudo bash -c 'x'` logs `x`, not the wrapper. The real bash path
# is written in as `@BASH@`, never exported, so a command cannot reach it.
# PATH is read-only, and `command`, `hash`, and `enable` are off, so a
# command cannot point lookup at real programs.
_PRELUDE = f"""
PATH="$DIFF_PATH"  # a login shell's profile may have reset it
readonly PATH
enable -n command hash
enable -n enable
command_not_found_handle() {{
  local name="${{1##*/}}" i word
  case "$name" in
    {_SHELL_CASE_PATTERN}) @BASH@ --noprofile --norc "${{@:2}}"; return $? ;;
    {_WRAPPER_CASE_PATTERN})
      for ((i = 2; i <= $#; i++)); do
        word="${{!i}}"
        case "${{word##*/}}" in
          {_SHELL_CASE_PATTERN}) @BASH@ --noprofile --norc "${{@:i+1}}"; return $? ;;
          eval) @BASH@ -c 'eval "$@"' eval "${{@:i+1}}"; return $? ;;
        esac
      done ;;
  esac
  printf '%s\\0' "$#" "$@" >> "$DIFF_LOG_DIR/$BASHPID"
  return 127
}}
"""

# An absolute path bypasses PATH and the stub, so each one is moved under
# the sandbox before the command runs: `/usr/bin/git` cannot resolve, and
# `> /tmp/x` writes inside the sandbox. `/dev/null` stays.
_ABSOLUTE_PATH_RE = re.compile(r"(?<![\w.~/\\])/(?!dev/null\b)")
# What the move cannot confine: `command -p`, `hash`, `enable`, and `unset
# PATH` (bash then searches a default PATH) reach real programs; `..`
# outside a brace range and `~user` leave the sandbox; an escaped `/` or an
# octal or hex escape builds a path the move does not see; `/dev/tcp` opens
# a socket; `kill` can signal a process outside the sandbox; `$BASH`, `$0`,
# and `$_` name the real bash, which runs without the stub, and `${!v}` can
# reach any of them.
_UNSAFE_RE = re.compile(
    r"\bcommand\s+-\w*p|\bhash\b|\benable\b|\bunset\b[^;&|\n]*PATH|\bkill\b"
    r"|\$\{?(?:BASH|BASH_ARGV0|0|_)\b|\$\{!|\$\{[@*]:0"
    r"|\.\.(?![^{}\s]*\})|~\w|\\/|\\[0-7]{1,3}|\\[xuUc]|/dev/(tcp|udp)"
)


def _unsafe(command: str) -> bool:
    """True when the sandbox cannot confine `command`. Quotes, backslashes,
    and empty expansions can split a word the filter looks for: `ki''ll`."""
    unquoted = re.sub(r"\$\(\)|['\"\\$]", "", command)
    return bool(_UNSAFE_RE.search(command) or _UNSAFE_RE.search(unquoted))


def _confine(command: str, root: Path) -> str:
    return _ABSOLUTE_PATH_RE.sub(lambda m: f"{root}/", command)


def _find_bash() -> str | None:
    """A bash that has `command_not_found_handle` (4.0 or later)."""
    for candidate in (shutil.which("bash"), "/opt/homebrew/bin/bash", "/bin/bash"):
        if not candidate or not os.path.exists(candidate):
            continue
        out = subprocess.run(
            [candidate, "-c", "echo ${BASH_VERSINFO[0]}"],
            capture_output=True,
            text=True,
            check=False,
        )
        version = out.stdout.strip()
        if version.isdigit() and int(version) >= _MIN_BASH_MAJOR_VERSION:
            return candidate
    return None


_BASH_PATH = _find_bash()
if _BASH_PATH is None and not os.environ.get("CI"):
    pytest.skip(
        f"needs bash {_MIN_BASH_MAJOR_VERSION} or later", allow_module_level=True
    )


@functools.cache
def _seed_commands() -> tuple[str, ...]:
    """Every top-level command the parser and regulator tests parse.

    Runs those tests in a child pytest with `_parse_recorder` loaded, so a
    bypass input added to them joins this corpus however it is built.
    """
    fd, name = tempfile.mkstemp(prefix="parse-record-", suffix=".jsonl")
    os.close(fd)
    record = Path(name)
    try:
        child = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "_parse_recorder",
                "-p",
                "no:cacheprovider",
                *(str(_TESTS_DIR / m) for m in _SEED_MODULES),
            ],
            cwd=_REPO_ROOT,
            env={
                **os.environ,
                "PARSE_RECORD": str(record),
                "PYTHONPATH": os.pathsep.join(
                    [str(_TESTS_DIR), str(_TESTS_DIR.parent)]
                ),
            },
            capture_output=True,
            text=True,
            timeout=_SEED_RUN_TIMEOUT_SECONDS,
            check=False,
        )
        lines = record.read_text(encoding="utf-8").splitlines()
    finally:
        record.unlink(missing_ok=True)
    # 0: the tests passed; 1: some failed, which their own run reports. Any
    # other code means collection or the run broke, and the record is partial.
    assert child.returncode in (0, 1), child.stdout[-2000:]
    seeds = tuple(dict.fromkeys(json.loads(line) for line in lines))
    assert len(seeds) >= _MIN_SEEDS, f"only {len(seeds)} seeds were recorded"
    return seeds


# Fragments for the generated corpus: quoting, expansion, comment, heredoc,
# and grouping forms that each fooled a hand-written lexer at least once.
_FRAGMENTS = [
    "echo",
    "x=1",
    "x=${y:- #}",
    "${y:-'}'}",
    '"${y:-"}"}"',
    "${y:-<<X }",
    "$'a\\'b'",
    "$$",
    "$$'",
    "#",
    "'#'",
    "\\#",
    "{r..r}m",
    "{a,b}",
    "$((1+2))",
    "$((x))",
    "<<<x",
    "2>&1",
    "$(true)",
    "`true`",
    "!",
    "{",
    "}",
    "if",
    "then",
    "fi",
    "eval",
    "bash -c",
    "'",
    '"',
    "(",
    ")",
    ";",
    "|",
    "&&",
    "\n",
    "<<X\n",
    "X\n",
    "\\\n",
    "time",
    "env",
    "coproc",
    "trap",
]
_PAYLOADS = ["rm -rf q", "git push", "'rm' q"]
_JOINTS = [" ", "; ", " && ", "\n", " | "]
_GENERATED_COMMAND_COUNT = 400
_MAX_FRAGMENTS_PER_COMMAND = 4


@functools.cache
def _generated_commands() -> tuple[str, ...]:
    rng = random.Random(_CORPUS_RNG_SEED)
    commands = []
    for _ in range(_GENERATED_COMMAND_COUNT):
        parts = rng.choices(_FRAGMENTS, k=rng.randint(1, _MAX_FRAGMENTS_PER_COMMAND))
        payload = rng.choice(_PAYLOADS)
        joint = rng.choice(_JOINTS)
        commands.append(" ".join(parts) + joint + payload)
    return tuple(dict.fromkeys(commands))


def _generated_only() -> tuple[str, ...]:
    """Generated commands that are not also seeds."""
    seeds = set(_seed_commands())
    return tuple(c for c in _generated_commands() if c not in seeds)


def _corpus() -> list[str]:
    return list(dict.fromkeys([*_seed_commands(), *_generated_commands()]))


# A logged argv that marks a run killed at the time limit: it can never match
# a segment, so a hanging command fails the gate instead of passing unseen.
_TIMED_OUT = ["<timed out>"]


def _run_in_bash(command: str, sandbox: Path) -> list[list[str]]:
    """Argvs of the external commands bash tries to run for `command`."""
    # Everything a command can write lives under `home`, rebuilt per command,
    # so one command's files cannot steer the next.
    home = sandbox / "home"
    work = home / "work"
    empty_path_dir = home / "empty-path"
    shutil.rmtree(home, ignore_errors=True)
    for directory in (work, empty_path_dir, home / "root"):
        directory.mkdir(parents=True)
    prelude_file = sandbox / "prelude.sh"
    prelude_file.write_text(
        _PRELUDE.replace("@BASH@", shlex.quote(_BASH_PATH)), encoding="utf-8"
    )
    # A fresh directory per command: a job that outlives its command writes
    # into a directory no later command reads.
    log_dir = Path(tempfile.mkdtemp(prefix="argv-", dir=sandbox))
    env = {
        "PATH": str(empty_path_dir),
        "DIFF_PATH": str(empty_path_dir),
        "HOME": str(home),
        "BASH_ENV": str(prelude_file),
        "DIFF_LOG_DIR": str(log_dir),
        "DIFF_CMD": command,
        "LC_ALL": "C",
    }
    # `wait` collects background jobs and coprocesses before the log is read.
    child = subprocess.Popen(
        [_BASH_PATH, "-c", 'eval "$DIFF_CMD"\nwait'],
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    timed_out = False
    try:
        try:
            child.wait(timeout=_COMMAND_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            # The shell and anything it left running, such as a `disown`ed job.
            # macOS answers PermissionError when the group holds only an exited
            # job it has not yet reaped: nothing is left to kill.
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(child.pid, signal.SIGKILL)
            # A refused group kill must not leave the shell running.
            try:
                child.wait(timeout=_REAP_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=_REAP_TIMEOUT_SECONDS)
        ran = [argv for log in sorted(log_dir.iterdir()) for argv in _read_records(log)]
    finally:
        shutil.rmtree(log_dir, ignore_errors=True)
    return [*ran, _TIMED_OUT] if timed_out else ran


def _read_records(log: Path) -> list[list[str]]:
    """The argvs in one process's log. A record cut short by the kill, which
    can only be the last, is dropped."""
    fields = log.read_bytes().decode("utf-8", "replace").split("\0")[:-1]
    records = []
    i = 0
    while i < len(fields) and fields[i].isdigit():
        count = int(fields[i])
        if i + 1 + count > len(fields):
            break
        records.append(fields[i + 1 : i + 1 + count])
        i += 1 + count
    return records


# Every bash reserved word, apart from the parser's own smaller table. Out of
# command position (`2>&1 if x`) bash runs one as a program name; no such
# program exists, so the parser may drop it.
_BASH_RESERVED_WORDS = {
    "!",
    "{",
    "}",
    "if",
    "then",
    "elif",
    "else",
    "fi",
    "do",
    "while",
    "until",
    "done",
    "case",
    "esac",
    "for",
    "select",
    "function",
    "coproc",
}


def _parser_accounts_for(
    segments: list[bs.Segment], argv: list[str], home: str
) -> bool:
    """True when the parser's segments account for a logged argv."""
    if argv is _TIMED_OUT:
        return False
    # A reserved word logged first is the program bash ran; nothing it names runs.
    if argv[0] in _BASH_RESERVED_WORDS or any(
        s.opaque_reason or s.evaluated_reason for s in segments
    ):
        return True
    names = {os.path.basename(word) for word in argv}
    for segment in segments:
        if not segment.argv:
            continue
        if segment.untrusted_reason and segment.cmd in names:
            return True
        # bash expands a leading `~`; the parser keeps it as written.
        expanded = [re.sub(r"^~(?=/|$)", home, word) for word in segment.argv]
        # The argv itself, or a wrapper's argv that ends with it.
        prefix = argv[: -len(expanded)]
        is_wrapper_prefix = (
            not prefix or os.path.basename(prefix[0]) in _PREFIX_COMMANDS
        )
        if argv[-len(expanded) :] == expanded and is_wrapper_prefix:
            return True
    return False


@dataclasses.dataclass
class _Comparison:
    unaccounted: list[list[str]]  # logged argvs the parser misses
    ran: int  # how many external commands bash tried to run


def _compare(command: str, sandbox: Path) -> _Comparison | None:
    """Run one command and compare, or None when nothing was compared: the
    command is unsafe to run, or the parser rejects it."""
    if _unsafe(command):
        return None
    command = _confine(command, sandbox / "home" / "root")
    try:
        segments = bs.parse(command)
    except bs.Unparseable:
        return None
    home = str(sandbox / "home")
    ran_argvs = _run_in_bash(command, sandbox)
    return _Comparison(
        [a for a in ran_argvs if not _parser_accounts_for(segments, a, home)],
        len(ran_argvs),
    )


@dataclasses.dataclass
class _CorpusResult:
    unaccounted_by_command: dict[str, list[list[str]]]
    compared: int  # commands the parser accepted and bash ran
    ran: int  # compared commands that ran at least one external command


def _compare_all(commands, sandbox: Path) -> _CorpusResult:
    result = _CorpusResult({}, 0, 0)
    for command in commands:
        comparison = _compare(command, sandbox)
        if comparison is None:
            continue
        result.compared += 1
        result.ran += comparison.ran > 0
        if comparison.unaccounted:
            result.unaccounted_by_command[command] = comparison.unaccounted
    return result


@pytest.fixture(scope="module")
def sandbox(tmp_path_factory) -> Path:
    if _BASH_PATH is None:
        pytest.fail(f"CI needs bash {_MIN_BASH_MAJOR_VERSION} or later for this test")
    return tmp_path_factory.mktemp("bash-differential")


_BUILT_SEEDS = [
    # An f-string, a module-level case table, and a local variable: each
    # input a static harvest of string literals would miss.
    "PATH=/x; ls",
    "git branch --list",
    "git commit -m \"$(cat <<'EOF'\nfix: a; rm -rf /\nEOF\n)\"",
    "echo " + "$(echo " * 8 + "ls" + ")" * 8,
]


_ANSI_C_BYPASS = "echo $'\\'' ; git push #'"
_PARAMETER_BYPASS = "x=${y:- #}; rm -rf q"


def test_corpus_holds_seeds_however_the_tests_build_them():
    missing = {*_BUILT_SEEDS, _ANSI_C_BYPASS, _PARAMETER_BYPASS} - set(_corpus())
    assert not missing, missing


def test_stub_logs_what_bash_runs(sandbox):
    # One file per logging process, so the order the commands ran in is lost.
    assert sorted(
        _run_in_bash("git push; sudo bash -c 'rm q'; flock f sh -c 'id'", sandbox)
    ) == [
        ["git", "push"],
        ["id"],
        ["rm", "q"],
    ]


@pytest.mark.parametrize(
    "arg",
    ["\n".join(["x" * 50] * 100), "a\x1e"],
    ids=["newline-bearing", "ending-in-the-old-record-separator"],
)
def test_concurrent_commands_are_each_logged_whole(sandbox, arg):
    """Pipeline stages and background jobs log from separate processes. Each
    argv must come back whole: a record split across writes interleaves with
    another's, and an argument that looks like a record boundary cannot end
    one early."""
    runs = 30
    quoted = shlex.quote(arg)
    ran = _run_in_bash(
        f"for i in {{1..{runs}}}; do aa {quoted} | bb {quoted} & done", sandbox
    )
    assert sorted(ran) == [["aa", arg]] * runs + [["bb", arg]] * runs


def test_a_refused_group_kill_is_not_an_error(sandbox, monkeypatch):
    """macOS refuses to signal a group that holds an exited job it has not yet
    reaped: the clean-up kill must tolerate that."""

    def refuse(pgid, sig):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(os, "killpg", refuse)
    assert _run_in_bash(": ", sandbox) == []


def test_a_refused_group_kill_cannot_hang_the_run(sandbox, monkeypatch):
    def refuse(pgid, sig):
        raise PermissionError(1, "Operation not permitted")

    def give_up(signum, frame):
        raise AssertionError("the run hung after the group kill was refused")

    monkeypatch.setattr(os, "killpg", refuse)
    monkeypatch.setattr(sys.modules[__name__], "_COMMAND_TIMEOUT_SECONDS", 1)
    monkeypatch.setattr(sys.modules[__name__], "_REAP_TIMEOUT_SECONDS", 1)
    previous = signal.signal(signal.SIGALRM, give_up)
    signal.alarm(15)
    try:
        assert _run_in_bash("while :; do :; done", sandbox) == [_TIMED_OUT]
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def test_a_reintroduced_bypass_fails_the_comparison(sandbox, monkeypatch):
    """The gate can fail. Before the fix, `$'...'` read as `$` and a plain
    single-quoted string, so `\\'` ended it and hid the `git push`."""
    assert _compare(_ANSI_C_BYPASS, sandbox).unaccounted == []
    monkeypatch.setattr(bs, "_dollar_quote", lambda command, i: None)
    assert _compare(_ANSI_C_BYPASS, sandbox).unaccounted == [["git", "push"]]


def test_a_timeout_fails_even_beside_an_opaque_segment(sandbox, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "_COMMAND_TIMEOUT_SECONDS", 1)
    comparison = _compare("source x; while :; do :; done", sandbox)
    assert comparison.unaccounted == [_TIMED_OUT]


@pytest.mark.parametrize(
    "command",
    [
        "command -p ls",
        "hash -p /bin/ls ls",
        "unset PATH; ls",
        "ls ~root",
        "kill -9 1",
        "cat < /dev/tcp/h/1",
        "cd ..; ls",
        "ls \\/etc",
        "enable -n echo",
        "$BASH -c id",
        "${BASH} -c id",
        "$0 -c id",
        "$_ -c id",
        "v=BASH; ${!v} -c id",
        "${@:0:1} -c id",
        "$BASH_ARGV0 -c id",
        "ki$''ll -9 -1",
        "ki$()ll -9 -1",
    ],
)
def test_commands_the_sandbox_cannot_confine_are_not_run(command):
    assert _unsafe(command)


@pytest.mark.parametrize("command", ["git branch --list", "echo {a..c}", "ls -l"])
def test_ordinary_commands_are_run(command):
    assert not _unsafe(command)


def test_absolute_paths_are_moved_into_the_sandbox(sandbox):
    root = sandbox / "home" / "root"
    name = f"bash-differential-{uuid.uuid4().hex}"
    assert _compare(f"echo x > /{name}", sandbox) is not None
    assert not Path("/", name).exists()
    assert (root / name).exists()
    assert _run_in_bash(f"{_confine('/bin/echo hi', root)}", sandbox) == []


def test_parser_reports_every_command_bash_runs(sandbox):
    seeds, generated = _seed_commands(), _generated_only()
    seed_result = _compare_all(seeds, sandbox)
    generated_result = _compare_all(generated, sandbox)
    misses = {
        **seed_result.unaccounted_by_command,
        **generated_result.unaccounted_by_command,
    }
    bash = subprocess.run(
        [_BASH_PATH, "--version"], capture_output=True, text=True, check=False
    )
    detail = "\n".join(f"{c!r}: {m}" for c, m in misses.items())
    assert not misses, f"{bash.stdout.splitlines()[0]}\n{detail}"
    for name, result, total, compared_floor, ran_floor in (
        (
            "seeds",
            seed_result,
            len(seeds),
            _MIN_SEED_COMPARED_SHARE,
            _MIN_SEED_RAN_SHARE,
        ),
        (
            "generated commands",
            generated_result,
            len(generated),
            _MIN_GENERATED_COMPARED_SHARE,
            _MIN_GENERATED_RAN_SHARE,
        ),
    ):
        assert result.compared / total >= compared_floor, (
            f"only {result.compared}/{total} {name} reached bash; floor {compared_floor}"
        )
        assert result.ran / total >= ran_floor, (
            f"only {result.ran}/{total} {name} ran a command; floor {ran_floor}"
        )
