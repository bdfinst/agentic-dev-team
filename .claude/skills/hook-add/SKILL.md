---
name: hook-add
description: >-
  Add a new hook to the dev-team plugin. Interviews for its event, matcher,
  name, and disposition, then scaffolds the hook, its unit test, both
  registrations, and its gate-test rows, and proves the channel gate can fail.
  Use when the user says "add a hook", "new hook", or "scaffold a hook" for
  this repo.
argument-hint: "[hook name]"
user-invocable: true
allowed-tools: Read, AskUserQuestion, Bash(python3 .claude/skills/hook-add/scripts/hook_add.py *)
---

# Add a dev-team hook

Role: worker. A script does the writing. You collect the request, run the
script, and report what it prints. You do not write hook code, edit a
registration file, or edit a gate table yourself.

## Arguments

An optional hook name. Ask for every other value in step 1.

## Constraints

- Be concise: report each command's result in a line or two.
- Run the three calls below and no other command, from the repository root.
- Never edit a file the script owns to get past a refusal.
- The contract a hook honors is in
  [`docs/python-hook-contract.md`](../../../docs/python-hook-contract.md). Point
  the user to it for the hook body; do not restate it.

## 1. Interview

Ask for each value the user has not already given.

| Value | Accepted |
| --- | --- |
| Event | `PreToolUse` or `PostToolUse` |
| Matcher | The tool-name pattern, for example `Bash` or `Edit\|Write`; not empty, and no single quote (ask for another if it has one) |
| Name | A snake_case identifier, without `.py` |
| Disposition | `advisory` (warns) or `blocking` (stops the call) |
| User remedy | Blocking only: whether the block reason names a way to lift the guard, yes or no |

A user remedy is a way to switch the guard off, for example an environment
variable. When it is yes, pass `--user-remedy` to `check` and `scaffold`; the
block then tells the model to ask the user. Never pass it for an advisory hook.

## 2. Check

```bash
python3 .claude/skills/hook-add/scripts/hook_add.py check --name <name> --event <event> --matcher '<matcher>' --disposition <disposition> [--user-remedy]
```

`check` writes nothing. It prints `OK`, or `REFUSED <cause code>: <detail>
[reason=<token>]` on stderr and exits non-zero. On a refusal, show the line to
the user unchanged and stop. Offer a new request only for `invalid-name`,
`invalid-matcher`, `unsupported-event`, and `duplicate-hook`, which the user can
correct, for example with another name. For any other cause code, the repository
is the problem or the request is out of scope; do not work around it.

| Cause code | Say |
| --- | --- |
| `invalid-name` | The name cannot be used; ask for another. |
| `invalid-matcher` | The matcher cannot be empty; ask for another. |
| `unsupported-event` | Only `PreToolUse` and `PostToolUse` are supported. |
| `duplicate-hook` | The hook, its test, a registration, or a gate row already exists; ask for another name. |
| `no-shared-hook-library`, `unknown-plugin` | Only `dev-team` can be scaffolded. |
| `unsupported-filter` | An `if` filter is not supported. |
| `registry-unparseable` | A registration file or gate table is not in a shape the script can edit safely. Name the file from the detail. |

## 3. Scaffold

```bash
python3 .claude/skills/hook-add/scripts/hook_add.py scaffold --name <name> --event <event> --matcher '<matcher>' --disposition <disposition> [--user-remedy]
```

It prints `OK scaffolded <name>` and the files it wrote. It plans every file
first, so a refusal writes nothing. When a write fails it restores every file.
If it prints `these files were left changed:`, report that list to the user and
stop.

## 4. Prove

```bash
python3 .claude/skills/hook-add/scripts/hook_add.py prove --name <name> --event <event> --disposition <disposition>
```

`prove` breaks the new hook's channel, requires its gate to fail, restores the hook, and
requires the gate to pass. Report success only when stdout holds a line that
starts with `PROOF:`. On `NOT PROVEN:` show the message and stop; the hook file
is back as it was. On `FAILED ...; these files were left changed:`, report the
paths and stop.

If a run is killed, the hook can be left broken with a `.prove-backup` file
beside it. The next `prove` or `scaffold` restores it before it writes, but only
when the hook is still in its broken form. If you edited the hook since, that
run deletes the backup and leaves your edits.

## 5. Hand back

Output: the files the scaffold wrote, and the `PROOF:` line. Tell the user the
hook body and its placeholder warning or block reason are placeholders, and that
the contract linked above governs the real one.
