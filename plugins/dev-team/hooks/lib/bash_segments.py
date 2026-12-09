"""bash_segments — split a Bash command into evaluable segments.

Stdlib-only scanner (not `shlex.split`, which cannot see operators). It:

* splits on `;` `&&` `||` `|` `|&` `&` and newlines outside quotes;
* resolves single quotes, double quotes, and backslash escapes into words;
* lifts `$(...)`, backtick, and `( ... )` subshell bodies out as their own
  segments, and keeps `$((...))` arithmetic as opaque word text;
* skips heredoc bodies (they are data, not commands);
* records redirections apart from argv, resolving quoted targets;
* strips shell reserved words (`then`, `do`, `!`, `{`, ...), `coproc`, and
  wrappers (`time`, `env`, `nice`, `nohup`, `command`, `exec`, `builtin`,
  `timeout`, `xargs`, `sudo`, `doas`, `setsid`, `stdbuf`, `ionice`, `busybox`) so a
  rule sees the real command; a wrapper option it does not know makes the
  segment opaque, and `time -o FILE` counts as a redirect to FILE;
* recurses into `bash|sh|zsh|dash [-opts] -c '<script>'` and `eval`; a
  shell that reads a script file or stdin, `source`, and `.` are opaque;
* treats `$'...'` (ANSI-C quoting) as a live expansion: `\\'` does not
  end it, and its escapes are not decoded; `$$` is the PID, not `$'`;
* reads `${...}` as one word, so a blank, `#`, or `<<` inside it is text;
* sets `evaluated_reason` when a segment evaluates a variable's value as
  arithmetic (`$((x))`, `${a[x]}`, `${s:x}`, `let`, `-v`, `declare -i`,
  `RANDOM=`, a subscript given to `read` or `unset`) or as a prompt
  (`${x@P}`), in a word, redirect, or heredoc: the value can run a command,
  so a rule must not auto-allow it;
* fails closed: a segment whose real command or arguments cannot be known
  statically carries `opaque_reason` (what runs is unknown) or
  `untrusted_reason` (arguments or environment can change what runs), and a
  rule must never auto-allow either.

`parse(command)` raises `Unparseable` for an unbalanced quote, `$(`, `(`, or
backtick, so the caller can fail closed with a rewrite hint.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

_OPERATORS = ("&&", "||", "|&", ";", "|", "&")
_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\[\d+\])?\+?=")
_SUBSTITUTION_PLACEHOLDER = "$(...)"
_HEREDOC_DELIM_RE = re.compile(r"-?\s*(?:'([^']*)'|\"([^\"]*)\"|([^\s;&|<>()]+))")
# Brace expansion: a list `{a,b}` or a range, numeric or letter, stepped or not.
_DYNAMIC_WORD_RE = re.compile(r"\$|\{[^{}]*,[^{}]*\}|\{[^{}\s]*\.\.[^{}\s]*\}")
# A word whose value an expansion builds, as callers outside this module judge it.
DYNAMIC_WORD_RE = _DYNAMIC_WORD_RE
# bash evaluates arithmetic recursively: a variable or parameter named in
# `$((x))`, `$[x]`, an indexed subscript `${a[x]}`, or a substring offset
# `${s:x}` is evaluated in turn, and a value such as `a[$(cmd)]` runs `cmd`.
# Only constant text (digits, operators, `@`, `*`) is safe; anything else,
# quoted or not, counts. `${!x}` names its variable at run time. `$((...))`
# is read to its balancing `))` by `_arithmetic_evaluates_variable`.
_ARITHMETIC_CONSTANT = r"\d\s+\-*/%()<>=!&|^~?:,"
_NOT_ARITHMETIC_CONSTANT_RE = re.compile(rf"[^{_ARITHMETIC_CONSTANT}]")
_ARITHMETIC_VARIABLE_RE = re.compile(
    rf"\$\[[^\]]*[^{_ARITHMETIC_CONSTANT}\]]"
    r"|\$\{[^}]*\[(?![\d@*]*\])"
    r"|\$\{(?:\w+|[@*#?$!-])(?:\[[^\]]*\])?:(?![-=+?])(?![\s\d:-]*\})"
    r"|\$\{!"
    # A prompt expansion runs substitutions in the value: bash `${x@P}`,
    # zsh `${(e)x}`; zsh `${(P)x}` names its variable at run time.
    r"|\$\{[^}]*@P"
    r"|\$\{\([^}]*[eP]"
)
# bash's writable integer variables (`declare -p` in a bare bash 5.3): a
# value assigned to them, or to an element of them, is arithmetic.
_INTEGER_ASSIGNMENT_RE = re.compile(
    r"^(?:S?RANDOM|HISTCMD|OPTIND|BASHPID)(?:\[[^\]]*\])?\+?=(.*)", re.DOTALL
)
_DECLARE_BUILTINS = {"declare", "typeset", "local", "export", "readonly"}
# Builtins whose arguments are variable names: a subscript in one is arithmetic.
_VARIABLE_NAME_BUILTINS = _DECLARE_BUILTINS | {
    "unset",
    "read",
    "mapfile",
    "readarray",
    "getopts",
    "wait",
}
# A name argument with a subscript, or one named at run time by a live `$`.
_COMPUTED_NAME_RE = re.compile(r"\[|\$")
_EVALUATED_REASON = (
    "a variable's value is evaluated as arithmetic or a prompt, which can run a command"
)
_ARITHMETIC_TEST_OPERATORS = {"-eq", "-ne", "-lt", "-le", "-gt", "-ge"}
_SHELL_CLUSTER_RE = re.compile(r"[-+][A-Za-z]+")
_MAX_DEPTH = 8
# `$`, `{`, and glob characters that quoting or escaping makes literal are
# swapped for private characters while scanning, so the expansion and glob
# checks see only live ones.
_LITERALS = {"$": "\ue001", "{": "\ue002", "*": "\ue003", "?": "\ue004", "[": "\ue005"}
_LITERAL_DOLLAR, _LITERAL_BRACE = _LITERALS["$"], _LITERALS["{"]
# A `[` globs only when a `]` closes it in the same word; `[` alone is `test`.
_LIVE_GLOB_RE = re.compile(r"[*?]|\[[^\]]*\]")
# A compound command after `coproc NAME`.
_COMPOUND_OPENERS = {"{", "if", "while", "until", "for", "case", "select", "[["}

_RESERVED_WORDS = {"!", "{", "if", "then", "elif", "else", "while", "until", "do"}
_SHELLS = {
    "bash",
    "sh",
    "zsh",
    "dash",
    "ksh",
    "mksh",
    "ash",
    "csh",
    "tcsh",
    "rbash",
    "posh",
}
_SOURCE_COMMANDS = {"source", "."}
# Shells whose option syntax differs from bash's: their scripts stay unseen.
_UNPARSED_SHELLS = {"fish", "yash"}
# Shell options that source a file before the script runs.
_SHELL_RC_OPTIONS = ("rcfile", "init-file", "profile")
# bash long options that take no value, written with one dash or two.
_SHELL_LONG_FLAGS = {
    "login",
    "noprofile",
    "norc",
    "posix",
    "verbose",
    "noediting",
    "restricted",
    "debugger",
    "dump-strings",
    "dump-po-strings",
    "help",
    "version",
    "pretty-print",
}

# wrapper -> (flags that consume the next word, flags that take no value).
# A flag outside both sets makes the segment untrusted: the value it would
# consume is unknown, so the command word cannot be told apart from it.
_WRAPPERS = {
    "time": ({"-o", "-f", "--output", "--format"}, {"-p", "-v", "-l", "-a"}),
    "nohup": (set(), set()),
    "busybox": (set(), set()),
    "command": (set(), {"-p"}),
    "exec": ({"-a"}, {"-c", "-l"}),
    "builtin": (set(), set()),
    "nice": ({"-n"}, set()),
    "env": (
        {"-u", "-C", "-S", "-P", "--unset", "--chdir", "--split-string"},
        {"-", "-i", "-0", "-v", "--ignore-environment"},
    ),
    "timeout": (
        {"-s", "-k", "--signal", "--kill-after"},
        {"--foreground", "--preserve-status", "-v"},
    ),
    "xargs": (
        {
            "-I",
            "-n",
            "-P",
            "-d",
            "-L",
            "-s",
            "-E",
            "-a",
            "-J",
            "-R",
            "-S",
            "--arg-file",
            "--max-args",
            "--max-procs",
            "--delimiter",
            "--max-lines",
            "--max-chars",
            "--eof",
        },
        {
            "-0",
            "-r",
            "-t",
            "-p",
            "-x",
            "--null",
            "--no-run-if-empty",
            "--verbose",
            "--interactive",
            "--exit",
        },
    ),
}
_WRAPPERS.update(
    {
        "sudo": (
            {
                "-u",
                "-g",
                "-p",
                "-h",
                "-C",
                "-U",
                "-r",
                "-t",
                "-D",
                "-R",
                "-T",
                "--user",
                "--group",
                "--prompt",
                "--host",
                "--close-from",
                "--other-user",
                "--role",
                "--type",
                "--chdir",
                "--chroot",
                "--command-timeout",
            },
            {
                "-n",
                "-E",
                "-H",
                "-P",
                "-S",
                "-b",
                "-k",
                "-A",
                "-B",
                "--non-interactive",
                "--preserve-env",
                "--set-home",
                "--preserve-groups",
                "--stdin",
                "--background",
                "--reset-timestamp",
                "--askpass",
                "--bell",
            },
        ),
        "doas": ({"-u", "-C"}, {"-n"}),
        "setsid": (set(), {"-c", "-f", "-w", "--ctty", "--fork", "--wait"}),
        "stdbuf": ({"-i", "-o", "-e", "--input", "--output", "--error"}, set()),
        "ionice": (
            {"-c", "-n", "--class", "--classdata"},
            {"-t", "--ignore"},
        ),
        "flock": (
            {"-w", "-E", "--wait", "--timeout", "--conflict-exit-code"},
            {"-s", "-x", "-e", "-u", "-n", "-o", "-F", "-v"}
            | {"--shared", "--exclusive", "--unlock", "--nonblock", "--nb"}
            | {"--close", "--no-fork", "--verbose"},
        ),
        "taskset": (set(), {"-a", "-c", "--all-tasks", "--cpu-list"}),
        "caffeinate": ({"-t", "-w"}, {"-d", "-i", "-s", "-u", "-m"}),
        "chrt": (
            {"-T", "-P", "-D", "--sched-runtime", "--sched-period"}
            | {"--sched-deadline"},
            {"-a", "-b", "-d", "-e", "-f", "-i", "-o", "-r", "-R", "-v"}
            | {"--all-tasks", "--batch", "--deadline", "--ext", "--fifo"}
            | {"--idle", "--other", "--rr", "--reset-on-fork", "--verbose"},
        ),
        "unbuffer": (set(), {"-p"}),
        "chroot": ({"--userspec", "--groups"}, {"--skip-chdir"}),
        "strace": (
            {"-o", "-e", "-p", "-s", "-u", "-E", "-a", "-b", "-I", "-O", "-P", "-S"}
            | {"-X", "--output"},
            {"-f", "-ff", "-c", "-C", "-d", "-D", "-i", "-k", "-q", "-qq", "-r"}
            | {"-t", "-tt", "-ttt", "-T", "-v", "-w", "-x", "-xx", "-y", "-yy"}
            | {"-z", "-Z"},
        ),
        "ltrace": (
            {"-o", "-e", "-p", "-s", "-u", "-a", "-A", "-D", "-F", "-l", "-n"}
            | {"-w", "-x", "--output", "--where"},
            {"-b", "-c", "-C", "-f", "-i", "-r", "-S", "-t", "-tt", "-ttt", "-T"}
            | {"--demangle"},
        ),
        "watch": (set(), set()),
        "firejail": (set(), set()),
    }
)
# These change what runs, or as whom, or add arguments the rules never see.
_UNTRUSTED_WRAPPERS = {"env", "exec", "builtin", "xargs", "sudo", "doas"} | {
    "chroot",
    "firejail",
}
_SPLIT_STRING_FLAGS = ("-S", "--split-string")
# Wrappers whose output option writes a file.
_OUTPUT_FLAGS = {
    "time": ("-o", "--output"),
    "strace": ("-o", "--output"),
    "ltrace": ("-o", "--output"),
}
# Wrappers that take positional operands before the command word: a timeout
# duration, a lock file, a CPU mask, a priority, a new root.
_WRAPPER_OPERANDS = {"timeout": 1, "flock": 1, "taskset": 1, "chrt": 1, "chroot": 1}
# Options after which no plain command word follows: a command string run by
# a shell, or a running process acted on by its PID.
_NO_COMMAND_FLAGS = {
    "flock": {"-c", "--command"},
    "taskset": {"-p", "--pid"},
    "chrt": {"-p", "--pid", "-m", "--max"},
    "strace": {"-p"},
    "ltrace": {"-p"},
}
# Wrappers that join their arguments into a shell command string.
_SHELL_STRING_WRAPPERS = {"watch"}
_CHRT_PRIORITY_RE = re.compile(r"[ \t\n\v\f\r]*[+-]?[0-9]+")


class Unparseable(ValueError):
    """The command cannot be segmented safely."""


# `Segment.opaque_reason` values that callers match on.
OPAQUE_COMMAND_WORD = "the command word is an expansion or glob"
OPAQUE_BUILT_SCRIPT = "the script is built from an expansion or glob"


@dataclass
class Segment:
    argv: list[str]
    redirects: list[str] = field(default_factory=list)
    # What runs cannot be known statically: the command word is unknown, or
    # it runs a script or command string the scan cannot see.
    opaque_reason: str = ""
    untrusted_reason: str = ""  # arguments or environment can change what runs
    # The command word is known, but bash evaluates a word as arithmetic, and
    # a variable's value can then run a command. Deny rules still apply.
    evaluated_reason: str = ""

    @property
    def cmd(self) -> str:
        return os.path.basename(self.argv[0]) if self.argv else ""


def parse(
    command: str, _depth: int = 0, _in_conditional: bool = False
) -> list[Segment]:
    """All segments of `command`, nested ones included, in source order."""
    if _depth > _MAX_DEPTH:
        raise Unparseable("command nests too deeply")
    if _depth == 0 and any(private in command for private in _LITERALS.values()):
        raise Unparseable("the command holds a reserved private-use character")
    segments: list[Segment] = []
    in_conditional = _in_conditional
    for words, redirects, nested, body_evaluates in _scan(command):
        # `[[ a && -v x && b ]]` splits at `&&`: every part is conditional.
        # `[[` may follow `if`, `!`, or `time`, so any `[[` word opens one.
        # A quoted `]]` reads the same as a real one, so it closes nothing:
        # the rest of the command is checked as conditional, failing closed.
        in_conditional = in_conditional or "[[" in words
        for sub in nested:
            segments.extend(parse(sub, _depth + 1, in_conditional))
        conditional_evaluates = in_conditional and _conditional_evaluates(words)
        segment = _unwrap(words, redirects, body_evaluates or conditional_evaluates)
        if segment is None:
            continue
        script, opaque = _inner_script(segment)
        segment.opaque_reason = segment.opaque_reason or opaque
        if script is None:
            segments.append(segment)
            continue
        # `eval '' > out` still truncates the file: an empty script keeps
        # the wrapper's redirects on a command-less segment.
        inners = parse(script, _depth + 1) or (
            [Segment([])] if segment.redirects else []
        )
        segments.extend(_inherit_wrapper_context(inner, segment) for inner in inners)
    return segments


def _inherit_wrapper_context(inner: Segment, wrapper: Segment) -> Segment:
    """`bash -c 'ls' > out` writes the file: the wrapper's redirects and its
    untrusted environment apply to what it runs."""
    inner.redirects.extend(wrapper.redirects)
    inner.evaluated_reason = inner.evaluated_reason or wrapper.evaluated_reason
    inner.untrusted_reason = (
        inner.untrusted_reason
        or wrapper.untrusted_reason
        or ("a path-qualified shell runs" if "/" in wrapper.argv[0] else "")
    )
    return inner


def _inner_script(segment: Segment) -> tuple[str | None, str]:
    """(script an `eval`, `trap`, or `bash -c` segment runs, opaque reason).

    The reason is set when the segment runs a script the scan cannot see:
    a shell reading a file or stdin, `source`, or `.`.
    """
    if segment.opaque_reason:
        return None, ""
    if segment.cmd in ("eval", "trap"):
        args = segment.argv[1:]
        ended_options = args[:1] == ["--"]
        args = args[1:] if ended_options else args
        if segment.cmd == "trap":
            # `trap -p`/`-l` list traps; otherwise the first word is the action.
            is_listing = not args or (
                not ended_options and args[0] in ("-p", "-l", "-P")
            )
            return (None if is_listing else args[0]), ""
        return " ".join(args), ""
    if segment.cmd in _SOURCE_COMMANDS:
        return None, f"{segment.cmd} runs a script file"
    if segment.cmd in _UNPARSED_SHELLS:
        return None, f"{segment.cmd} options are not parsed"
    if segment.cmd not in _SHELLS:
        return None, ""
    script = _shell_script(segment.argv)
    return script, "" if script is not None else "a shell runs a script file or stdin"


def _shell_script(argv: list[str]) -> str | None:
    """The `-c` script of `bash [-opts] -c [-opts] <script>`, or None.

    Options end at the first operand, `-`, or `--`; with `-c` among them
    the first operand is the script. After that operand, bash treats `-c`
    as an argument to a script file. Each `o`/`O` in a cluster takes the
    next word as its value. `--rcfile`/`--init-file` source a file the scan
    cannot see, so they return None.
    """
    i, saw_c = 1, False
    while i < len(argv):
        word = argv[i]
        if word in ("-", "--"):
            i += 1
            break
        if word == "+":  # an empty option cluster: bash skips it
            i += 1
            continue
        # bash reads its long options with one dash too: `-rcfile` is `--rcfile`.
        long_name = word.lstrip("-") if word.startswith("-") else ""
        if long_name.startswith(_SHELL_RC_OPTIONS) or (
            word.startswith("--") and "=" in word
        ):
            return None  # an rc file, or a long option value we do not know
        if word.startswith("--") or long_name in _SHELL_LONG_FLAGS:
            i += 1
            continue
        if not _SHELL_CLUSTER_RE.fullmatch(word):
            break
        saw_c = saw_c or (word[0] == "-" and "c" in word)
        i += 1 + sum(word[1:].count(ch) for ch in "oO")
    if saw_c and i < len(argv):
        return argv[i]
    return None


def _dollar_quote(command: str, i: int) -> tuple[int, str] | None:
    """(end, word text) for `$$` or `$'...'` at `i`, else None.

    `$$` is the PID, so its second `$` never opens `$'`. In `$'...'`
    (ANSI-C quoting) `\\'` does not end the string; the body is kept
    literal, escapes undecoded, and the `$` stays live so the word counts
    as an expansion.
    """
    if command.startswith("$$", i):
        return i + 2, "$$"
    if not command.startswith("$'", i):
        return None
    j = i + 2
    while j < len(command):
        if command[j] == "\\":
            j += 2
            continue
        if command[j] == "'":
            return j + 1, "$" + _literal(command[i + 2 : j])
        j += 1
    raise Unparseable("unbalanced $' quote")


def _literal(text: str) -> str:
    for char, private in _LITERALS.items():
        text = text.replace(char, private)
    return text


def _restore(text: str) -> str:
    for char, private in _LITERALS.items():
        text = text.replace(private, char)
    return text


def _skip_blanks(command: str, i: int) -> int:
    while i < len(command) and command[i] in " \t":
        i += 1
    return i


def _heredoc_delimiter(command: str, i: int) -> tuple[str, bool, bool, int]:
    """(delimiter, strip leading tabs, quoted, end index) of the word after `<<`.

    Quoted and unquoted parts join into one word, as bash does. A quoted
    delimiter makes the body literal; an unquoted one expands `$(...)` in it.
    """
    strip_tabs = command.startswith("-", i)
    start = _skip_blanks(command, i + 1 if strip_tabs else i)
    end, word = _read_word(command, start, [])
    if "$" in command[start:end] or "`" in command[start:end]:
        raise Unparseable("a heredoc delimiter with `$` or a backtick")
    delimiter = _restore(word)
    if not delimiter:
        raise Unparseable("empty heredoc delimiter")
    quoted = any(c in command[start:end] for c in "'\"\\")
    return delimiter, strip_tabs, quoted, end


def _single_quoted(command: str, i: int) -> tuple[int, str]:
    """The `'...'` word at `i`: (index past its closing quote, its text)."""
    end = command.find("'", i + 1)
    if end < 0:
        raise Unparseable("unbalanced single quote")
    return end + 1, _literal(command[i + 1 : end])


def _parameter_end(
    command: str, i: int, nested: list[str], in_double_quotes: bool = False
) -> int:
    """Index after the `}` closing the `${` at `i`.

    The whole expansion is one word: a blank, `#`, or `<<` inside it is
    text, quotes inside it nest, and its substitutions are lifted into
    `nested`. Inside double quotes, bash reads a `'` there as a quote but
    zsh and POSIX sh read it as text, so the command is unparseable; so is
    a bare `{`, which zsh pairs with a later `}` and bash does not.
    """
    depth, j, n = 1, i + 2, len(command)
    while j < n:
        ch = command[j]
        if ch == "\\":
            if command.startswith("\n", j + 1):
                raise Unparseable("a line continuation inside ${...}")
            j += 2
        elif ch == "'" or (in_double_quotes and command.startswith("$'", j)):
            if in_double_quotes:
                raise Unparseable("a single quote inside a double-quoted ${...}")
            j, _ = _single_quoted(command, j)
        elif ch == '"':
            j, _ = _double_quoted(command, j, nested)
        elif quoted := _dollar_quote(command, j):
            j = quoted[0]
        elif command.startswith("${", j):
            depth, j = depth + 1, j + 2
        elif ch == "{":
            raise Unparseable(
                "a bare { inside ${...}, which zsh counts and bash does not"
            )
        elif (lifted := _lift_substitution(command, j, nested)) is not None:
            j = lifted
        elif ch == "}":
            depth -= 1
            j += 1
            if depth == 0:
                return j
        else:
            j += 1
    raise Unparseable("unbalanced ${")


def _read_parameter(
    command: str, i: int, nested: list[str], in_double_quotes: bool = False
) -> tuple[int, str]:
    """(end, word text) for the `${...}` at `i`, kept live as written."""
    end = _parameter_end(command, i, nested, in_double_quotes)
    return end, command[i:end]


def _arithmetic_end(command: str, i: int) -> int | None:
    """Index of the last `)` when the `$((` at `i` is arithmetic, else None.

    Bash reads it as arithmetic only when both parentheses close together;
    `$((cmd) )` is a command substitution that holds a subshell.
    """
    end = _matching_paren(command, i + 2, arith=True)
    return end if _matching_paren(command, i + 3, arith=True) == end - 1 else None


def _lift_substitution(command: str, i: int, nested: list[str]) -> int | None:
    """If a backtick or `$(` substitution starts at `i`, lift its body into
    `nested` and return the index after it; otherwise None."""
    if command[i] == "`":
        end = command.find("`", i + 1)
        if end < 0:
            raise Unparseable("unbalanced backtick")
        nested.append(command[i + 1 : end])
        return end + 1
    if command.startswith("$(", i) and not (
        command.startswith("$((", i) and _arithmetic_end(command, i) is not None
    ):
        end = _matching_paren(command, i + 2)
        nested.append(command[i + 2 : end])
        return end + 1
    return None


def _lift_embedded(body: str, nested: list[str]) -> None:
    """Lift every `$(...)`/backtick substitution inside arithmetic text."""
    i = 0
    while i < len(body):
        if body[i] == "\\" or body.startswith("$$", i):
            i += 2  # an escaped backtick or `$`, or the PID, is literal text
            continue
        lifted = _lift_substitution(body, i, nested)
        i = lifted if lifted is not None else i + 1


def _read_word(command: str, i: int, nested: list[str]) -> tuple[int, str]:
    """One shell word starting at `i` (quotes, escapes, substitutions resolved)."""
    out: list[str] = []
    n = len(command)
    while i < n and command[i] not in " \t\n;&|<>()":
        ch = command[i]
        if ch == "\\" and i + 1 < n:
            out.append(_literal(command[i + 1]))
            i += 2
        elif ch == "'":
            i, text = _single_quoted(command, i)
            out.append(text)
        elif ch == '"':
            i, text = _double_quoted(command, i, nested)
            out.append(text)
        elif quoted := _dollar_quote(command, i):
            i, text = quoted
            out.append(text)
        elif command.startswith("${", i):
            i, text = _read_parameter(command, i, nested)
            out.append(text)
        else:
            lifted = _lift_substitution(command, i, nested)
            if lifted is not None:
                out.append(_SUBSTITUTION_PLACEHOLDER)
                i = lifted
            else:
                out.append(ch)
                i += 1
    return i, "".join(out)


def _read_redirect(command: str, i: int, fd_prefix: str, nested: list[str]):
    """Parse the redirect operator at `i`.

    Returns (new index, redirect text or None, heredoc delimiter or None).
    A redirect text of None means the operator wrote or read no file
    (`2>&1`, `>&-`).
    """
    n = len(command)
    j = i
    while j < n and (
        command[j] in "<>&" or (command[j] == "|" and command[j - 1] == ">")
    ):
        j += 1
    op = command[i:j]
    if op == "<<":
        delimiter, strip_tabs, quoted, end = _heredoc_delimiter(command, j)
        return end, "<<", (delimiter, strip_tabs, quoted)
    k = _skip_blanks(command, j)
    end, target = _read_word(command, k, nested)
    if op.endswith("&") and (target.isdigit() or target == "-"):
        return end, None, None
    return end, f"{fd_prefix}{op} {target}".strip(), None


def _scan(command: str):
    """Yield (words, redirects, nested_command_strings) per raw segment."""
    words: list[str] = []
    redirects: list[str] = []
    nested: list[str] = []
    word: list[str] = []
    has_word = False
    pending_heredocs: list[tuple[str, bool, bool]] = []
    i, n = 0, len(command)

    def end_word():
        nonlocal word, has_word
        if has_word:
            words.append("".join(word))
        word, has_word = [], False

    def end_segment():
        nonlocal words, redirects, nested
        end_word()
        has_content = words or redirects or nested
        out = (words, redirects, nested, False) if has_content else None
        words, redirects, nested = [], [], []
        return out

    while i < n:
        ch = command[i]
        if ch == "\n" and pending_heredocs:
            seg = end_segment()
            if seg:
                yield seg
            bodies: list[str] = []
            i = _skip_heredocs(command, i + 1, pending_heredocs, bodies)
            pending_heredocs = []
            lifted_from_bodies: list[str] = []
            for body in bodies:
                _lift_embedded(body, lifted_from_bodies)
            body_evaluates = any(_arithmetic_evaluates_variable(b) for b in bodies)
            if lifted_from_bodies or body_evaluates:
                yield ([], [], lifted_from_bodies, body_evaluates)
            continue
        if ch in " \t":
            end_word()
            i += 1
            continue
        if ch == "\n":
            seg = end_segment()
            if seg:
                yield seg
            i += 1
            continue
        if ch == "#" and not has_word:
            while i < n and command[i] != "\n":
                i += 1
            continue
        if ch == "\\":
            if i + 1 >= n:
                raise Unparseable("trailing backslash")
            if command[i + 1] != "\n":
                word.append(_literal(command[i + 1]))
                has_word = True
            i += 2
            continue
        if ch == "'":
            i, text = _single_quoted(command, i)
            word.append(text)
            has_word = True
            continue
        if ch == '"':
            i, text = _double_quoted(command, i, nested)
            word.append(text)
            has_word = True
            continue
        if quoted := _dollar_quote(command, i):
            i, text = quoted
            word.append(text)
            has_word = True
            continue
        if command.startswith("${", i):
            i, text = _read_parameter(command, i, nested)
            word.append(text)
            has_word = True
            continue
        if command.startswith("$((", i) and (end := _arithmetic_end(command, i)):
            _lift_embedded(command[i + 3 : end], nested)
            word.append(command[i : end + 1])
            has_word = True
            i = end + 1
            continue
        lifted = _lift_substitution(command, i, nested)
        if lifted is not None:
            word.append(_SUBSTITUTION_PLACEHOLDER)
            has_word = True
            i = lifted
            continue
        op = next((o for o in _OPERATORS if command.startswith(o, i)), None)
        if op and not (op == "&" and command.startswith("&>", i)):
            seg = end_segment()
            if seg:
                yield seg
            i += len(op)
            continue
        if ch in "<>" or command.startswith("&>", i):
            fd_prefix = ""
            if has_word and "".join(word).isdigit():
                fd_prefix = "".join(word)
                word, has_word = [], False
            i, redirect, delimiter = _read_redirect(command, i, fd_prefix, nested)
            if redirect:
                redirects.append(redirect)
            if delimiter is not None:
                pending_heredocs.append(delimiter)
            continue
        if ch == "(" and not has_word:
            if command.startswith("((", i):
                raise Unparseable("arithmetic command ((...))")
            end = _matching_paren(command, i + 1)
            nested.append(command[i + 1 : end])
            i = end + 1
            continue
        if ch in "()":
            raise Unparseable("unbalanced or unsupported parenthesis")
        word.append(ch)
        has_word = True
        i += 1
    seg = end_segment()
    if seg:
        yield seg


def _double_quoted(command: str, i: int, nested: list[str]) -> tuple[int, str]:
    out: list[str] = []
    i += 1
    n = len(command)
    while i < n:
        ch = command[i]
        if ch == '"':
            return i + 1, "".join(out)
        if ch == "\\" and i + 1 < n:
            nxt = command[i + 1]
            if nxt == "\n":
                # bash joins the lines first, so `"$\<newline>(cmd)"` runs cmd.
                raise Unparseable("a line continuation inside double quotes")
            out.append(_literal(nxt) if nxt in '"\\$`' else "\\" + _literal(nxt))
            i += 2
            continue
        if command.startswith("$$", i):  # the PID: `"$$("` opens nothing
            out.append("$$")
            i += 2
            continue
        if command.startswith("${", i):  # quotes inside it nest
            i, text = _read_parameter(command, i, nested, in_double_quotes=True)
            out.append(text)
            continue
        lifted = _lift_substitution(command, i, nested)
        if lifted is not None:
            out.append(_SUBSTITUTION_PLACEHOLDER)
            i = lifted
            continue
        out.append(_literal(ch) if ch in "{*?[" else ch)
        i += 1
    raise Unparseable("unbalanced double quote")


def _matching_paren(command: str, start: int, arith: bool = False) -> int:
    """Index of the `)` closing a `(` whose body begins at `start`."""
    depth, i, n = 1, start, len(command)
    while i < n:
        ch = command[i]
        if ch == "\\":
            if arith and command.startswith("\n", i + 1):
                # bash joins the lines first, so `$\<newline>(cmd)` runs cmd.
                raise Unparseable("a line continuation inside $((...))")
            i += 2
            continue
        if quoted := _dollar_quote(command, i):
            i = quoted[0]
            continue
        if ch == "'":
            end = command.find("'", i + 1)
            if end < 0:
                break
            i = end + 1
            continue
        if ch == '"':  # the same reader as a word: `${...}` inside it nests
            i, _ = _double_quoted(command, i, [])
            continue
        # Inside arithmetic, counting depth is enough, and recursing there
        # would rescan each nesting level repeatedly.
        if not arith and command.startswith("$((", i):
            end = _arithmetic_end(command, i)
            i = (_matching_paren(command, i + 2) if end is None else end) + 1
            continue
        if not arith and command.startswith("((", i):
            raise Unparseable("arithmetic command ((...))")
        if command.startswith("<<<", i):
            i += 3
            continue
        if not arith and ch == "#" and (i == start or command[i - 1] in " \t\n;&|()"):
            raise Unparseable("a comment inside $(...)")
        if not arith and command.startswith("${", i):
            i = _parameter_end(command, i, [])
            continue
        if (
            not arith
            and re.match(r"case\b", command[i:])
            and (i == start or command[i - 1] in " \t\n;&|(")
        ):
            raise Unparseable("case inside $(...)")
        if not arith and command.startswith("<<", i):
            delimiter, strip_tabs, quoted, end = _heredoc_delimiter(command, i + 2)
            newline = command.find("\n", end)
            if newline >= 0:
                i = _skip_heredocs(
                    command, newline + 1, [(delimiter, strip_tabs, quoted)], []
                )
                continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise Unparseable("unbalanced $(")


def _skip_heredocs(
    command: str,
    i: int,
    delimiters: list[tuple[str, bool, bool]],
    bodies: list[str],
) -> int:
    """Index just past the bodies of `delimiters`, starting at line start `i`.

    A body ends on a line equal to its delimiter (leading tabs ignored for
    `<<-` only), as bash does. Bodies of unquoted heredocs are appended to
    `bodies`: bash expands `$(...)` in them.
    """
    for delim, strip_tabs, quoted in delimiters:
        body: list[str] = []
        while i < len(command):
            end = command.find("\n", i)
            line = command[i : end if end >= 0 else len(command)]
            i = end + 1 if end >= 0 else len(command)
            if (line.lstrip("\t") if strip_tabs else line) == delim:
                break
            if not quoted and line.endswith("\\"):
                raise Unparseable("a backslash-newline in an unquoted heredoc")
            body.append(line)
        if not quoted:
            bodies.append("\n".join(body))
    return i


@dataclass
class _Stripped:
    rest: list[str]
    untrusted_reason: str = ""
    opaque_reason: str = ""
    redirects: list[str] = field(default_factory=list)


def _strip_wrapper(argv: list[str]) -> _Stripped:
    """Strip one wrapper and its options from the front of `argv`.

    An option the table does not know may take a value, so the command
    word after it cannot be found: the segment becomes opaque.
    """
    name = os.path.basename(argv[0])
    value_flags, bool_flags = _WRAPPERS[name]
    rest = argv[1:]
    untrusted = (
        f"{name} changes what runs or adds arguments"
        if name in _UNTRUSTED_WRAPPERS
        else ""
    )
    if "/" in argv[0]:
        untrusted = untrusted or f"{argv[0]} is a path-qualified wrapper"
    opaque = (
        f"{name} runs its arguments as a shell command string"
        if name in _SHELL_STRING_WRAPPERS
        else ""
    )
    added: list[str] = []
    operands = _WRAPPER_OPERANDS.get(name, 0)
    while rest and not opaque:
        head = rest[0]
        if head == "--":
            rest.pop(0)
            if operands:
                opaque = _take_operands(name, rest, operands, added)
            while name == "env" and rest and "=" in rest[0]:
                rest.pop(0)
            break
        flag, inline = head.split("=", 1)[0], "=" in head
        if not inline and head[:2] in value_flags and not head.startswith("--"):
            flag, inline = head[:2], len(head) > 2  # `-oL`, `-n5`: value attached
        if name == "env" and "=" in head and not head.startswith("-"):
            rest.pop(0)  # env takes any `x=y` word as an assignment
        elif name == "nice" and re.fullmatch(r"-\d+", head):
            rest.pop(0)
        elif operands and (head == "-" or not head.startswith("-")):
            opaque = _take_operands(name, rest, operands, added)
            break
        elif flag in _NO_COMMAND_FLAGS.get(name, ()):
            opaque = f"{name} {flag} runs no plain command word"
        elif flag in value_flags:
            if flag in _OUTPUT_FLAGS.get(name, ()):
                untrusted = untrusted or f"{name} {flag} writes a file"
                values = [head[len(flag) :].lstrip("=")] if inline else rest[1:2]
                added.extend(f"> {v}" for v in values)
                if any(_may_pipe_to_a_command(v) for v in values):
                    opaque = f"{name} {flag} can pipe its output to a command"
            if flag in _SPLIT_STRING_FLAGS and name == "env":
                opaque = "env -S runs a command string"
            rest = rest[1:] if inline else rest[2:]
        elif name == "env" and head.startswith("-S"):
            opaque = "env -S runs a command string"
        elif flag in bool_flags:
            rest.pop(0)
        elif head.startswith("-") and len(head) > 1:
            opaque = f"{name} has an unrecognized option"
        elif head == "-":
            opaque = f"{name} takes `-` as an operand, not a command"
        else:
            break
    return _Stripped(rest, untrusted, opaque, added)


def _take_operands(name: str, rest: list[str], count: int, added: list[str]) -> str:
    """Remove a wrapper's operands from `rest`; the opaque reason, if any.

    timeout's duration is strtod (`1e3`, `inf`, `0x10`, ...). chrt 2.41+
    takes no priority for a policy without one, so a word that is not a
    number (strtol: `+0`, ` 7`) is the command. `flock FILE -c` runs a
    command string."""
    if name != "chrt" or _CHRT_PRIORITY_RE.fullmatch(rest[0] if rest else ""):
        added.extend(_operand_redirects(name, rest[:count]))
        del rest[:count]
    if name == "flock" and rest[:1] in (["-c"], ["--command"]):
        return "flock FILE -c runs a command string"
    return ""


def _may_pipe_to_a_command(value: str) -> bool:
    """strace/ltrace pipe output to a command named by `|cmd` or `!cmd`; an
    expansion or glob can build either."""
    return value.startswith(("|", "!")) or bool(
        _DYNAMIC_WORD_RE.search(value) or _LIVE_GLOB_RE.search(value)
    )


def _operand_redirects(name: str, operands: list[str]) -> list[str]:
    """`flock FILE cmd` creates FILE, as a redirect would."""
    return [f"> {operand}" for operand in operands] if name == "flock" else []


# Variables whose assignment changes what later commands run or where they look.
_DANGEROUS_VARIABLE_RE = re.compile(
    r"^(PATH|IFS|BASH_ENV|ENV|SHELLOPTS|BASHOPTS|PS4|PROMPT_COMMAND|CDPATH|HOME|SHELL"
    r"|LD_\w*|DYLD_\w*|GIT_\w*|PYTHON\w*|NODE_\w*|XDG_\w*)="
)


def _finish(segment: Segment) -> Segment:
    segment.argv = [_restore(word) for word in segment.argv]
    segment.redirects = [_restore(r) for r in segment.redirects]
    return segment


def _builds_script_dynamically(argv: list[str]) -> bool:
    """True when `eval` or a shell gets a live expansion or glob: what it
    runs is known only after expansion, so the scan cannot see it."""
    if os.path.basename(argv[0]) not in _SHELLS | {"eval", "trap"}:
        return False
    return any(
        _DYNAMIC_WORD_RE.search(word) or _LIVE_GLOB_RE.search(word) for word in argv[1:]
    )


def _live_brackets(word: str) -> str:
    """`word` with quoted `{`, `[`, `*`, and `?` restored: inside double
    quotes they still open `${...}` and a subscript or act as arithmetic
    operators, and only a live `$` reaches them."""
    for char in "[*?":
        word = word.replace(_LITERALS[char], char)
    return word.replace(_LITERAL_BRACE, "{")


def _text_evaluates_arithmetic(texts: list[str]) -> bool:
    """True when a word or redirect holds arithmetic or a subscript that
    names a variable: bash evaluates the variable's value too."""
    return any(_arithmetic_evaluates_variable(_live_brackets(t)) for t in texts)


def _arithmetic_evaluates_variable(text: str) -> bool:
    """True when `text` holds arithmetic or a subscript that names a variable."""
    if _ARITHMETIC_VARIABLE_RE.search(text):
        return True
    start = text.find("$((")
    while start >= 0:
        depth, j = 2, start + 3
        while j < len(text) and depth:
            depth += {"(": 1, ")": -1}.get(text[j], 0)
            j += 1
        # An unclosed `$((` fails closed, as does any non-constant text.
        if depth or _NOT_ARITHMETIC_CONSTANT_RE.search(text, start + 3, j):
            return True
        start = text.find("$((", j)
    return False


def _integer_assignment_evaluates(word: str) -> bool:
    """True when `word` assigns non-constant text to an integer variable."""
    match = _INTEGER_ASSIGNMENT_RE.match(_live_brackets(word))
    return bool(match and _NOT_ARITHMETIC_CONSTANT_RE.search(match.group(1)))


def _conditional_evaluates(words: list[str]) -> bool:
    """True when a part of `[[ ... ]]` evaluates a variable: `-v` or an
    arithmetic operator, whose operands `[[` evaluates as arithmetic."""
    return "-v" in words or bool(_ARITHMETIC_TEST_OPERATORS.intersection(words))


def _builtin_evaluates_arithmetic(argv: list[str]) -> bool:
    """True when a builtin evaluates an argument as arithmetic or a subscript."""
    if not argv:
        return False
    cmd = os.path.basename(argv[0])
    args = [_live_brackets(a) for a in argv[1:]]
    options = [a for a in args if a.startswith("-") and a[1:].isalpha()]
    # `[[ a && x -eq 1 ]]` splits at `&&`, so its tail starts with `x`: an
    # arithmetic operator anywhere but `test`/`[` (which want integers) counts.
    in_conditional = cmd == "[[" or "]]" in args
    return (
        cmd == "let"
        or (
            cmd not in ("test", "[")
            and bool(_ARITHMETIC_TEST_OPERATORS.intersection([cmd, *args]))
        )
        # `[[ ( -v x ) ]]` parses its group apart, as a command named `-v`.
        or cmd == "-v"
        or ((in_conditional or cmd in ("test", "[")) and "-v" in [cmd, *args])
        or (cmd == "printf" and any(a.startswith("-v") for a in args))
        or (cmd in _DECLARE_BUILTINS and any(c in o for o in options for c in "in"))
        or (
            cmd in _VARIABLE_NAME_BUILTINS
            and any(_COMPUTED_NAME_RE.search(a) for a in args)
        )
    )


def _unwrap(
    words: list[str], redirects: list[str], body_evaluates: bool = False
) -> Segment | None:
    argv = list(words)
    untrusted = ""
    dangerous_assignment = False
    consumed_wrapper = False
    while argv:
        # Assignments may follow a reserved word, `coproc`, or `time` too.
        if _ASSIGNMENT_RE.match(argv[0]):
            dangerous_assignment = dangerous_assignment or bool(
                _DANGEROUS_VARIABLE_RE.match(argv[0])
            )
            argv.pop(0)
            untrusted = "an environment assignment prefix can change what runs"
            continue
        if argv[0] in _RESERVED_WORDS:
            argv.pop(0)
            continue
        if argv[0] == "function":
            del argv[:2]  # `function NAME`; its `{` body follows
            continue
        if argv[0] == "coproc":
            # `coproc NAME <compound>` names the coprocess; `coproc cmd` does not.
            named = len(argv) > 2 and argv[2] in _COMPOUND_OPENERS
            del argv[: 2 if named else 1]
            continue
        name = os.path.basename(argv[0])
        if name not in _WRAPPERS:
            break
        if name == "command" and len(argv) > 1 and argv[1] in ("-v", "-V"):
            break
        consumed_wrapper = True
        stripped = _strip_wrapper(argv)
        argv = stripped.rest
        redirects = [*redirects, *stripped.redirects]
        untrusted = untrusted or stripped.untrusted_reason
        if stripped.opaque_reason:
            return _finish(
                Segment(list(words), redirects, opaque_reason=stripped.opaque_reason)
            )
    evaluated_reason = (
        _EVALUATED_REASON
        if body_evaluates
        or _text_evaluates_arithmetic([*words, *redirects])
        or _builtin_evaluates_arithmetic(words)
        or _builtin_evaluates_arithmetic(argv)
        or any(_integer_assignment_evaluates(w) for w in words)
        else ""
    )
    if not argv:
        if evaluated_reason:
            # `y=$((x))` runs nothing else, but still evaluates `x`.
            return _finish(
                Segment(
                    [],
                    redirects,
                    untrusted_reason=untrusted,
                    evaluated_reason=evaluated_reason,
                )
            )
        if consumed_wrapper:
            return _finish(
                Segment(list(words), redirects, opaque_reason="wrapper with no command")
            )
        if dangerous_assignment:
            # A bare PATH=/LD_PRELOAD=/... changes every later command: never neutral.
            return _finish(Segment([], redirects, untrusted_reason=untrusted))
        return _finish(Segment([], redirects)) if redirects else None
    segment = Segment(
        argv, redirects, untrusted_reason=untrusted, evaluated_reason=evaluated_reason
    )
    if _DYNAMIC_WORD_RE.search(argv[0]) or _LIVE_GLOB_RE.search(argv[0]):
        segment.opaque_reason = OPAQUE_COMMAND_WORD
    elif _builds_script_dynamically(argv):
        segment.opaque_reason = OPAQUE_BUILT_SCRIPT
    elif any(_DYNAMIC_WORD_RE.search(word) for word in argv[1:]):
        segment.untrusted_reason = (
            segment.untrusted_reason or "an argument uses an expansion"
        )
    return _finish(segment)
