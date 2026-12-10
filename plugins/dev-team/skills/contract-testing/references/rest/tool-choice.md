# Tool choice

How the `rest` profile prints the tool for each test type. Run it after SKILL.md step 3 confirms the roles. [tool-stacks](../tool-stacks.md) holds the tools. This file holds the procedure.

## Procedure

1. Take the stack key that step 2 detected, or the `--stack` key. The [stack detection](../tool-detection.md#stack-detection) table lists the keys.
2. Pick the section of tool-stacks that has that key as its name. A key with no section, such as `go`, uses the `cli` section. Read no other section.
3. Pick the applicable test types. A test type applies when its row in the [REST profile](../profiles/rest.md#test-types) cites a checklist item whose Side is a confirmed role. An item with the Side `both` decides nothing. A test type with no `suggested` row in the section is not applicable.
4. For each applicable test type, take its `suggested` row. Take no `alternative` row.
5. Check each distinct tool in those rows with `command -v <tool>`. A tool with no command of that name, such as a library, a jar, or a Docker image, counts as missing.
6. Print the [output](#output).

## Output

Print these parts in this order.

1. Two lines: `stack: <detected key>` and `tool stack: <section used>`.
2. The commands you ran, one line for each distinct tool: `$ command -v <tool> -> <result>`. The result is a path, or `not found`.
3. One table with the columns `Test type`, `Tool`, `Pin`, and `Mark`. It has one row for each applicable test type, in the order of tool-stacks. Copy the tool, the pin, and the mark from the `suggested` row. Never write a mark that the row does not hold.
4. For each missing tool, one line: a hyphen, the tool, a colon, and the Install cell of its row, copied as written. Print each missing tool once, even when two test types use it. Print nothing for a tool that is present.

## Install commands

Print an install command. Never run it. Run no command except the checks in step 5 of the procedure.
