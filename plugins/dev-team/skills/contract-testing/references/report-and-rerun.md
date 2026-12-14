# Report and rerun

SKILL.md steps 5, 6, and 7 follow the rules here. This file is the only place that defines the report layout, the test statuses, the result rollup, the write boundary, the rerun rules, and the lint-failure stop that comes before step 5.

The script `contract_report.py` computes the result line, the file headers, and the tree hashes, so you do not work them out by hand. Run it as `python3 "${CLAUDE_PLUGIN_ROOT}/skills/contract-testing/scripts/contract_report.py" <command>`.

## Layout

Print the report in this order. Print every section, even when it is empty, and write "none" for an empty one.

| Order | Section | Content |
| --- | --- | --- |
| 1 | Verdict | One line: the result value and the count of tests for each status. |
| 2 | Status table | One row for each generated test: the file, the operation, the status, and the cause line or failing check. Directly under the table, the `tool source` lines that [tool-preferences](tool-preferences.md#what-the-run-prints) says an unattended run prints. |
| 3 | Coverage | The covered operations first. Then each uncovered operation or unsupported artifact with a reason from the [reason list](#coverage). |
| 4 | Checklist coverage | A summary line, then one row for each applicable checklist item, as [Checklist coverage](#checklist-coverage) says. A gap never changes the result. |
| 5 | Orphans and drafts | Each [orphan](#reruns) and each `unapproved` draft, with its path. |
| 6 | Edited, not updated | Each generated file that you skipped because a person edited it. |
| 7 | Pipeline commands | The pre-merge command, then the scheduled verification command or the reason there is none, as [pipeline-commands](pipeline-commands.md) says. It also lists each operation that the scheduled command leaves out. Write "none" when the run generated no test. |
| 8 | Result line | The last line of the output. |

## Statuses

Give each test one status. Apply the rules in this order, and stop at the first that fits:

1. A needed tool is missing or the artifact does not parse: `not-run`.
2. The unmutated run has a container, pull, port, or timeout failure, or an async run fails with no reason line: `setup-error`.
3. The unmutated run fails on a contract check: `contract-violation`. Run no mutation for it.
4. Any mutation passes, or an expected operation is absent from the runner output: `vacuous`.
5. Any mutation stops on a check other than the expected one, such as a compile error: `setup-error`.
6. Every mutation fails on its expected check: `verified`.

| Status | Meaning | Next action |
| --- | --- | --- |
| `verified` | The test passed, and it failed on its expected check under each mutation. | None. Keep the test. |
| `vacuous` | A mutation passed, or an expected operation is absent from the runner output, so the test did not test it. Never report it as passing. | Strengthen the check that the mutation row names, or remove the test. Then rerun. |
| `contract-violation` | The test failed on the unmutated run. Name the failing operation. | Fix the code or the contract artifact for that operation. Then rerun. |
| `setup-error` | The test did not get a fair run. A container, pull, port, or timeout failed, an async run failed with no reason line, or a mutation copy stopped on a check other than the expected one. The test is not verified. | Fix the cause that the cause line names. Then rerun. |
| `not-run` | The test could not run. A needed tool is missing, or a contract artifact does not parse. | Install the tool or fix the artifact. Then rerun. |

### Setup errors

A `setup-error` needs a cause line and a next command. Redact the cause line as [contract-artifacts](contract-artifacts.md#redaction) says. A failed mutation copy gets the cause line "mutation stopped on `<check>`, expected `<expected check>`" and the next command that fixes the scratch copy.

| Cause | Cause line names | Next command |
| --- | --- | --- |
| Image pull fails | The image reference and the pull error. | `docker pull "<image>"`, then `/contract-testing "<target>" --component "<component>"`. |
| Port in use | The port and the process or container that holds it. | `docker ps --filter "publish=<port>"`, stop the holder, then `/contract-testing "<target>" --component "<component>"`. |
| Container start timeout | The image, and the seconds that passed. | `docker logs "<container>"`, then `/contract-testing "<target>" --component "<component>"`. |
| Async run fails with no reason line | The line `no reason line; check broker reachability`. | `docker logs "<broker container>"`, then `/contract-testing "<target>" --component "<component>"`. |

[tool-detection](tool-detection.md#progress-and-timeout) sets the pull and start timeout.

## Result

Give the whole run one result. The first row of this table that matches any test status or the run-level input gives the result:

| Order | Result | Inputs that give it |
| --- | --- | --- |
| 1 | `failed` | `vacuous`, `contract-violation`, `setup-error`, `tree-changed` |
| 2 | `not-run` | `not-run`, no tests |
| 3 | `passed` | `verified` |

`tree-changed` is not a test status. It is a run-level input that a [write boundary](#write-boundary) hard error sets, and it forces the result to `failed` whatever the test statuses are. It never appears in the status table. A run with no generated test gives `not-run`. `draft-only` and `blocked` come from the stop table in [SKILL.md](../SKILL.md#stop-conditions), before any test runs.

Print the last line with `contract_report.py result <status>...`. Give it one test status for each test, and add the run-level input `tree-changed` after a hard error.

## Coverage

An operation is covered when the skill generated a test for it, whatever the status of that test. The status table shows the result of the test. An operation is uncovered when no test was generated for it. List every uncovered operation and every unsupported artifact under one reason from this list, and no other reason:

| Reason | Use when |
| --- | --- |
| no examples | No examples exist in any artifact, and none were drafted or approved. |
| unsupported artifact type | The artifact is not in the [API types](contract-artifacts.md#api-types) table. |
| runner not available for the stack | The stack has no way to run the artifact's runner. |
| tool missing | A tool that the operation's test needs is missing. |
| role not selected | The operation or checklist item belongs to a role that the confirmed roles leave out. |
| skipped by user | The user skipped the test type that covers the operation or checklist item, in the tool choice. |

A write operation with a generated test is covered. The scheduled command can leave it out, and the Pipeline commands section reports that as `write operation excluded`, not this section.

## Checklist coverage

This section shows, for each applicable item of the [contract test checklist](../../../knowledge/contract-test-checklist.md), whether the run covers it. A gap is reported and never blocks the run. It does not change the result, the exit code, or any test status.

### Data flow

1. After step 5 writes the tests, write a JSON list in the scratch root. Each entry is `{"test": <test name>, "items": [<checklist item name>]}`. A test lists the checklist items that it covers. The [profile](profiles/rest.md#core-checklist-items) maps each test type to its items.
2. Run `python3 "${CLAUDE_PLUGIN_ROOT}/skills/contract-testing/scripts/checklist_coverage.py" --protocol <protocol> --role <role> --tests <list file>`. Add one `--role` for each confirmed role, and one `--skipped-type "<test type>"` for each test type that the user skipped.
3. The script reads the checklist with `checklist_parser.py` and prints the rows. It does not read a test status, so the result line still comes from `contract_report.py result`. A damaged checklist or input stops the script with an error. Print that error. Never print a shorter table.

### Columns

The first line counts each value: `Checklist coverage: covered <n>, not applicable <n>, gap <n>`. The table follows it.

| Column | Content |
| --- | --- |
| ID | The section and the position of the item in it, for example `rest-03`. |
| Item | The item name, then its requirement IDs in parentheses when it has them. |
| Value | One value from the table below, in plain text. |
| Evidence | The evidence of the item. For a gap, the one suggested action, which starts with `Action:`. |

### Values

| Value | Use when |
| --- | --- |
| `covered (<test name>)` | A test that the run wrote names the item. List each test name, separated by commas. |
| `not applicable (<reason>)` | The item does not apply to this run. The reason is `role not selected` or `skipped by user` from the [reason list](#coverage). |
| `gap` | The item applies, and no test names it. |

### Order and scope

- Print the gaps first, then the covered rows, then the not applicable rows. Inside one value, keep the order of the checklist.
- A non-REST run lists the Core items only. The `rest` profile adds the REST items.
- A run for one role marks the items of the other role not applicable. An item for both sides always applies.
- A test that names an item always gives `covered`, whatever the role or the skipped types.

## Write boundary

The skill writes test code, test configuration, test dependencies, and contract artifacts. It also writes the two files in the table below. It changes nothing else.

| Always-allowed file | Written by |
| --- | --- |
| `.claude/metrics/config-changelog.jsonl` | The audit entry of each human gate. |
| `.claude/contract-testing-preferences.json` | The [store](rest/tool-choice.md#store) step of the tool choice, which [tool-preferences](tool-preferences.md) describes. |

Pass `--allow <path>` for each always-allowed file to every `tree verify`. The tool choice normally writes the preference file before the tree is recorded, so the record holds it and it stays unchanged. `--allow` also covers a write after the record. No other file under `.claude` is allowed.

The [spec patch](spec-patch.md) adds two allows and no table row, because their paths depend on the spec. Pass `--allow <patch>` for the patch file, a new generated file next to the spec. Pass `--allow <spec>` only after the user approved the patch, and never in an unattended run or with `--yes`.

1. Resolve every write path, and write only a path that stays inside the target repo root. Never write through a symbolic link.
2. Name the scratch directory `contract-testing-scratch`, and create it inside an ignored build-tree directory, as [run-rules](run-rules.md#scratch-directory) says. Put the hash record at `<scratch root>/tree-hashes.json`.
3. At the start of the Write step, look for the scratch root of an interrupted run. If it exists, read its record before anything else.
4. Verify that record: `contract_report.py tree verify "<target>" "<record>" --interrupted`, with `--allow` for each always-allowed file. The roles gate of this run has already appended to the audit log, and the tool choice of this run can have stored the preference file, so the check must allow both. The interrupted run can also have changed a file that cannot carry a header, so add `--allow <path>` for each such file that the project holds, as step 6 says. Add `--generated-root <dir>` for each directory that the interrupted run wrote generated files into. When nothing changed, it prints `previous run interrupted: tree verified unchanged`. Remove the scratch root after the check, as write-boundary item 7 says.
5. Create the scratch root, and record every tracked or non-ignored file: `contract_report.py tree record "<target>" "<record>"`. The record lists the files that `git ls-files -co --exclude-standard` names.
6. At the Report step, run `contract_report.py tree verify "<target>" "<record>"`. Add `--allow <path>` for each always-allowed file, and for each file that the Write step changed and that cannot carry a [header](#generated-file-header): a test dependency file, a test configuration file, or a contract artifact. Add `--generated-root <dir>` for each directory that the Write step wrote generated files into. Then remove the scratch root, as write-boundary item 7 says.
7. Remove the scratch root with `contract_report.py scratch remove "<target>" "<scratch root>"`. It refuses a path that is not a real `contract-testing-scratch` directory inside the repo that git ignores.

The check skips each new or changed file whose [header](#generated-file-header) matches its body, because the skill generated it, but only under a `--generated-root` directory. A `--generated-root` of the whole repo, or one that is or sits under `.github`, `.circleci`, `.buildkite`, or `.gitlab`, is a fault. The check never skips a hand-written or edited file, even when that file now carries a header. It never skips a pipeline file, whatever its header says and even when `--allow` names it: `.github/workflows/`, `.github/actions/`, `.circleci/`, `.buildkite/`, `.gitlab-ci.yml`, `Jenkinsfile`, `azure-pipelines.yml`, `azure-pipelines.yaml`, `bitbucket-pipelines.yml`, `.travis.yml`, and `.drone.yml`.

A file that changed, vanished, or appeared is a hard error. Print the file name and its restore command. For a changed or deleted file that git tracks and that had no uncommitted edit, the command is `git -C <root> --literal-pathspecs checkout -- <path>`, and it names the checkout root so it runs from any directory. The command to remove an added file is `rm -- <root>/<path>`. For any other file, the check says that git cannot restore it, so tell the person which file to recover. Set the run-level input `tree-changed`, and stop the run. A hard error at the start of a run stops it before any write. After an interrupted run, the lines say "since the interrupted run": the person may have edited the file, so do not run the restore command without asking.

## Generated-file header

Write one header line near the top of each generated file. Use the comment syntax of the file's language, and put the line first. Put it after the first line when that line is a shebang or an XML declaration. A byte order mark stays first.

```contract-testing-header
<comment> contract-testing generated sha256:<64 hex digits>
```

The hash is the SHA-256 of the body: every line below the header line, with line endings read as `\n`. The lines above the header are not part of the hash. Run `contract_report.py stamp <file> --comment "<comment template with {}>"` to write it.

A generated body holds no timestamp, no random value, and no run id, so the same inputs give the same bytes. A generated test names its operation on the first body line, as `operation: <VERB /path>`. A format with no comments, such as JSON, cannot hold a header, so draft contract artifacts in YAML.

## Reruns

Read each generated file with `contract_report.py state <file>`. It prints `own`, `edited`, or `foreign`.

1. Update an `own` file only when its new body differs from the old one. An unchanged artifact therefore changes no file.
2. Skip an `edited` file. Do not rewrite it. Run it and its mutations on scratch copies, as for any test, report its status, and list it as "edited, not updated".
3. Leave a `foreign` file, such as a hand-written test, unchanged.
4. Delete nothing.
5. List each generated test whose operation is no longer in the artifact as an orphan. Do not run it, and do not count it in the result.

## Lint-failure stop

The `rest` profile lints the approved contract artifact after step 4 and before step 5, with the [lint rules](rest/lint-rules.md#rules). When the lint reports a finding of severity `error`, the run stops here. A result of severity `info` is an [honored exception](rest/lint-rules.md#honored-exceptions), and it does not stop the run.

The stop is not a test status. No test exists yet, so the stop adds no status, no row to the status table, and no input to the [result](#result) rollup. Do not run `contract_report.py result` for it.

1. Write no file except the [spec patch](spec-patch.md). The [write boundary](#write-boundary) starts at step 5, so nothing else changes. Install nothing. Append no audit entry, because the stop approves nothing.
2. Group the findings by rule. Print one group for each rule that has a finding, in the order of the rules table. Print no group for a rule with no finding.
3. Print each group in the [failure shape](profiles/rest.md#failure-shape), under the line `[spec lint] <findings> findings in <rules> rules`:
   - What failed: the line `<rule> (<count>)`. The count is the number of findings of that rule.
   - Where in the spec: one indented line for each finding that holds its location. Sort the locations as text.
   - Next step: one indented line `Fix: <hint>` for each hint of the group.
4. Print each hint once, whatever the number of findings that share it. A hint is the Fix hint cell of the rule in the rules table, as the table writes it, `<name>` included. The rule `request-schemas-stay-open` has a second hint, in the [strict-request exception](rest/lint-rules.md#strict-request-exception) table. Print the second hint, after the first, only when a finding of the group needs it.
5. Print `The skill wrote no test. The spec breaks <rules> rules.`, then `Next: /contract-testing "<target>" --component "<component>"`. When a finding has a fix, the [spec patch](spec-patch.md) flow replaces the rerun command with its own lines, and it ends with the same `contract-testing-result: blocked` line.
6. Print `contract-testing-result: blocked` as the last line. The [stop table](../SKILL.md#stop-conditions) gives that result to a run that wrote no file.

```text
[spec lint] 3 findings in 2 rules
response-schemas-closed (2)
  #/components/schemas/Order
  #/components/schemas/Order/properties/shipping
  Fix: set additionalProperties: false on this schema.
operations-list-error-responses (1)
  #/paths/~1orders~1{id}/get/responses
  Fix: add a 4xx or default response with a body schema.
The skill wrote no test. The spec breaks 2 rules.
Next: /contract-testing "<target>" --component "<component>"
contract-testing-result: blocked
```
