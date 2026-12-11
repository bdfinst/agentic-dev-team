# Tool choice

How the `rest` profile prints the tool for each test type. Run it after SKILL.md step 3 confirms the roles. [tool-stacks](../tool-stacks.md) holds the tools. This file holds the procedure.

## Procedure

1. Take the stack key that step 2 detected, or the `--stack` key. The [stack detection](../tool-detection.md#stack-detection) table lists the keys.
2. Pick the section of tool-stacks that has that key as its name. A key with no section, such as `go`, uses the `cli` section. Read no other section.
3. Pick the applicable test types. A test type applies when its row in the [REST profile](../profiles/rest.md#test-types) cites a checklist item whose Side is a confirmed role. An item with the Side `both` decides nothing. A test type with no `suggested` row in the section is not applicable.
4. For each applicable test type, take its `suggested` row. Take no `alternative` row. Then apply the [stored choices](#stored-choices): a type with a stored or an unattended pick takes the row of that tool instead.
5. Check each distinct tool in those rows with `command -v <tool>`. A tool with no command of that name, such as a library, a jar, or a Docker image, counts as missing.
6. Print the [output](#output).
7. Run the [choice](#choice).

## Output

Print these parts in this order.

1. Two lines: `stack: <detected key>` and `tool stack: <section used>`.
2. The commands you ran, one line for each distinct tool: `$ command -v <tool> -> <result>`. The result is a path, or `not found`.
3. One table with the columns `Test type`, `Tool`, `Pin`, and `Mark`. It has one row for each applicable test type, in the order of tool-stacks. Copy the tool, the pin, and the mark from the row that step 4 took. Never write a mark that the row does not hold.
4. For each missing tool, one line: a hyphen, the tool, a colon, and the Install cell of its row, copied as written. Print each missing tool once, even when two test types use it. Print nothing for a tool that is present.

## Install commands

Print an install command. Never run it. Run no command except the `command -v` checks of step 5 of the procedure, of the [stored choices](#stored-choices), and of the [menu](#menu), and the `tool_preferences.py` commands.

## Stored choices

[tool-preferences](../tool-preferences.md) holds the file, the precedence, the commands, and the printed lines. Run this after step 3 of the procedure.

1. In an interactive run with `--choose-tools`, skip this section and run the [choice](#choice). The run reads no stored choice.
2. In an unattended run, run `command -v` for each tool of each applicable type that you have not run yet, in section order, and print each command as in the output. The detected tool of a type is the first of its rows that `command -v` found. An interactive run needs no detected tool here: the [menu](#menu) finds it.
3. Run the `resolve` command with one `--suggested` and one `--listed` value for each applicable type, and `--detected` for each type with a detected tool. Add `--unattended` in an unattended run.
4. An unattended run takes the `tool` of each type from the result. An interactive run takes the `tool` of each type whose `source` is `stored`, and the `suggested` tool of every other type. Step 4 of the procedure then takes the row of that tool for the type.
5. After the output, print the `unreadable` line when the file is unreadable, and one `not listed` line for each type whose `flag` is `stored-tool-not-listed`.
6. An interactive run with at least one type from the file prints the `reuse` line next. When every type is from the file, skip the choice: ask no question, run no menu, and [store](#store) nothing.
7. An unattended run prints one `tool source` line for each type next, and skips the choice. It stores nothing.

## Choice

The choice is stored for later runs, as [Store](#store) says. An unattended run skips the choice.

Run it after the output and the lines of the stored choices. Steps 5 to 7 of SKILL.md generate, run, and report exactly the rows of the final table.

### Fixed lines

Print these lines as written. Replace each `<...>` with the value it names.

| Name | Text |
| --- | --- |
| question | `Accept all, change some, or skip a type? Reply accept, change <types>, or skip <types>. Enter accepts all.` |
| not recognized | `Not recognized.` |
| fallback | `No valid answer. Using the suggested tools.` |
| menu prompt | `Pick a number or name a tool.` |
| menu fallback | `No valid answer. Using the suggested tool: <tool>.` |
| warning | `warning: <tool> is not installed.` |
| no install command | `no install command known` |
| legend | `unverified: no recorded run of this tool passed the clean input and failed the planted defect.` |
| skipped | `not applicable: <test type> (skipped by user)` |

### Choice procedure

1. Print the question once.
2. Read the answer. Enter or `accept` keeps every row. `change <types>` or `skip <types>` names one or more test types of the table, written as in the table and separated by a comma and a space. Any other answer is not recognized.
3. When an answer is not recognized, print `not recognized` and the question once more. Enter accepts all on that second ask too. When the second answer is not recognized, print `fallback`, keep every row, and ask nothing more.
4. For each type in `change <types>`, in the order given, run the [menu](#menu).
5. For each type in `skip <types>`, remove its row from the table. The type gets no test and no pipeline command.
6. After a `change` or a `skip` answer, print the final table in the same columns as the first table, in the same order, with the changed rows and without the skipped rows. Print the `legend` line under it when any row has the mark `unverified`. Then print one `skipped` line for each skipped type. Pass each `skipped` line to the report of step 7 as a row for that type with the status `not applicable` and the reason `skipped by user`. It is not a test status, so it feeds no result.
7. [Store](#store) the final table.

### Menu

1. Take the rows of the type from the section you read. Run `command -v <tool>` for each of their tools that you have not run yet, and print each command as in the output.
2. The detected tool is the first tool of those rows that `command -v` found. The suggested row comes first, then the alternative rows in section order. There is no detected tool when none was found.
3. Print the type, a colon, and a table with the columns `No.`, `Tool`, `Pin`, `Mark`, and `Note`. Number the rows from 1 in this order: the detected tool, then the suggested tool, then the alternatives. Print a tool once. When the detected tool is the suggested tool, it is the first row. With no detected tool, the suggested tool is the first row.
4. Copy `Tool`, `Pin`, and `Mark` from the row, as in the first table. `Note` is `detected` for the detected tool, `suggested` for the suggested tool, and `detected, suggested` for a tool that is both. It is empty for the others.
5. Print the `menu prompt` and read the answer. A number of a row picks that row. One word picks the tool of that name. Any other answer, such as an empty answer, a number with no row, or two words, is not recognized.
6. When the answer is not recognized, print `not recognized` and the `menu prompt` once more. When the second answer is not recognized, print `menu fallback` with the suggested tool, and use it.

### Chosen tool

Apply these rules to each tool that a pick, a name, or a fallback gives.

1. A tool with a row for this type in the section you read keeps the Pin and Mark of that row.
2. Any other tool is used as named, with the Pin `-` and the Mark `unverified`. This includes a tool that tool-stacks does not list.
3. Run `command -v <tool>` unless you have run it. When the result is `not found`, print the `warning` line. Then print one install line, as in the output: the Install cell of the first row of the section that names the tool, or `no install command known`. Print no install line for a tool that has one already.

### Store

Run this only in an interactive run, after the choice. Run the `write` command with `--stack <the key on the stack line>` and one `<test type>=<tool>` word for each row of the final table. A skipped type has no word, so a rerun asks the accept, change, or skip question again, and the stored types keep their tools. When the command prints `"written": false`, print the `not stored` line. Never pass `--replace-unreadable`.
