# Bash regulator

`hooks/bash_regulator.py` decides allow, ask, or deny for each Bash call. The
decision is per command segment and, for subagents, per agent role. It is off
by default.

**Minimum Claude Code version: 2.1.330.** That release's PreToolUse payload
carries `permission_mode`, and `agent_id`/`agent_type` inside subagents. The
hook returns `permissionDecision`.

## Turn it on

| Variable | Value | Effect |
| --- | --- | --- |
| `DEV_TEAM_REGULATOR` | `on` | Enables the hook. Unset or any other value: the hook does nothing. |
| `DEV_TEAM_REGULATOR_MODE` | `advisory` (default) | Logs each decision to `.claude/metrics/regulator-decisions.jsonl`. Changes no behavior. |
| | `enforce` | Emits `permissionDecision`. |

Run advisory first, read the log, then switch to `enforce`.

## How it decides

1. Split the command into segments on `;`, `&&`, `||`, `|`, `|&`, `&`, and newlines. Lift out `$(...)`, backticks, and `( ... )` bodies. Skip heredoc bodies.
2. Strip wrappers: `time`, `env`, `nice`, `nohup`, `command`, `exec`, `builtin`, `timeout`, `xargs`, `sudo`, `doas`, `setsid`, `stdbuf`, `ionice`, `busybox`, `flock` (its lock file counts as a redirect), `taskset`, `caffeinate`, `chrt`, `unbuffer`, `chroot`, `strace`, `ltrace`, `firejail`, shell reserved words, and leading `VAR=value`. `watch`, and a wrapper form with no plain command word (`flock FILE -c`, `taskset -p`, `chrt -p`, `strace -p`, `strace -o '|cmd'`), ask. Recurse into a shell's `-c` script (`bash`, `sh`, `zsh`, `dash`, `ksh`, `csh`, and others; `fish` and `yash` ask), `eval`, and a `trap` action; a `function NAME { ... }` body is judged as commands (the `name() { ... }` form is denied as unparseable); `coproc` is judged by the command it runs. Treat `$'...'` as an expansion, read a `${...}` expansion as one word, and treat `time -o FILE` as a redirect to FILE. Fail closed: a segment whose command word is unknown (`$X`, a glob such as `/bin/g?t`, a brace range such as `{r..r}m`, `env -S`) asks, and so does `eval` or a shell given a live expansion or glob, a shell given an rc or profile file (`--rcfile`, `-rcfile`, `--init-file`, `--profile`) or any `--option=value`, and a command is denied as unparseable when its heredoc delimiter holds `$` or a backtick, an unquoted heredoc line ends in a backslash, or a `$(...)` holds a comment or `case`; and so does a wrapper option the parser does not know, a shell that runs a script file or stdin (`bash run.sh`, `... | bash`), `source`, or `.`; one whose arguments or environment can change what runs (`VAR=x cmd`, `env`/`xargs`/`exec`/`sudo`/`doas`, `$` or brace expansions in arguments, a path-qualified command, `git -c ...`) is never auto-allowed. Allow rules for `git`, `gh`, and test runners use an option allowlist (`opts_re`): an unlisted or abbreviated option, such as `--upload-pac`, is not allowed. Test runners (`pytest`, `npm test`) and repo scripts run repo code by design, and incremental `tsc` writes build info, so none of them auto-allow for review agents, and `ruff check` needs `--no-fix`. `cd`, `git -C`, `git fetch`, `git grep`, `gh api`, and `sed` beyond a print or one safe `s///` are not auto-allowed.
3. Per segment, check in order: a role deny, a destructive pattern, the evaluated-variable ask below, then the first matching rule in `hooks/regulator_rules.json`.
4. Merge: deny beats ask beats allow. A segment no rule matches falls through to normal permissions, so a call is allowed only when every segment is.

A segment whose command word is a variable (`$CMD arg`) asks, unless a role rule denies its redirect.

A segment that evaluates a variable's value asks, because the value can run a command: `$((x))`, `$(($1))`, `$[x]`, `${a[x]}`, `${s:x}`, `${!x}`, `${x@P}`, zsh `${(e)x}` and `${(P)x}`, an assignment to an integer variable such as `RANDOM` or `OPTIND`, `let`, `[[ x -eq 1 ]]`, `test -v`, `[[ -v`, `printf -v`, `declare -i`, `declare -n`, or a subscript or `$` in a name passed to `read`, `unset`, `declare`, and similar builtins, in an argument, a redirect, or a heredoc. Its command word stays known, so a role deny on that command still denies it, and a destructive pattern still decides it (ask, or deny under `/careful`). A `$'` or a bare `{` inside `${...}` is unparseable, because zsh reads both differently from bash, and so is a backslash-newline inside double quotes, `${...}`, or `$((...))`, which bash joins before it reads `$(`. An unparseable command (unbalanced quote, `$(`, or backtick) is denied with a rewrite hint.

Allow rules never match a segment that redirects to a file other than `/dev/null`.

### Differential test

[`test_bash_segments_differential.py`](../plugins/dev-team/tests/hooks/test_bash_segments_differential.py) runs a corpus under real bash with every external command stubbed, and fails when bash runs a command the parser neither reports nor flags. A command the parser rejects as unparseable is not compared, because the regulator denies it. The corpus is every command the parser and regulator tests parse, recorded at run time, plus a seeded generated set. It does not cover zsh as the user's shell, interpreter one-liners (`python -c`), builtins or `exec`, which never reach the stub, path-qualified commands, commands the regulator tests pass to the hook in a child process, or wrappers that neither the parser nor the stub knows. Its module docstring lists these in full. It needs bash 4 or later; without one it skips locally and fails in CI.

## Destructive patterns and `/careful`

The patterns in `hooks/destructive-commands.json` become `ask` rules, or `deny`
while `/careful` is active. `destructive_guard.py` stays registered: it owns the
default-branch escalations and the `DEV_TEAM_GUARD_OVERRIDE` bypass.

## `bypassPermissions`

The regulator emits only `deny` decisions there. The user chose to skip
prompts, so `allow` and `ask` have no meaning. Settings deny rules still apply.

## Agent roles

Rules with `applies_to` fire only when the payload's `agent_type` matches one
of the globs. A leading plugin prefix (`dev-team:`) is removed first. Rules with
`subagents_only` never fire in the main session.

| Role | Rule |
| --- | --- |
| Any subagent | `git push` denied. The `pr` and `ship` skills push from the main session. |
| `*-review`, `plan-review-*` | Deny file-changing commands, git mutations, and file redirects. |
| `software-engineer` | Test and lint commands allowed. |

Decided against: limiting `software-engineer` to the files a plan step
declares. The hook cannot see the plan, and a state file written by `/build`
would add a new failure mode.

**Observed payloads** (captured from a live session; `permission_mode` was
`auto`): the main session carries no `agent_id` or `agent_type` key. A
plugin-namespaced agent arrives as `agent_type: "dev-team:software-engineer"`
with its `agent_id`. A built-in agent arrives bare (`general-purpose`). The
regulator strips the plugin prefix, so one rule glob covers both forms. The
tests in `test_bash_regulator.py` replay these payload shapes.

Review agents (`dev-team:*-review`) have only Read, Grep, and Glob, so they
cannot call Bash. The `*-review` rules are defence in depth if one gains a shell.

## Debug

```bash
python3 plugins/dev-team/hooks/bash_regulator.py --explain 'git status && rm -rf x' [--agent-type NAME] [--careful]
```

Prints the deciding rule for each segment and the merged decision.

## Measured share

Live advisory sessions, December 1-6, 2026: 4,958 Bash calls across 25 sessions,
read from `regulator-decisions.jsonl`.

| Outcome | Share |
| --- | --- |
| Allow | 26.8% |
| Ask | 1.6% |
| Deny | 0.6% |
| Fall through | 71.0% |

Subagents were auto-allowed more often than the main session (29.6% against
22.9%), mostly `software-engineer` test and lint runs. These calls ran on the
parser in plugin versions 14.6.0 to 15.1.0. The stricter parser in 15.2.0 has
too few calls to measure yet; expect its share to be lower. An earlier offline
replay of 547 main-session calls gave 39%.
