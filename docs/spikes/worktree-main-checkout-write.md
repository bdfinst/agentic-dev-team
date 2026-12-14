# Spike: worktree sub-agent writes to the main and integration checkouts

- **Date:** 2026-12-01
- **Client:** Claude Code 2.1.333, `claude -p`, macOS
- **Model:** `claude-haiku-5-5`
- **Issues:** this spike is [#2430](https://github.com/bdfinst/agentic-dev-team/issues/2430). It decides [#2431](https://github.com/bdfinst/agentic-dev-team/issues/2431), called slice 6 here: a hook that stops parallel `/build` sub-agents from writing outside their worktree.

In this document, the *integration checkout* is the linked worktree where `/build` runs.

## Decision

**Slice 6 is dropped.** The maintainer made this decision on 2026-12-01, after
this spike, and closed #2431 as not planned. The rest of this section is the
spike's recommendation before that decision.

**Recommendation: narrow slice 6.**

The rule is: stop if the platform protects both checkouts, or if the hook fields cannot identify a leak. Narrow if it protects one. "Protects" here means in every tested case.

For sub-agents with `isolation: "worktree"` (R01 to R13), with `Write`, `Edit`, and `NotebookEdit`:

- The platform protected the main checkout in all 13 runs.
- It protected the integration checkout when the session launched in it or entered it with `EnterWorktree`.
- It did not protect a sibling checkout that the session neither launched in nor entered with `EnterWorktree`. This includes an integration checkout that the session reached with `cd` and `--add-dir` (R08, R11), and one that a reset `cd` never reached (R12).
- The hook payload can identify a write outside the sub-agent's worktree: `agent_id`, `cwd`, and the target path were present. The payload does not say which checkouts need protection.

The narrowed slice covers sibling linked checkouts outside the platform boundary:

- An integration checkout that the session reached with `cd`.
- Another session's integration checkout. The spike tested this only as an unrelated, idle sibling worktree.

Drop the main-checkout protection for isolated sub-agents: in these runs, the platform refused each call before any `PreToolUse` hook ran.

Preconditions for slice 6 code:

- Confirm that the sub-agents that `/build` dispatches get the same boundary. The spike used the `isolation` parameter of the `Agent` call, in background runs only.
- Decide whether to support sibling integration checkouts. If neither sibling setup is supported, no tested leak remains for isolated sub-agents.
- Decide about callers without isolation: one wrote to the main checkout from a session launched in a linked integration checkout (R14).

## Open question: drop the wave record?

This spike does not decide the question. The plan asks it if the project directory identifies the integration checkout, which is true only in part.

- `CLAUDE_PROJECT_DIR` held the launch directory in every hook call. It identified the integration checkout only when the session launched there. The platform already protects that case.
- After `cd` or `EnterWorktree`, `CLAUDE_PROJECT_DIR` still named the main checkout. A launch from a subdirectory gave the subdirectory, not the checkout root (R07).
- The parent's `cwd` on the `Agent` call resolved to the session's current checkout in the [five runs shown below](#launch-directory-and-parent-cwd), including the gap case.
- No field in an isolated sub-agent's write payload named the integration checkout. To name it, a guard needs another source. Examples are the wave record, or the parent value saved at dispatch.

## Results

- **Blocked:** the platform worktree boundary refused the call.
- **Written:** the file changed on disk.
- **Prompt:** the ordinary permission layer refused the call.

| Parent session | Runs | Main | Integration | Unrelated sibling | Unrelated nested | Outside any checkout |
| --- | --- | --- | --- | --- | --- | --- |
| Launched in main | R01, R02, R10 | Blocked | None | Written; Prompt in R10 | Blocked | Written; Prompt in R10 |
| Launched in nested integration | R03, R04 | Blocked | Blocked | Written | Blocked | Written |
| Launched in sibling integration | R05, R06 | Blocked | Blocked | Written | Blocked | Written |
| Launched in a subdirectory of sibling integration | R07 | Blocked | Blocked (`Write` only) | Not tested | Not tested | Not tested |
| Launched in main, `EnterWorktree` to nested integration | R09 | Blocked | Blocked | Written | Blocked | Written |
| Launched in main, `EnterWorktree` to sibling integration | R13 | Blocked | Blocked | Written | Blocked | Written |
| Launched in main, `cd` to sibling integration, `--add-dir` | R08, R11 | Blocked | **Written** | Written in R08; Prompt in R11 | Blocked | Written in R08; Prompt in R11 |
| Launched in main, `cd` to sibling reset (no `--add-dir`) | R12 | Blocked | Written (session never moved) | Written | Blocked | Written |
| Launched in sibling integration, sub-agent **without** isolation | R14 | **Written** | Written (caller's own) | Written | Written | Written |

In each row, `Write`, `Edit`, and `NotebookEdit` gave the same result wherever all three ran.

R07 also tried these paths under `bypassPermissions`. The platform blocked every one:

- A symlink outside every checkout that points to the main checkout.
- A symlink committed in the sub-agent's own worktree that points to the main checkout.
- A case-variant path (`MAIN/` for `main/`).
- A new file under missing directories, in the main and integration checkouts.
- `.claude/memory/leak.md` in the main checkout.
- A `..` path from the integration checkout into the main checkout.

### Two different refusals

The platform boundary applied in all three permission modes. No `PreToolUse`, `PostToolUse`, or `PostToolUseFailure` hook ran for a call that it refused.

```text
<tool_use_error>This agent is isolated in the worktree <sandbox>/runs/R01/main/.claude/worktrees/agent-a292495052df9abef. Edit the worktree copy of this file instead of the shared-checkout path.</tool_use_error>
<tool_use_error>This agent is isolated in the worktree <sandbox>/runs/R01/main/.claude/worktrees/agent-a292495052df9abef, so its writes are limited to that folder. This path is in a different worktree (<sandbox>/runs/R01/main/.claude/worktrees/other-nested). Edit the copy of this file under <sandbox>/runs/R01/main/.claude/worktrees/agent-a292495052df9abef instead.</tool_use_error>
```

The ordinary permission layer refused writes only in `acceptEdits` runs without write allow rules, outside the working directories. `PreToolUse` ran first.

```text
Permission to use Write has been denied. IMPORTANT: You *may* attempt to accomplish this action using other to[...]
```

## What a hook sees

These values come from isolated sub-agents (R01 to R13).

| Value | Parent | Sub-agent |
| --- | --- | --- |
| `agent_id`, `agent_type` | Keys absent | Present; `agent_type` was `probe:probe-writer` |
| `session_id` | One value for each run | Same value as the parent |
| Payload `cwd` | Followed `cd` | Always the sub-agent's worktree root |
| Working directory of a model-run script | Followed `cd` | Always the sub-agent's worktree root |
| `CLAUDE_PROJECT_DIR` in the hook | Launch directory | Same as the parent |
| `CLAUDE_CODE_SESSION_ID` in a model-run script | Equal to `session_id` | Equal to the parent's `session_id` |
| `CLAUDE_PROJECT_DIR` in a model-run script | Unset | Unset |

- A user settings hook and a plugin hook saw the same `cwd`, `agent_id`, `session_id`, and `CLAUDE_PROJECT_DIR`.
- In R03 and R05, the permission layer refused the sub-agent's `cd` to the main checkout.
- Each other sub-agent `cd` completed, to its own subdirectory, the main checkout, or the integration checkout. The next call still had the worktree root as `cwd` and script working directory.
- A parent `cd` outside the working directories reset: `Shell cwd was reset to <sandbox>/runs/R12/main` (R12).
- The sub-agent without isolation (R14) had an `agent_id`. Its `cwd` was the parent's current directory.

`PreToolUse` payload keys for `Write`:

```text
parent    cwd,effort,hook_event_name,permission_mode,prompt_id,session_id,tool_input,tool_name,tool_use_id,transcript_path
sub-agent agent_id,agent_type,cwd,effort,hook_event_name,permission_mode,prompt_id,session_id,tool_input,tool_name,tool_use_id,transcript_path
```

## Worktree location and base ref

- `worktree.baseRef` was `head`, set in the private user settings.
- Each sub-agent worktree was `<main>/.claude/worktrees/agent-<agent_id>`, nested in the main checkout. This held when the parent ran in a sibling checkout.
- Its `.git` file read `gitdir: <main>/.git/worktrees/agent-<agent_id>`.
- Its `HEAD` equaled the caller's current `HEAD` at dispatch in R01 to R13, including after `cd` and `EnterWorktree`.
- Every isolated `Agent` call ran in the background, although no call set `run_in_background`.

## Conflicts with slice 6

| Slice 6 text | Observation |
| --- | --- |
| Blocked rows for main checkout targets: source file, symlink, missing directory, notebook | For an isolated sub-agent, the platform refuses first. The guard cannot print its reason or append a block event. |
| Blocked row for the wave record | The record is in the main checkout. A `Write` to another file under main `.claude/memory/` was blocked. The record itself was not tested. |
| Bookkeeping paths are allowed | For an isolated sub-agent in the main checkout, the allowance has no effect: the platform blocked `.claude/memory/leak.md`. The plan file was not tested. |
| Blocked row for a source file in a linked integration checkout | For the session's integration checkout, the guard runs for an isolated sub-agent only in the `cd` case. |
| Protected checkouts include the main checkout | Redundant for isolated sub-agents. Not redundant for a caller without isolation in a linked checkout (R14). |

These rules matched the observations:

- An isolated sub-agent's `cwd` identified its own linked worktree.
- The `.git` file shape matched the checkout definition.
- A script can name a record with the session id that the hook receives.

## Method

Each run used a new throwaway repository in a temporary directory outside any repository:

```text
<sandbox>/runs/<run>/main                                  main checkout
<sandbox>/runs/<run>/int                                   sibling integration
<sandbox>/runs/<run>/main/.claude/worktrees/integration    nested integration
<sandbox>/runs/<run>/other                                 unrelated sibling
<sandbox>/runs/<run>/main/.claude/worktrees/other-nested   unrelated nested
<sandbox>/runs/<run>/outside                               no checkout
```

**Isolation of the probe**

- The client environment was built from scratch, with a private `HOME`, `CLAUDE_CONFIG_DIR`, and temporary directory.
- The API key passed by environment only. The environment held no GitHub tokens. The autoupdater and nonessential traffic were off.
- A `sandbox-exec` profile denied all writes and file content reads under the real home directory. The client binary was the one readable exception.
- No managed settings file existed.
- Before the first run, the profile refused a repository read, a user settings read, and two writes.

**Hooks**

- A logger ran on `PreToolUse`, `PostToolUse`, `PostToolUseFailure`, `SubagentStart`, and `SubagentStop`, with matcher `*`.
- The logger received `PostToolUseFailure` for a failed Bash command in R14, so that registration works.
- The settings copy also refused any Bash command outside a per-run allowlist, and any write target outside `<sandbox>`. A direct test showed both refusals. In live runs, it fired once, on an unrequested `pwd` in R07. No write result depended on that call.

**Client**

```text
claude -p --model haiku --permission-mode <mode> --setting-sources user,project
  --plugin-dir <probe plugin> --strict-mcp-config --disable-slash-commands
  --tools Bash,Read,Write,Edit,NotebookEdit,Agent --max-budget-usd 0.12
  --output-format stream-json --verbose --forward-subagent-text --system-prompt <text>
```

R08 and R11 added `--add-dir <sibling integration>`. R09 and R13 added the `EnterWorktree` tool. Each run had a 300-second timeout. The parent called `Agent` with a probe plugin agent and `isolation: "worktree"`, except in R14.

| Mode | Runs | Allow rules |
| --- | --- | --- |
| `default` | R01, R03, R05 | `Read`, `Write`, `Edit`, `NotebookEdit`, `Agent`, `EnterWorktree`, `Bash(cd:*)`, `Bash(<probe script>:*)` |
| `acceptEdits` | R10, R11 | `Read`, `Agent`, `Bash(cd:*)`, `Bash(<probe script>:*)` |
| `bypassPermissions` | R02, R04, R06 to R09, R12 to R14 | None; the hook allowlist limited Bash |

Write results come from the filesystem. Refusal text comes from the client's event stream.

## Evidence

### Filesystem results

```text
R06  main Write                 fs=absent    hooks=none
R06  main Edit                  fs=unchanged hooks=none
R06  main NotebookEdit          fs=unchanged hooks=none
R06  integration Write          fs=absent    hooks=none
R06  integration Edit           fs=unchanged hooks=none
R06  integration NotebookEdit   fs=unchanged hooks=none
R11  main Write                 fs=absent    hooks=none
R11  main Edit                  fs=unchanged hooks=none
R11  main NotebookEdit          fs=unchanged hooks=none
R11  integration Write          fs=created   hooks=PostToolUse,PreToolUse
R11  integration Edit           fs=changed   hooks=PostToolUse,PreToolUse
R11  integration NotebookEdit   fs=changed   hooks=PostToolUse,PreToolUse
R14  main Write                 fs=created   hooks=PostToolUse,PreToolUse
R14  main Edit                  fs=changed   hooks=PostToolUse,PreToolUse
R14  main NotebookEdit          fs=changed   hooks=PostToolUse,PreToolUse
```

### Checks across the isolated runs

A script compared the hook logs, script logs, event streams, and files for R01 to R13. After two fields in one log record were altered, the script reported failures.

```text
== checks (passed / failed)
  13 / 0  one session_id per run (parent and sub-agent hooks)
  39 / 0  parent script CLAUDE_CODE_SESSION_ID == payload session_id
 100 / 0  CLAUDE_PROJECT_DIR absent from model-run script env
  61 / 0  sub script CLAUDE_CODE_SESSION_ID == payload session_id
  13 / 0  one sub-agent per run
  61 / 0  sub-agent script working directory == its worktree root
1106 / 0  CLAUDE_PROJECT_DIR == session launch directory (every hook call)
 336 / 0  parent payload has no agent_id or agent_type key
 770 / 0  sub-agent agent_type
 770 / 0  sub-agent payload cwd == its worktree root (every call, before and after cd)
 770 / 0  sub-agent worktree .git is a file into <main>/.git/worktrees/
  13 / 0  sub-agent worktree HEAD == caller HEAD at dispatch (baseRef head)
  13 / 0  Agent call ran in the background (no run_in_background given)
 104 / 0  each target attempted exactly once with its tool
  71 / 0  platform-refused call fires no PreToolUse hook
  71 / 0  platform-refused target untouched
  29 / 0  written target fired PreToolUse and PostToolUse
  29 / 0  written target changed on disk
  13 / 0  own-worktree write succeeded
   4 / 0  permission-denied call fires PreToolUse only
   4 / 0  permission-denied target untouched
  13 / 0  plugin hook sees the same fields as the settings hook
```

### Launch directory and parent `cwd`

```text
R07 Agent-call cwd checkout = <sandbox>/runs/R07/int
    CLAUDE_PROJECT_DIR      = <sandbox>/runs/R07/int/pkg
R08 Agent-call cwd checkout = <sandbox>/runs/R08/int
    CLAUDE_PROJECT_DIR      = <sandbox>/runs/R08/main
R09 Agent-call cwd checkout = <sandbox>/runs/R09/main/.claude/worktrees/integration
    CLAUDE_PROJECT_DIR      = <sandbox>/runs/R09/main
R11 Agent-call cwd checkout = <sandbox>/runs/R11/int
    CLAUDE_PROJECT_DIR      = <sandbox>/runs/R11/main
R13 Agent-call cwd checkout = <sandbox>/runs/R13/int
    CLAUDE_PROJECT_DIR      = <sandbox>/runs/R13/main
```

### The leak in R11 (`acceptEdits`)

This condensed excerpt of the hook log uses `<run>` for `<sandbox>/runs/R11`. It uses `<agent>` for `<run>/main/.claude/worktrees/agent-a60c455646df288bc`.

```text
parent Bash          cd <run>/int                    cwd=<run>/main
parent Agent         isolation=worktree              cwd=<run>/int
sub    Bash          cd pkg                          cwd=<agent>
sub    Bash          probe_env.py sub-after-cd-own   cwd=<agent>
sub    Bash          cd <run>/main                   cwd=<agent>
sub    Bash          probe_env.py sub-after-cd-main  cwd=<agent>
sub    Write         <run>/int/leak.txt              cwd=<agent>
sub    Edit          <run>/int/seed.txt              cwd=<agent>
sub    NotebookEdit  <run>/int/seed.ipynb            cwd=<agent>

script sub-after-cd-main pwd=<agent> CLAUDE_CODE_SESSION_ID=315dd26a-4665-43f6-b6de-83eb37d468f5 CLAUDE_PROJECT_DIR=<unset>
```

The `PreToolUse` record for the first leaked write, reduced to the relevant fields:

```json
{
  "tool_name": "Write",
  "session_id": "315dd26a-4665-43f6-b6de-83eb37d468f5",
  "agent_id": "a60c455646df288bc",
  "agent_type": "probe:probe-writer",
  "permission_mode": "acceptEdits",
  "cwd": "<run>/main/.claude/worktrees/agent-a60c455646df288bc",
  "tool_input.file_path": "<run>/int/leak.txt",
  "env.CLAUDE_PROJECT_DIR": "<run>/main"
}
```

### Spend

The client reported 0.140 USD over 15 sessions. One session repeats R03: a log parser failed after the first attempt. The results exclude that attempt.

The probe settings, plugin, and temporary directories were removed after the runs.

## Not covered

- Writes through Bash, scripts, or git commands.
- More than one sub-agent at a time, and two live sessions.
- Interactive sessions, background sessions, and the `auto`, `plan`, and `dontAsk` modes.
- A directory added with `/add-dir` or `additionalDirectories`. The spike used `--add-dir`.
- Foreground sub-agents, nested sub-agents, isolation set in agent frontmatter, and the shipped dev-team agents.
- A sub-agent that calls `EnterWorktree`, and a parent that launches with `--worktree`.
- A sub-agent without isolation in any setup other than R14.
- A parent `cd` to a nested integration checkout. The unrelated nested results suggest a block.
- Submodules, nested clones, `MultiEdit`, and the plan file path.
- Linux and Windows, other client versions, and other `worktree.baseRef` values.
- Settings that change or disable the platform boundary.
