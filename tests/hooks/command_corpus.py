"""Shell command forms shared by the command-detector tests and the hook `if` probe.

`scripts/probe_hook_if.py` runs these through a live client to learn which
registration filters start a hook, so a command form added to a detector test
belongs here, not inline in that test.
That repo-root dev script imports this test-tree module because the detector
tests and the live probe must share one command list.

Every public upper-case constant is a command string or a tuple of them, and its
name prefix (`GH_`, `COMMIT_`, `STRYKER_`) assigns it to a detector. `corpus()`
collects by that prefix, so a new constant is probed without further wiring.

Nothing here is ever meant to be executed.
"""

from __future__ import annotations

import hashlib
import json

#: Detector name -> the constant-name prefix of its command forms.
DETECTOR_PREFIXES = {
    "gh_pr_create": "GH_",
    "git_commit": "COMMIT_",
    "stryker": "STRYKER_",
}

# --- `gh pr create` detector -------------------------------------------------

GH_BARE = "gh pr create"
GH_WITH_FLAGS = 'gh pr create --title "x" --body "y"'
GH_PATH_QUALIFIED = "/usr/local/bin/gh pr create"
GH_WINDOWS_EXE = r"C:\tools\gh.exe pr create"
GH_ENV_ASSIGNMENT = "GH_TOKEN=abc gh pr create"
GH_AFTER_AND = "git push && gh pr create"
GH_AFTER_SEMICOLON = "echo done; gh pr create"
GH_BEFORE_SEMICOLON = "gh pr create; echo done"
GH_UNRELATED_COMMIT = "git commit -m x"
GH_PR_VIEW = "gh pr view"
GH_PR_LIST = "gh pr list"
GH_ISSUE_CREATE = "gh issue create"
GH_QUOTED_SEMICOLON = 'gh pr create --title "a; b" --body "x"'
GH_EMPTY = ""
GH_UNTERMINATED_QUOTE = "gh pr create --title 'unterminated"
GH_AFTER_BARE_AMPERSAND = "true & gh pr create --title x"
GH_QUOTED_AMPERSAND = 'gh pr create --title "a & b" --body "x"'
GH_AFTER_SINGLE_QUOTED_BACKSLASH = "echo 'a\\' ; gh pr create"
GH_ESCAPED_DOUBLE_QUOTE = 'gh pr create --title "a\\" b"'
#: The shell rejoins the command word, so the text never spells it.
GH_SPLIT_COMMAND_WORD_FORMS = (
    "g''h pr create",
    'g""h pr create',
    '"g"h pr create',
    r"g\h pr create",
)
#: A split command word behind each other thing the detector sees through:
#: separators, an env prefix, a path, and a body line of a heredoc with an
#: unquoted or a quoted delimiter.
GH_SPLIT_WORD_IN_CONTEXT_FORMS = (
    "true && g''h pr create",
    "true || g''h pr create",
    "echo done; g''h pr create",
    "true | g''h pr create",
    "true & g''h pr create",
    "true\ng''h pr create",
    "X=1 g''h pr create",
    "/usr/local/bin/g''h pr create",
    "'x\\g''h' pr create",  # backslash read as a path separator
    "cat <<E\ng''h pr create\nE",
    "bash <<'EOF'\ng''h pr create\nEOF",
)
#: The detector reads a body line even when the delimiter is quoted.
GH_QUOTED_HEREDOC_FORMS = (
    "bash <<'EOF'\ngh pr create --fill\nEOF",
    'bash <<"EOF"\ngh pr create --fill\nEOF',
    "cat <<'EOF' > n.md\ngh pr create\nEOF",
)

# --- `git commit` detector ---------------------------------------------------

COMMIT_BASIC_FORMS = (
    "git commit",
    "git commit -m 'hi'",
    "  git   commit  -a -m foo",
    "git commit --amend",
    "\tgit commit\t-m x",
)
COMMIT_NON_GATES = (
    "",
    "echo git commit",
    "git status",
    "git-commit",  # hyphen, not a subcommand
    "gitcommit",
    "pipx run git-commit",
    "notgit commit",
    "git commitment",  # word-boundary must reject
    # bypass
    "git commit --no-verify",
    "git commit -m x --no-verify",
    "  git commit  --no-verify -m x",
)
COMMIT_NO_VERIFY = "git commit --no-verify"
COMMIT_NO_VERIFY_SUBSTRING = "git commit --no-verifying"
COMMIT_BARE_N_FORMS = (
    "git commit -n -m x",
    "git commit -m x -n",
    "  git commit  -n  -m x",
    "git commit -n",
)
COMMIT_NON_BARE_N_FORMS = (
    "git commit -m x",
    "git commit -na -m x",  # not a bare -n token
    "git commit --amend -na",
)
COMMIT_WITH_MESSAGE = "git commit -m x"
COMMIT_NO_VERIFY_WITH_MESSAGE = "git commit --no-verify -m x"
COMMIT_BARE_N_WITH_MESSAGE = "git commit -n -m x"
COMMIT_BOTH_BYPASS_FLAGS = "git commit --no-verify -n -m x"
COMMIT_ECHOED = "echo git commit"
COMMIT_STATUS = "git status"
COMMIT_LONGER_SUBCOMMAND = "git commitment"
COMMIT_PIPX = "pipx run git-commit"
COMMIT_EQUIVALENT_FORMS = (
    "git -C /some/repo commit -m x",
    "git -c user.name=x commit -m x",
    "git --git-dir=/some/repo/.git commit -m x",
    "cd sub && git commit -m x",
    "env X=1 git commit -m x",
    "bash -c 'git commit -m x'",
)
COMMIT_QUOTING_AND_WRAPPER_FORMS = (
    'git "commit" -m x',  # quoted subcommand
    "'git' commit -m x",  # quoted command word
    "\\git commit -m x",  # backslash-escaped command word
    "X=1 git commit -m x",  # bare assignment, no `env` keyword
    "FOO=1 git commit -m x",
    "git --git-dir /some/repo/.git commit -m x",  # space-separated long option
    "git -c core.pager commit -m x",  # valueless -c (boolean true)
    "git add . & git commit -m x",  # single `&` (background) separator
    "if true; then git commit -m x; fi",  # compound-command keyword
    "exec git commit -m x",  # exec wrapper
    "sudo git commit -m x",  # sudo wrapper
    'git -C "/a b" commit -m x',  # quoted -C value containing whitespace
    'git -c user.name="A B" commit -m x',
    "git -C ~/repo commit -m x",  # tilde in -C value
)
COMMIT_QUOTED_MENTIONS = (
    # The narrowed shell-`-c` quote scan must not flag ordinary
    # commands that merely mention "git commit" inside a quoted
    # string — the first version's blanket quote scan did, an
    # undisclosed blast radius correctness-review flagged.
    'grep -rn "git commit" docs/',
    'echo "run git commit -m x"',
    "echo 'a; git commit'",
)
COMMIT_THIRD_ROUND_FORMS = (
    'git -c user.name="A; B" commit -m x',  # quoted `;` in a git-option value
    'git -c "core.pager=less|cat" commit -m x',  # quoted `|`
    'bash -lc "git commit -m x"',  # clustered shell flag ending in c
    'sh -ec "git commit -m x"',
    'zsh -ic "git commit -m x"',
    "sudo -u dev git commit -m x",  # wrapper word carrying its own option
    "nice -n 10 git commit -m x",
    "env -i git commit -m x",
    "true || git commit -m x",  # `||` separator
    "cd sub && git commit -m x",  # `&&` separator via the new tokenizer path
)
COMMIT_THIRD_ROUND_NEGATIVES = (
    # A quoted separator inside an UNRELATED command's string must not
    # get bisected into a false match either (the over-block direction
    # of the same underlying fix).
    'echo "stage then: git add . ; git commit -m msg"',
    # `-o pipefail` before `-c` is a disclosed residual gap (a wrapper
    # option taking a separate-token value this module doesn't model)
    # — pinned here as documented current behavior, not asserted as
    # correct, so a future change to it is a deliberate decision.
    "bash -o pipefail -c 'git commit -m x'",
)
COMMIT_MULTILINE_SHELL_C = "bash -c 'echo hi\ngit commit -m x'"
COMMIT_VALUE_TAKING_OPTION_FORMS = (
    # Backtick and NUL-byte -C values used to be exercised via
    # resolve_commit_targets() (deleted #1904, orphaned once its sole
    # caller — pre_commit_review.py's per-target commit-gating — was
    # retired to a no-op by #1886). Detection itself is unaffected by
    # what -C's value contains.
    "git -C '`whoami`' commit -m x",
    'git -C "a\x00b" commit -m x',
    # A value-taking global option other than -c, exercised in both its
    # separate-token and `=`-attached forms.
    "git --namespace foo commit -m x",
    "git --exec-path=/usr/lib/git-core commit -m x",
)
COMMIT_DECOY_THEN_REAL = (
    "git -C /tmp/decoy commit --allow-empty -m x; git commit -m real"
)
COMMIT_FOURTH_ROUND_FORMS = (
    "true a#b; git commit -m x",  # unquoted `#` must not truncate the line
    "true;(git commit -m x)",  # separator glued to adjacent punctuation
    "true && (git commit -m x)",
    "echo hi |& git commit -m x",
    "(git status)&&(git commit -m x)",
    '/bin/bash -c "git commit -m x"',  # path-qualified interpreter
    '/bin/bash -lc "git commit -m x"',
    "/usr/bin/git commit -m x",
    "/usr/bin/sudo git commit -m x",
    "bash -c \"bash -c 'git commit -m x'\"",  # nested one level deeper
    "sudo -n git commit -m x",  # sudo's -n is boolean, not value-taking
    "sudo -n -u dev git commit -m x",
    "git status\ngit commit -m x",  # bare newline as a real separator
)
COMMIT_MULTILINE_MESSAGE = 'git add -A; git commit -m "line1\nline2"'
COMMIT_PIPEFAIL_SHELL_C = "bash -o pipefail -c 'git commit -m x'"
COMMIT_FIFTH_ROUND_FORMS = (
    "git add -A && \\\ngit commit -m x",  # line continuation before &&
    "git \\\ncommit -m x",  # line continuation splitting git/commit
    "setsid git commit -m x",
    "doas git commit -m x",
)
COMMIT_ESCAPED_COMMAND_WORD = r"\git commit -m x"
COMMIT_FIFTH_ROUND_GAPS = (
    # Redirection before the command word, command substitution, and
    # `env -S` are disclosed residual gaps (KNOWN RESIDUAL GAPS item 5
    # in pre_commit_review.py), pinned here as documented CURRENT
    # behavior rather than asserted as correct.
    ">/dev/null git commit -m x",
    "2>&1 git commit -m x",
    "echo $(git commit -m x)",
    "env -S 'git commit -m x'",
)
COMMIT_SIXTH_ROUND_WRAPPER_FORMS = (
    "doas -u dev git commit -m x",
    "doas -u dev -C /tmp git commit -m x",
    "time -o /tmp/t git commit -m x",
)
COMMIT_EMPTY_ATTACHED_VALUE_FORMS = (
    "git --namespace= commit -m x",  # present but empty attached value
    "git --exec-path= commit -m x",
    "git -C= commit -m x",
)
#: The shell rejoins the command word, so the text never spells it.
COMMIT_SPLIT_COMMAND_WORD_FORMS = (
    "g''it commit -m x",
    'g""it commit -m x',
    '"g"it commit -m x',
    r"g\it commit -m x",
    "g\\\nit commit -m x",  # line continuation inside the command word
    "bash -c \"g''it commit -m x\"",
)

# --- Stryker.NET detector ----------------------------------------------------

STRYKER_REAL_INVOCATIONS = (
    "dotnet stryker",
    "dotnet stryker --mutate src/Foo.cs",
    "  dotnet   stryker  ",
    "dotnet-stryker",
    "dotnet-stryker --reporter json",
    "cd repo && dotnet stryker --config-file config.json",
    "cd tests/Acme.Widgets.Tests.Mutation && dotnet-stryker",
    "true && dotnet stryker --mutate x.cs",
    "bash plugins/dev-team/hooks/mutation-adapters/csharp-stryker-net-wrapper.sh --arg",
    "/abs/path/to/csharp-stryker-net-wrapper.sh",
    "csharp_stryker_net_wrapper",
)
STRYKER_NON_INVOCATIONS = (
    "",
    "echo hi",
    "dotnet build",
    "dotnetstryker",  # no boundary
    "pip install stryker",
    'gh issue create --body "the docs say to run dotnet stryker -t mtp here"',
    "grep -rn 'dotnet stryker' docs/",
    'echo "never run dotnet stryker on main"',
    'python3 -c "# dotnet stryker"',
)
STRYKER_HEREDOC_MENTION = (
    "gh issue create --title x --body-file - <<'EOF'\n"
    "the docs say to run dotnet stryker here\n"
    "EOF"
)
STRYKER_UNCLOSED_QUOTE = "dotnet stryker --config 'unclosed"
STRYKER_UNCLOSED_QUOTE_WITHOUT_TOOL = "echo 'unclosed"
# Forms the two Stryker hooks' own tests drive, beyond the detector's.
STRYKER_DOTNET_TEST = "dotnet test"
STRYKER_WHOLE_SCOPE = "dotnet stryker --whole-scope"
STRYKER_CONFIG_FILE = "dotnet stryker --config-file c.json"
STRYKER_MUTATE_EQUALS = "dotnet stryker --mutate=src/Foo.cs"
STRYKER_MUTATE_SHORT_FLAG = "dotnet stryker -m src/Foo.cs"
STRYKER_MUTATE_SINGLE_QUOTED = "dotnet stryker --mutate 'src/Has Space.cs'"
STRYKER_MUTATE_DOUBLE_QUOTED = 'dotnet stryker --mutate "src/Foo.cs"'
STRYKER_MUTATE_WITHOUT_VALUE = "dotnet stryker --mutate"
STRYKER_MUTATE_UNCLOSED_QUOTE = "dotnet stryker --mutate 'unclosed"
STRYKER_MTP_RUNNER_FORMS = (
    "dotnet stryker --test-runner mtp",
    "dotnet stryker -t=mtp",
    "dotnet stryker --test-runner=mtp",
    'dotnet stryker --test-runner "mtp"',
)
STRYKER_DASH_MTP = "dotnet-stryker -t mtp"
STRYKER_MTP_WITH_REPORTER = "dotnet stryker -t mtp --reporter json"
STRYKER_VSTEST_RUNNER = "dotnet stryker -t vstest"
STRYKER_CD_INTO_SHIM = "cd Acme.Widgets.Tests.Mutation && dotnet-stryker"
#: The shell rejoins the tool name, so the text never spells it.
STRYKER_SPLIT_NAME_FORMS = (
    "dotnet st''ryker",
    'dotnet st""ryker',
    'dotnet "str"yker',
    r"dotnet str\yker",
    "dotnet-st''ryker",
    r"dotnet-str\yker",
    "bash csharp-str''yker-net-wrapper.sh",
    r"/abs/path/to/csharp_st\ryker_net_wrapper",
)
#: A split tool name behind each other thing the detector sees through:
#: separators, a comment line, heredocs, and the wrapper's argument position.
STRYKER_SPLIT_NAME_IN_CONTEXT_FORMS = (
    "true && dotnet st''ryker",
    "true || dotnet st''ryker",
    "cd repo; dotnet st''ryker",
    "true | dotnet st''ryker",
    "# mutate\ndotnet st''ryker",
    "dotnet st''ryker <<E\nx\nE",
    "dotnet <<E\nx\nE\nst''ryker",
    "cd repo && bash csharp-str''yker-net-wrapper.sh",
    "cat csharp-str''yker-net-wrapper.sh",
)
#: The detector drops a heredoc body only when its delimiter is one word, bare
#: or quoted as a whole. It reads these bodies as commands, one delimiter kind
#: each: escaped (with both separators), quoted or bare with punctuation, partly
#: quoted, ANSI-C quoted, empty, and continued across lines.
STRYKER_UNSTRIPPED_HEREDOC_FORMS = (
    "bash <<\\EOF\ncd repo && dotnet stryker\nEOF",
    "bash <<\\EOF\ncd repo; dotnet stryker\nEOF",
    "bash <<'END-1'\ncd repo && dotnet stryker\nEND-1",
    "bash <<END-1\ncd repo && dotnet stryker\nEND-1",
    "bash <<E'O'F\ncd repo && dotnet stryker\nEOF",
    "bash <<$'EOF'\ncd repo && dotnet stryker\nEOF",
    # An empty line closes an empty delimiter; the command after it keeps the
    # form from ending in a newline.
    "bash <<''\ncd repo && dotnet stryker\n\necho done",
    "bash <<E\\\nOF\ncd repo && dotnet stryker\nEOF",
)


def _commands_with_prefix(prefix: str) -> list[str]:
    """Distinct commands of every constant named with `prefix`, in file order."""
    found: dict[str, None] = {}
    for name, value in globals().items():
        if name.startswith(prefix) and name.isupper():
            forms = (value,) if isinstance(value, str) else value
            found.update(dict.fromkeys(forms))
    return list(found)


def corpus() -> dict[str, list[str]]:
    """Every command form, grouped by detector name."""
    return {
        detector: _commands_with_prefix(prefix)
        for detector, prefix in DETECTOR_PREFIXES.items()
    }


def corpus_hash() -> str:
    """Order-independent fingerprint of the corpus, for tying evidence to it."""
    canonical = {name: sorted(commands) for name, commands in corpus().items()}
    payload = json.dumps(canonical, sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
