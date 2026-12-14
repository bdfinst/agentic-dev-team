# Python hook contract

Phase 0 deliverable of the bash → Python hook migration ([#572]). Every
Python hook that ships with the `dev-team` plugin MUST honor this contract
byte-for-byte. During the migration (Phases 1–3), the parity harness at
`plugins/dev-team/tests/hooks/parity/` mechanically enforced the contract. For
each hook, the harness ran the `.sh` and the `.py` against identical
`(stdin, env, argv, initial-tree)` fixtures. It asserted equal stdout, exit
code, normalized stderr, and side-effect tree. Every hook is now Python-only,
and the team retired the parity harness ([ADR 0015]). The pytest files
`plugins/dev-team/tests/hooks/test_*.py` now enforce the contract.

The contract mirrors the Claude Code hook payload conventions that the bash
hooks already use. Nothing here is Python-specific except the authoring rules
at the bottom.

---

## stdin

Claude Code launches hooks with a JSON blob on stdin. The shape is the same
PreToolUse / PostToolUse / SessionStart / UserPromptSubmit / Stop payload that
the bash hooks already parse. All fields are optional from the hook's point of
view. A well-behaved hook silently passes when a field it needs is missing,
rather than crashing.

Canonical shape (a PreToolUse payload; `tool_response` is PostToolUse only,
`prompt` is UserPromptSubmit only):

```json
{
  "session_id": "<uuid>",
  "hook_event_name": "PreToolUse",
  "cwd": "/abs/path/to/project",
  "permission_mode": "default",
  "effort": "<effort>",
  "prompt_id": "<uuid>",
  "tool_use_id": "toolu_...",
  "tool_name": "Bash",
  "tool_input": {
    "command": "dotnet stryker ..."
  },
  "tool_response": {
    "exitCode": 0,
    "stdout": "...",
    "stderr": "..."
  },
  "transcript_path": "/abs/path/to/transcript.jsonl",
  "prompt": "the user prompt (UserPromptSubmit only)"
}
```

Verified on Claude Code 2.1.335 with a logging PreToolUse hook under
`claude -p`, in the `default`, `acceptEdits`, `dontAsk`, and `plan` modes
(`bypassPermissions` is not tested). Every PreToolUse payload carried
`cwd`, `effort`, `hook_event_name`, `permission_mode`, `prompt_id`,
`session_id`, `tool_input`, `tool_name`, `tool_use_id`, and `transcript_path`.

- `agent_id` and `agent_type` are present only when the tool call comes from
  inside a subagent. In the main session both keys are absent. Observed on
  2.1.335 for both `general-purpose` and plugin subagents. `agent_type` is
  the subagent's name, and a plugin agent keeps its plugin prefix
  (`dev-team:architect`, not `architect`). Strip the prefix before you match
  against a bare agent name.
- `scratchpad_dir` is not always present. Do not require it.

- Read stdin with `sys.stdin.read()` once. Do not use `readline()`. Payloads
  may span multiple lines, and future events may embed newlines in string
  values.
- Parse with `json.loads`. Malformed input MUST NOT crash the hook.
  Treat it as advisory or silent-pass, depending on the hook's contract.
- Empty stdin (`""`) is a valid input for every hook. A hook that has
  nothing to do returns 0 with empty stdout.

## stdout

On `PreToolUse` and `PostToolUse`, the model never sees exit-0 plain text.
This plugin reaches the model on those two events only through
`hookSpecificOutput.additionalContext`, `permissionDecisionReason`, and a block
`reason`.

Source: [Claude Code hooks reference](https://code.claude.com/docs/en/hooks.md).

- On exit 0, write nothing, or write one JSON object and one newline. Do not
  write plain text, a second object, or ANSI color escapes.
- Do not call `print` or `sys.stdout.write` in a `PreToolUse` or `PostToolUse`
  hook. Write through the helpers in `hooks/lib/hook_output.py`: `advise` and
  `emit_advice` for a warning, `emit_json` for other JSON, and `block()` for a
  block ([Warnings](#warnings)). The ban covers stdout only. It does not ban
  writes to stderr.
- `test_hook_warning_channels.py` enforces the ban by source scan. Every direct
  stream write in a registered hook must match a row of its exempt table by
  hook, function, stream, and the start of the written text. The classes of
  exempt write are:
  - Protocol JSON, written through `emit_json`. It has no direct write.
  - The `bash_regulator.py --explain` command line, on stdout.
  - The fallback `block()` in `stryker_xunit_shim_guard.py`, on stdout and
    stderr.
  - Stderr diagnostics about the hook's own failure.
  - The telemetry consent notice, on stderr.
- Encoding is UTF-8. On Windows, do not rely on the code-page default. Set
  `PYTHONIOENCODING=utf-8` in the hook when it cannot afford mojibake.

The JSON fields that this plugin writes:

| Field | Reaches | Written by |
| ----- | ------- | ---------- |
| `hookSpecificOutput.additionalContext` | The model | `advise` and `emit_advice` |
| `systemMessage` | The developer, not the model | `emit_advice`, for a finding marked for the user |
| `hookSpecificOutput.permissionDecision` and `permissionDecisionReason` | The decision on a `PreToolUse` call, with its reason | `bash_regulator.py` |
| `decision: "block"` and `reason` | The model, on `PostToolUse` | `mutation_gate.py` |
| `hookSpecificOutput.updatedInput` | The tool call itself | `subagent_skill_context.py` |

### Warnings

A hook that warns the model collects each finding with `advise` and writes them
once at the end with `emit_advice`:

```python
from hook_output import advise, emit_advice

advise(
    "PostToolUse",
    ["WARN: widget.js mutates its argument."],
    once_key=f"{path}:array-mutation",
    payload=payload,
)
emit_advice()
```

- `advise(event, lines, once_key=None, notify_user=False, *, payload=None,
  daily=False)` queues one finding. It returns `True` when it queued the
  finding and `False` when suppression dropped it. `event` is the hook event
  that fires.
- `emit_advice()` writes every queued finding as one JSON object, and writes
  nothing when none is queued.
- `emit_json(payload)` writes one JSON object and one newline. Use it for JSON
  that is not a warning, such as a permission decision or a block `reason`.

Delivery rules:

- **Envelope.** The object holds `hookSpecificOutput.hookEventName`, which is
  the firing event, and the findings joined by newlines in
  `hookSpecificOutput.additionalContext`. It sets no permission decision.
- **Cap.** `additionalContext` stays under 10,000 characters. Over the cap,
  whole findings stay in order until the next finding no longer fits. A first
  finding that alone exceeds the cap is shortened. The last line states what
  the cut removed.
- **`systemMessage`.** Only a finding that `advise` marks with
  `notify_user=True` sets it. It holds those findings, under the same cap.
- **Suppression.** With `once_key`, a finding repeats at most once for each
  session and agent id. Build the key from what makes the finding new: the
  command for a per-command warning, and the file and the finding for a
  per-file warning. With `daily=True`, the finding repeats at most once for each
  UTC day, whatever the session or agent. `advise` reads the session id, agent
  id, and `cwd` from `payload`.
- **Lost state.** Suppression state lives under `.claude/memory/hook-advice/`.
  State that cannot be read or written never suppresses a warning.
- **A run that blocks.** `block()` appends the queued findings to stderr only.
  Stdout stays the block message.

## Exit codes

| Code | Use |
| ------ | ----- |
| `0` | Pass, or reply with one JSON object on [stdout](#stdout) |
| `1` | Failure. Does not block |
| `2` | Block. [stderr](#stderr) carries the reason |
| `≥ 3` | Reserved for the hook's own consumers. Does not block |

Exit codes other than 0 and 2 do not block.

Claude Code has two exceptions. This plugin relies on neither:

- A hook registered with `onFailure: "block"` blocks on any of these codes.
  This plugin registers no hook with that setting.
- On Windows without Git Bash, a shell-form `PreToolUse` command hook that
  fails can block.

Valid JSON on stdout takes precedence over the exit code. A hook that blocks
through JSON, such as `mutation_gate.py`, exits 0. A hook that blocks through
stderr, such as `pre_tool_guard.py`, exits 2.

Source: [Claude Code hooks reference](https://code.claude.com/docs/en/hooks.md),
checked 2026-12-01.

### `pre_tool_guard.py` path matching

- Registered for `Write` and `Edit`. `NotebookEdit` is not covered. The path
  comes from `tool_input.file_path` or `path`.
- A `blocked_paths` pattern matches the file name and the whole lowercased
  repo-relative path, directories included, and `*` crosses `/`. Backslashes
  count as `/` on every platform. The defaults block `.env`, `.env.*`, key and
  token files, and any path with `credential` or `secret` in it, such as
  `config/secrets/prod.yml`. A path outside the repo root stays absolute. A
  path counts as inside the root when it is inside lexically or after symlinks
  resolve on both sides.
- The path and its fully resolved target are both judged, for `blocked_paths`
  and for `warn_paths`. Either blocks, and either warns. A symlinked file or
  parent directory cannot hide a sensitive path. The freeze scope lock is the
  exception: it matches the lexical path only.
- Two exemptions exist, and only these two:
  - `.env.example` skips the `.env` and `.env.*` patterns.
  - A file with a source suffix (`py`, `pyi`, `ts`, `tsx`, `js`, `jsx`, `mjs`,
    `cjs`, `java`, `kt`, `go`, `rb`, `cs`, `rs`, `php`, `swift`, `c`, `cc`,
    `cpp`, `h`, `hpp`) under a source root (`src/`, `lib/`, `app/`, `pkg/`,
    `internal/`, `cmd/`, `tests/`, `test/`, `spec/`) skips every word pattern,
    meaning one shaped `*word*`, such as `*secret*` or `*password*`. Directory
    parts count. `src/auth/credential_store.py` and
    `internal/secrets/manager.go` pass, with the warning `secret-like path
    allowed as source: <path>`. `config/secrets.py`, a root `secrets.ts`, and
    `secrets.sh` block.
- The project root is the payload `cwd` when a `.git` entry sits directly under
  it. Otherwise one `git rev-parse --show-toplevel` call, limited to 3 seconds,
  gives the root. A relative `file_path` is judged from `cwd`. When no root
  results (not a repo, a failed or slow lookup), the hook applies no source
  exemption.
- The exemption warning names the path that earned the exemption, which can be
  the symlink target.
- Accepted limits of this design:
  - A source file under a source root skips word patterns in its directory
    parts too, so `src/secrets/anything.py` passes.
  - Backslashes count as `/` on every platform, so a POSIX file name that holds
    a literal backslash is judged as a path.
  - Source suffixes and source roots match in lowercase, so `SRC/App.PY`
    matches too.
- The block message and the boundary event name the real tool (`Write` or
  `Edit`).
- `hooks/guards.json` repeats `_DEFAULT_BLOCKED` and `_DEFAULT_WARN`. A test
  keeps them equal.
- A `warn_paths` pattern matches both the repo-relative path and the absolute
  path. Claude Code sends an absolute `file_path`.
- The hook does not check `Bash` writes.

## Environment variables

Hooks MAY read the following environment variables. Claude Code or the
plugin's own settings.json sets them:

- `CLAUDE_PROJECT_DIR` — absolute path to the project root. When writing to
  plugin-owned side-effect trees, prefer `artifact_paths.project_root()`. The
  trees are `.claude/memory/`, `.claude/metrics/`, `.claude/plans/`,
  `.dev-team-reports/`, `.telemetry/`, and `.claude/hooks/`. The function
  resolves the git root via `git rev-parse --show-toplevel`. It falls back to
  the start directory or `os.getcwd()`. It does not read `CLAUDE_PROJECT_DIR`.
  The `.claude/hooks/` tree (issue #1904 item 10) holds plugin **runtime
  state** files. `/freeze`, `/unfreeze`, `/careful`, and `/guard` write them.
  `pre_tool_guard.py` and `destructive_guard.py` read them back
  (`freeze-state.json`, `careful-state.json`). It is NOT operator-authored
  hook code, despite the name collision with the top-level `hooks/` directory
  that plugin authors do own.
- `CLAUDE_PLUGIN_ROOT` — absolute path to the installed plugin. The write
  guards expand it in a Bash command to recognize a sanctioned writer script.
  When it is unset, they block a writer call that names the variable.
- `CLAUDE_TOOL_NAME` — name of the tool being invoked (`Bash`, `Edit`, …).
- `CLAUDE_SESSION_ID` — current session UUID. The UUID is also on stdin, but
  Claude Code sets this env var for hooks that do not parse stdin.
- `CLAUDE_CODE_SESSION_ID` — current session UUID that Claude Code sets for
  tool commands. A script that a skill runs (not a hook) reads it first, then
  `CLAUDE_SESSION_ID`, to put a `session_id` on a metrics row.
- `MUTATION_SMOKE_GATE_SKIP` — hook-specific escape hatch (see the
  smoke-gate hook).
- `DEV_TEAM_FEATURE_RECORD_GUARD` — escape hatch for `feature_record_guard.py`.
  The value `off` (case-insensitive) allows every plan and spec write. The
  hook warns the model and the developer once for each session.
- `DEVTEAM_POST_LINT` — opt-in switch for `post_lint.py`. The hook does nothing
  unless the value is `1`.
- `DEVTEAM_POST_LINT_TIMEOUT` — seconds `post_lint.py` waits for ESLint, above
  0 and at most 600. Any other value gives the 10-second default.
- `DEVTEAM_LINT_TYPED` — `post_lint.py` sets it to `0` for the ESLint process it
  starts, so typed lint rules do not run in the hook. It does not read it.
- `DEV_TEAM_VERSION_CHECK_CACHE_DIR` — overrides `version_check.py`'s daily
  cache directory (default `/tmp`). This is a test-only escape hatch (#1574).
  It lets pytest give each worker or run its own cache path instead of racing
  on the one real, shared `/tmp` file. Production callers never set it.

A hook MUST NOT depend on any variable not listed here without adding the
variable to this doc. That rule keeps parity fixtures reproducible across
macOS + Linux + Windows Git Bash.

## stderr

On exit 2, stderr is the block reason.

The exception: if stdout is also JSON that makes a blocking decision, Claude
Code uses the reason in that decision.

Source: [Claude Code hooks reference](https://code.claude.com/docs/en/hooks.md),
checked 2026-12-01.

To block, return `block()` from `hooks/lib/hook_output.py`. A hook puts
`hooks/lib` on `sys.path` before it imports `hook_output`:

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

from hook_output import block


def main() -> int:
    return block(["[BLOCK] Write to '.env' is not allowed."])
```

- `block()` writes the message to stderr and returns `2`.
- Only `stryker_xunit_shim_guard.py` defines a local `block()`. It is the
  fallback for when `hooks/lib` cannot be imported.
- By default, `block()` also writes the message to stdout. Pass `stdout=False`
  to write to stderr only.
- Start the first line of a new block message with `[BLOCK]`. Existing hooks
  whose message starts with `BLOCKED:` do not need to change.
- Pass `user_remedy=True` when the message names a way past a guard that needs
  a user decision. Stderr then ends with
  `Ask the user. Do not lift this guard yourself.`

On exit 0, write diagnostics about the hook's own failure to stderr. Examples
are filesystem errors and JSON parse warnings on degenerate inputs. On
`PreToolUse` and `PostToolUse`, the model does not see them. Do not use stderr
to warn the model on exit 0. Call `advise` instead ([Warnings](#warnings)).

## Python authoring rules

- **Stdlib-only.** Zero third-party imports. Every dependency the hook
  needs is in Python 3.10's stdlib: `argparse`, `dataclasses`, `hashlib`,
  `json`, `os`, `pathlib`, `re`, `shlex`, `shutil`, `signal`, `subprocess`,
  `sys`, `tempfile`. No `requirements.txt` for shipped hooks. The plugin
  ships to users who cannot `pip install` on their machines.
- **Target Python 3.10+** (ADR 0031). `match/case` and `X | None` unions
  are allowed. `from __future__ import annotations` is fine for type-hint
  delay.
- **CLI with argparse** when a hook takes arguments. Otherwise, read stdin
  and dispatch on JSON fields.
- **Tests: pytest.** Unit tests live under `plugins/dev-team/tests/hooks/`
  (per-hook file). The `.sh`↔`.py` parity harness once lived under
  `plugins/dev-team/tests/hooks/parity/`. The team retired it once every hook
  shipped as Python-only ([ADR 0015]). `test_*.py` is the coverage source of
  truth.
- **Lint: ruff.** Type-check optional (`mypy` is not on the CI critical
  path).
- **`main() -> int`** returns the exit code. A trailing shim runs the hook
  through `guarded` (`hooks/lib/hook_runner.py`):
  `if __name__ == "__main__": sys.exit(guarded(main, "<hook name>"))`.
  `guarded` records a crash as a `fail-open` event in `boundary-events.jsonl`,
  then re-raises. Pass `on_error=0` for a hook that exits 0 on any failure.
  Do not write a top-level `except Exception` for that. The guard never
  changes output or exit code, and a hook still runs when `hook_runner`
  cannot be imported: each hook imports it in a `try` and falls back to a
  wrapper that records nothing.
- **Failed-open catches.** A catch that lets the action through where a gate
  would have blocked (an import fallback, unreadable gate state, a failed
  probe, an unreadable payload in a hook that can block) calls
  `queue_fail_open("<rule id>")` and keeps its behavior. The rule ID is a
  lowercase dash-separated token such as `import-fallback`,
  `gate-state-unreadable`, `probe-failed`, `payload-unreadable`, or
  `internal-error`. `read_stdin_json(gate=True)` queues `payload-unreadable`.
  Pass `gate=True` only where the hook can block and an unreadable payload
  lets the action through; a hook that blocks only in some mode passes it only
  in that mode. `read_stdin_json` returns None, and does not raise, for input
  that is not valid UTF-8 or is JSON nested too deep. An import fallback queues
  from inside the stand-in, and only when the stand-in switches the gate off:
  a stand-in that still blocks, and a run that never reaches the stand-in,
  record nothing. Never put an exception message, command text, or path in a
  rule ID. Best-effort I/O and deliberate fail-closed catches record nothing.
- **Signal handling.** Long-running hooks (like the mutation-testing
  wrapper's status loop) MUST register SIGINT/SIGTERM handlers that flush
  their state before exit. See `plugins/dev-team/skills/mutation-testing/scripts/csharp_stryker_net_wrapper.py`.
- **Cross-platform.** Use `pathlib.Path`, never string concatenation for paths.
  Never use `subprocess.run(..., shell=True)` unless the command is a static
  literal. Otherwise, quote arguments through `shlex.quote`. `subprocess.run`
  behaves identically on all three platforms. `bash -c` does not.
- **Privacy boundary.** Persist tokens, dollars, model IDs, or hashes —
  never prompt text, code, file paths, or tool payloads. Mirror
  `hooks/lib/cost_meter.py`'s posture.

## References

- [`#572`](https://github.com/bdfinst/agentic-dev-team/issues/572) — the
  migration epic.
- [ADR 0015](adr/0015-bash-removal-complete.md) — the migration's
  completion; retires the parity harness referenced above.
- `plans/cached-inventing-wave.md` — Phase 0 architectural context.
- `plugins/dev-team/hooks/lib/cost_meter.py`,
  `plugins/dev-team/hooks/lib/build_knowledge_index.py`,
  `plugins/dev-team/hooks/lib/telemetry_report.py` — reference Python
  hook implementations (already in production).
