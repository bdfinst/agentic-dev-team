# REST pipeline commands

The pipeline output of the [REST profile](../profiles/rest.md#pipeline-commands). SKILL.md step 7 prints it as the section before the result line. The skill prints each command and never edits a pipeline file. A person copies each command into the pipeline. The [write boundary](../report-and-rerun.md#write-boundary) enforces this: a changed pipeline file is a hard error.

The Microcks [pipeline commands](../pipeline-commands.md) stay as they are for the other protocols. This file reuses their [quote command](../pipeline-commands.md#quoting), their [operations script](../pipeline-commands.md#operations), and their scheduled verification command.

## Print order

Print these sections in this order, with one blank line between them. The first line of a section is its header.

1. `pre-merge (each command blocks the merge when it fails):`
2. `live provider check (runs on a schedule and blocks no merge):`, only when an [external provider exists](#live-provider-check).
3. `recommended checks for <platform> (block nothing):`, with the [platform](#platforms) of the run.

## Pre-merge commands

Print one line for each row of the final table of the [tool choice](tool-choice.md#output), in the order of that table. A row is a test type that the profile marks `pre-merge`, so every row of the table is one. A line has the form `<test type>: <command>`.

- A test type that the user skipped is not in the final table, so it gets no line.
- The live provider check and the [recommended checks](../profiles/rest.md#recommended-checks) are not test types of the table, so they get no line here.
- Print exactly one line for each row. Never print a second command for a test type.

Take the command of each type from the source in this table.

| Test type | Command source |
| --- | --- |
| Spec lint | The [lint commands](#lint-commands) table. |
| Breaking-change diff | The provider diff [commands](diff-tests.md#commands) table. |
| Provider conformance | The conformance [commands](provider-tests.md#commands) table. |
| Provider fuzzing | The fuzzing [commands](fuzz-tests.md#commands) table. |
| Consumer request validation | The [consumer test commands](#consumer-test-commands) table. |
| Consumer tolerance | The [consumer test commands](#consumer-test-commands) table. |

### Pick the row

1. A table that has a `Stack` column is read by the section of [tool-stacks](../tool-stacks.md) that the tool choice used: the stack key when tool-stacks has a section of that name, else `cli`. The consumer test commands are read by the stack key itself.
2. The commands of the first four types run the suggested tool of that section. When the confirmed tool of the type is not the suggested tool, print `<test type>: no command known for <tool>` and no other command. Never print the command of another tool.
3. A breaking-change diff line for a run without the `provider` role prints `Breaking-change diff: no command: the consumer diff filters by the call list, and no script runs that filter`. The consumer diff has no single command.

### Fill the placeholders

| Placeholder | Value |
| --- | --- |
| `<spec>` | The path of the OpenAPI file of the run. |
| `<pin>` | The `Pin` cell of the row of tool-stacks for the confirmed tool and the test type. This is the only place that holds a pin. |
| `<baseline-spec>` | The baseline spec path of the [baseline](diff-tests.md#baseline) step. When that step gave no baseline, keep the placeholder. |
| `<seed>` | The seed of the fuzzing run, [42](fuzz-tests.md#seed) unless the user named another. |
| `<file>`, `<name>`, `<dir>` | The path, the test name, and the directory of the generated consumer test of the type, with `./` before the directory. |

Pass every filled value through the [quote command](../pipeline-commands.md#quoting) and insert its output as it is. A path value that begins with `-` is read as an option by the tool, so write `./` before it. Add no quote around a placeholder. Leave `<base-url>` as written: the person who runs the command supplies it. A value that the quote command rejects stops the printing, as that section says.

### Lint commands

| Stack | Command |
| --- | --- |
| `node` | `spectral lint <spec>` |
| `spring-boot` | `spectral lint <spec>` |
| `dotnet` | `spectral lint <spec>` |
| `cli` | `docker run --rm -v "$PWD:/work:ro" -w /work stoplight/spectral:<pin> lint <spec>` |

### Consumer test commands

The generated consumer test of each type runs the client against the mock of the spec. The command runs that one test.

| Stack | Command |
| --- | --- |
| `node` | `npm test -- <file>` |
| `spring-boot` | `mvn -B test -Dtest=<name>` |
| `dotnet` | `dotnet test --filter FullyQualifiedName~<name>` |
| `go` | `go test <dir> -run <name>` |

A stack with no row, and a `spring-boot` target that builds with Gradle, get the line `<test type>: no command known for stack <key>`. The person writes the command of the project test runner.

```text
pre-merge (each command blocks the merge when it fails):
Spec lint: spectral lint specs/orders.yaml
Breaking-change diff: oasdiff breaking specs/orders.baseline.yaml specs/orders.yaml --severity-levels oasdiff-severity-levels.txt --fail-on ERR
Provider conformance: schemathesis run specs/orders.yaml --url <base-url> --phases examples --checks all --generation-database none
Provider fuzzing: schemathesis run specs/orders.yaml --url <base-url> --phases coverage,fuzzing --checks all --seed 42 --generation-database none --max-examples 50
Consumer request validation: npm test -- tests/orders_request.test.js
Consumer tolerance: npm test -- tests/orders_tolerance.test.js
```

## Live provider check

An external provider exists when the confirmed roles include `consumer`. The run then read the published spec of that provider. A run without the `consumer` role prints no live provider check section.

The check is not a test type of the final table and is not a pre-merge command. It runs on a schedule against a non-production environment of the provider, and it never blocks a merge.

Print the section header, then the `trigger:` line, then the [scheduled verification command](../pipeline-commands.md#scheduled-verification-command) with these values. The `trigger:` line is `trigger:` and the Trigger cell of the [platform](#platforms) row. The interval is a default, and the user can change it.

| Placeholder | Value |
| --- | --- |
| `<artifact path>` | The path of the pinned provider spec, then `:true`. A pinned spec that the user gave as a URL has no local path, so write `<local copy of the pinned spec>` as the path. |
| `<service>:<version>` | The `info.title` of the pinned spec, a colon, and its `info.version`. |
| `<runner>` | `OPEN_API_SCHEMA`. |
| `<filteredOperations>`, `<expected>` | The output of the [operations script](../pipeline-commands.md#operations), run on the operations of the pinned spec. |

The four variables of that command stay as they are. When the operations script gives `scheduled: false`, print the header and then `no scheduled command: <reason>`, with no `trigger:` line.

## Recommended checks

The [spec governance](../profiles/rest.md#recommended-checks) checks X-1 and X-2 are not test types. The run prints them for the platform and generates no test for them. X-3 is covered by the spec lint.

Print the section header, then one line for each check in this form, with the cell of the [platform](#platforms) row.

| Check | Line |
| --- | --- |
| X-1 | `X-1 (Spec changes only through pull requests): <X-1 cell>` |
| X-2 | `X-2 (Consumer double and provider test use the same spec version): <X-2 cell>` |

The X-2 cell holds `<command>`. Replace it with the command below. Replace `<consumer spec version>` with the `--spec-version` value of the run, passed through the [quote command](../pipeline-commands.md#quoting). A run without that value keeps the placeholder. Keep `<provider spec version>`: the person who owns the provider test supplies it.

```x2-command
test <consumer spec version> = <provider spec version>
```

### Platforms

Detect the platform from the files of the target. Read no file: test only that a path exists. Use the row whose Detect cell names a path that exists. When no path exists, or paths of more than one row exist, use the row `any CI platform`.

| Platform | Detect | Trigger | X-1 cell | X-2 cell |
| --- | --- | --- | --- | --- |
| GitHub Actions | `.github/workflows/` | add `- cron: '0 3 * * *'` under `schedule:` in the `on:` block of the workflow that runs the check. GitHub reads the time as UTC | Protect the default branch with a rule that requires a pull request and one approving review. List the OpenAPI file in `CODEOWNERS`, with code owner review required. A direct push to the spec then fails. | Add the step `- run: <command>` to the job that runs the contract tests. The job fails when the two versions differ. |
| GitLab CI | `.gitlab-ci.yml` | create a pipeline schedule with the cron pattern `0 3 * * *`, and run the job only when `$CI_PIPELINE_SOURCE` is `schedule` | Protect the default branch so that no role can push to it, and require one approval for a merge request. List the OpenAPI file in `CODEOWNERS`, with code owner approval required. A direct push to the spec then fails. | Add the line `- <command>` under `script:` of the job that runs the contract tests. The job fails when the two versions differ. |
| Jenkins | `Jenkinsfile` | add `triggers { cron('H 3 * * *') }` to the pipeline of the job. `H` spreads the start time within the hour | Jenkins holds no repository rules. Set the rule on the Git host that Jenkins builds from: protect the default branch so that a change to the OpenAPI file needs a reviewed pull request. A direct push to the spec then fails. | Add an `sh` step that runs `<command>` to the stage that runs the contract tests. The build fails when the two versions differ. |
| Azure Pipelines | `azure-pipelines.yml`, `azure-pipelines.yaml` | add a `schedules:` entry with `cron: "0 3 * * *"`, `always: true`, and `branches:` that include the default branch. Azure Pipelines reads the time as UTC | Add a branch policy on the default branch that requires one reviewer, with a path filter on the OpenAPI file. A direct push to the spec then fails. | Add the step `- script: <command>` to the job that runs the contract tests. The job fails when the two versions differ. |
| any CI platform | none, or more than one of the paths above | cron `0 3 * * *` (every day at 03:00 UTC), set in the scheduler of your CI system | Set a rule in your repository host so that the default branch accepts a change to the OpenAPI file only through a reviewed pull request. A direct push to the spec then fails. | Add a step that runs `<command>` to the job that runs the contract tests. The job fails when the two versions differ. |

The header of the section names the Platform cell: `recommended checks for GitHub Actions (block nothing):`.

## Limits

- The printed commands run against the local system under test. The person starts it and gives `<base-url>`.
- The report does not check that a printed command works in the pipeline of the project. A person copies it and runs it.
- The platform rows come from the maintainers' knowledge of each system, not from a fetched copy of its documentation. A person checks each syntax against the documentation of the CI system before use.
