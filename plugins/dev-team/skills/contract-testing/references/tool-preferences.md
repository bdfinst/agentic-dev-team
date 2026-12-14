# Tool preferences

How the `rest` profile stores the tool that the user chose for each test type, and how a later run reuses it. [tool-choice](rest/tool-choice.md) holds the procedure that calls these rules. The script `tool_preferences.py` applies them, so you do not work them out by hand. Run it as `python3 "${CLAUDE_PLUGIN_ROOT}/skills/contract-testing/scripts/tool_preferences.py" <command>`. Every command prints one JSON object.

## The file

The skill keeps the choices in `.claude/contract-testing-preferences.json`, in the target repo. Version 1 of the schema is:

```json
{"version": 1, "stack": "node", "choices": {"Spec lint": "tool-a", "Provider fuzzing": "tool-b"}}
```

- `version` is the integer `1`.
- `stack` is the stack key of the run that stored the choices.
- `choices` maps a test type to the tool that the user chose for it. A skipped type has no entry.
- A tool and a stack key are plain tokens: a letter or digit first, then letters, digits, `.`, `_`, or `-`.
- A reader ignores any other top-level key.

## Commands

| Command | What it does | Exit codes |
| --- | --- | --- |
| `read [--file <path>]` | Prints the `status`, the `stack`, and the `choices` of the file. | 0 for `ok` or `missing`. 1 for `unreadable`. |
| `write --stack <key> [--file <path>] '<test type>=<tool>' ...` | Stores the choices in a temporary file, then replaces the target. It refuses to replace an unreadable file and prints `"written": false`. | 0 when it wrote the file. 1 when it refused or cannot write. |
| `resolve [--file <path>] [--unattended] --suggested '<test type>=<tool>' ... [--detected '<test type>=<tool>' ...] --listed '<test type>=<tool>,<tool>,...' ...` | Prints the `preferences` status and, for each `--suggested` type in that order, the `tool`, its `source`, whether to `ask`, and a `flag`. | 0 for `ok` or `missing`. 1 for `unreadable`, and it still prints every choice. |

All three commands exit 2, with nothing on stdout, for a usage fault: a value with a control character or text that a pipeline expands, a tool or stack key that is not a plain token, or a type with no `--suggested` or `--listed` value.

Pass one `--listed` value for each type: every tool that the stack section of [tool-stacks](tool-stacks.md) lists for it, as `suggested` or `alternative`. Pass one `--detected` value for each type that has a tool on the PATH: the first tool of the type that `command -v` found, in section order.

Never pass `--replace-unreadable`. It is the only way a command changes an unreadable file, and this skill never does.

## Precedence

For each test type, take the first of these:

| Source | The tool |
| --- | --- |
| `stored` | The tool in the file, when the stack section still lists it. |
| `detected` | The first listed tool that `command -v` found. |
| `suggested` | The `suggested` row of the stack section. |

| Stored | Detected | Suggested | Tool | Source |
| --- | --- | --- | --- | --- |
| tool-a | tool-b | tool-c | tool-a | `stored` |
| none | tool-b | tool-c | tool-b | `detected` |
| none | none | tool-c | tool-c | `suggested` |

An interactive run asks about a type only when its source is not `stored`. An unattended run asks about no type.

## A tool the section no longer lists

A stored tool that the stack section no longer lists is dropped. The type then takes the detected tool, or the suggested tool, and `resolve` sets its `flag` to `stored-tool-not-listed` and its `storedTool` to the dropped tool. Print the `not listed` line for it. An interactive run asks about the type again. An unattended run asks nothing and names the new source.

## An unreadable file

A file is `unreadable` when it cannot be read as text, is not valid JSON, is not an object, has a `version` other than `1`, or has a field of the wrong type or an unsafe value. An absent file is `missing`, which is not a fault.

- Print the `unreadable` line with the `reason` that the command gave.
- Trust nothing in the file, and never change it: it stays byte-identical.
- An interactive run asks about every type, as a first run does. Then it tries to store the choices. The store is refused, so print the `not stored` line.
- An unattended run uses the detected tool, then the suggested tool, and names each source. It stores nothing.

## The force flag

`--choose-tools` makes an interactive run ask about every type, as a first run does, even when a stored choice exists. The run reads no stored choice. It stores the answers afterward and replaces the old entries. An unattended run asks nothing, so the flag has no effect on it.

## What the run prints

Print these lines as written. Replace each `<...>` with the value it names.

| Name | Text |
| --- | --- |
| reuse | `Reusing tool choices from .claude/contract-testing-preferences.json. Add --choose-tools to choose again.` |
| unreadable | `Tool preferences in .claude/contract-testing-preferences.json are unreadable (<reason>). The file is unchanged.` |
| not listed | `Stored tool <tool> is not listed for <test type> on this stack.` |
| not stored | `Tool choices not stored: .claude/contract-testing-preferences.json is unreadable and unchanged.` |
| tool source | `tool source: <test type>: <tool> (<source>)` |

- **A rerun.** When the file holds a tool for at least one type, print the `reuse` line once. It names the stored file and the force flag. When the file holds a tool for every applicable type, ask nothing about tools. Otherwise ask only the accept, change, or skip question of [tool-choice](rest/tool-choice.md#choice).
- **A skipped type.** The file holds no entry for a skipped type. A rerun asks the accept, change, or skip question again, and the stored types keep their tools.
- **The report.** An unattended run prints one `tool source` line for each applicable test type, in table order, with `stored`, `detected`, or `suggested` as the source. Pass these lines to the report of step 7, which prints them directly under the status table. An interactive run asks, so it prints no `tool source` line.
