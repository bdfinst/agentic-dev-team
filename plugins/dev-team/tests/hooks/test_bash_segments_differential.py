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
"""

from __future__ import annotations

import contextlib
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
_RECORD_END = "\x1e"
_MIN_BASH_MAJOR_VERSION = 4  # `command_not_found_handle` arrived in bash 4.0
_SEED_RUN_TIMEOUT_SECONDS = 600
_COMMAND_TIMEOUT_SECONDS = 10
_CORPUS_RNG_SEED = 2553
# The parser and regulator tests parsed 454 commands when this was written.
_MIN_SEEDS = 400
# Shares of each corpus part that must reach bash: 95% of seeds and 75% of
# generated commands did when this was written. The rest are unparseable or
# unsafe to run. A parser that rejected everything would otherwise pass.
_MIN_SEED_COMPARED_SHARE = 0.9
_MIN_GENERATED_COMPARED_SHARE = 0.65

# The stub. A wrapper followed by a shell or `eval` runs the rest as real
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
  printf '%s\\0' "$@" >> "$DIFF_LOG"
  printf '{_RECORD_END}' >> "$DIFF_LOG"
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
# a socket.
_UNSAFE_RE = re.compile(
    r"\bcommand\s+-\w*p|\bhash\b|\benable\b|\bunset\b[^;&|\n]*PATH"
    r"|\.\.(?![^{}\s]*\})|~\w|\\/|\\[0-7]{1,3}|\\[xuUc]|/dev/(tcp|udp)"
)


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
_GENERATED = 400


@functools.cache
def _generated_commands() -> tuple[str, ...]:
    rng = random.Random(_CORPUS_RNG_SEED)
    commands = []
    for _ in range(_GENERATED):
        parts = rng.choices(_FRAGMENTS, k=rng.randint(1, 4))
        payload = rng.choice(_PAYLOADS)
        joint = rng.choice([" ", "; ", " && ", "\n", " | "])
        commands.append(" ".join(parts) + joint + payload)
    return tuple(dict.fromkeys(commands))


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
    log = sandbox / "argv.log"
    log.write_bytes(b"")
    env = {
        "PATH": str(empty_path_dir),
        "DIFF_PATH": str(empty_path_dir),
        "HOME": str(home),
        "BASH_ENV": str(prelude_file),
        "DIFF_LOG": str(log),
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
        child.wait(timeout=_COMMAND_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        timed_out = True
    finally:
        # The shell and anything it left running, such as a `disown`ed job.
        with contextlib.suppress(ProcessLookupError):
            os.killpg(child.pid, signal.SIGKILL)
        child.wait()
    records = log.read_bytes().decode("utf-8", "replace").split(_RECORD_END)
    ran = [record.split("\0")[:-1] for record in records if record]
    return [*ran, _TIMED_OUT] if timed_out else ran


# Every bash reserved word, apart from the parser's own smaller table. Out of
# command position (`2>&1 if x`) bash runs one as a program name; no such
# program exists, so the parser may drop it.
_BASH_RESERVED_WORDS = {"!", "{", "}", "if", "then", "elif", "else", "fi", "do"} | {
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
        wrapped = not prefix or os.path.basename(prefix[0]) in _PREFIX_COMMANDS
        if argv[-len(expanded) :] == expanded and wrapped:
            return True
    return False


def _missed(command: str, sandbox: Path) -> list[list[str]] | None:
    """Logged argvs the parser misses, or None when nothing was compared:
    the command is unsafe to run, or the parser rejects it."""
    if _UNSAFE_RE.search(command):
        return None
    command = _confine(command, sandbox / "home" / "root")
    try:
        segments = bs.parse(command)
    except bs.Unparseable:
        return None
    home = str(sandbox / "home")
    ran_argvs = _run_in_bash(command, sandbox)
    return [a for a in ran_argvs if not _parser_accounts_for(segments, a, home)]


def _misses(commands, sandbox: Path) -> tuple[dict[str, list[list[str]]], int]:
    """(misses by command, how many of `commands` were compared)."""
    misses, compared = {}, 0
    for command in commands:
        missed = _missed(command, sandbox)
        compared += missed is not None
        if missed:
            misses[command] = missed
    return misses, compared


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
    assert _run_in_bash(
        "git push; sudo bash -c 'rm q'; flock f sh -c 'id'", sandbox
    ) == [
        ["git", "push"],
        ["rm", "q"],
        ["id"],
    ]


def test_a_reintroduced_bypass_fails_the_corpus(sandbox, monkeypatch):
    """The gate can fail. Before the fix, `$'...'` read as `$` and a plain
    single-quoted string, so `\\'` ended it and hid the `git push`."""
    monkeypatch.setattr(bs, "_dollar_quote", lambda command, i: None)
    misses, _ = _misses(_seed_commands(), sandbox)
    assert misses.get(_ANSI_C_BYPASS) == [["git", "push"]]


def test_parser_reports_every_command_bash_runs(sandbox):
    seed_misses, seeds_compared = _misses(_seed_commands(), sandbox)
    generated_misses, generated_compared = _misses(
        [c for c in _generated_commands() if c not in set(_seed_commands())], sandbox
    )
    misses = {**seed_misses, **generated_misses}
    bash = subprocess.run(
        [_BASH_PATH, "--version"], capture_output=True, text=True, check=False
    )
    detail = "\n".join(f"{c!r}: {m}" for c, m in misses.items())
    assert not misses, f"{bash.stdout.splitlines()[0]}\n{detail}"
    seed_share = seeds_compared / len(_seed_commands())
    generated_share = generated_compared / len(_generated_commands())
    assert seed_share >= _MIN_SEED_COMPARED_SHARE, seed_share
    assert generated_share >= _MIN_GENERATED_COMPARED_SHARE, generated_share
