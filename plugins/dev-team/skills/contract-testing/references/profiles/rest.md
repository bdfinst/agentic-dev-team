# REST profile

The profile for an OpenAPI artifact that follows Postel's law: a provider keeps its responses closed and its requests open, and a consumer tolerates additive change in responses. The Profile table in [SKILL.md](../../SKILL.md#profile) selects it for every OpenAPI component.

This profile names no tool. The tool for each test type comes from [tool-stacks](../tool-stacks.md).

## Test types

Each row is one test type. The checklist items are the items in the REST section of the [contract test checklist](../../../../knowledge/contract-test-checklist.md) that the test type covers.

| Test type | Requirements | Checklist items | Gating |
| --- | --- | --- | --- |
| Spec lint | P-2, P-3, P-4, P-6, X-3 | [Response schemas are closed](../../../../knowledge/contract-test-checklist.md); [Required and nullable fields are explicit](../../../../knowledge/contract-test-checklist.md); [Operations list error statuses](../../../../knowledge/contract-test-checklist.md); [Request schemas stay open](../../../../knowledge/contract-test-checklist.md); [Every operation has examples](../../../../knowledge/contract-test-checklist.md) | pre-merge |
| Breaking-change diff | P-5, C-2 | [Provider change is diffed against the last release](../../../../knowledge/contract-test-checklist.md); [Pinned spec is diffed against the latest](../../../../knowledge/contract-test-checklist.md) | pre-merge |
| Provider conformance | P-1, P-3, P-6 | [Provider responses match the spec](../../../../knowledge/contract-test-checklist.md); [Provider accepts an extra request field](../../../../knowledge/contract-test-checklist.md) | pre-merge |
| Provider fuzzing | P-7, P-8, P-9 | [Malformed requests never cause a server error](../../../../knowledge/contract-test-checklist.md); [Valid boundary requests are accepted](../../../../knowledge/contract-test-checklist.md); [Missing or invalid credentials return a documented status](../../../../knowledge/contract-test-checklist.md) | pre-merge |
| Consumer request validation | C-1 | [Client requests conform to the spec](../../../../knowledge/contract-test-checklist.md) | pre-merge |
| Consumer tolerance | C-3, C-4, C-5, C-6 | [Client tolerates an extra response field](../../../../knowledge/contract-test-checklist.md); [Client tolerates an unknown enumerated value](../../../../knowledge/contract-test-checklist.md); [Client tolerates an omitted optional field and a null](../../../../knowledge/contract-test-checklist.md); [Client handles each documented error response](../../../../knowledge/contract-test-checklist.md) | pre-merge |
| Live provider check | None | None | scheduled only |

## Run order

A `rest` run follows the Steps of [SKILL.md](../../SKILL.md#steps) with these changes. They replace the `microcks-only` pointers of steps 2, 5 and 6.

1. Step 2: detect the stack as [tool-detection](../tool-detection.md#stack-detection) says. Check no container runtime and no Microcks pin, so `pin-unreadable` never applies. The tool check is the [tool choice](../rest/tool-choice.md), which runs after step 3. A tool that it reports as not found follows the `missing-tool` condition.
2. Step 5: write each test type of the [Test types](#test-types) table by the rules file in the table below. A `rest` run reads none of the Microcks consumer-tests or provider-tests files.
3. Step 6: run each test by the commands of its rules file, and its mutations by the Mutations section of that file. The [run rules](../run-rules.md) apply to every container the run starts.

| Test type | Rules file |
| --- | --- |
| Spec lint | [lint-rules](../rest/lint-rules.md) |
| Breaking-change diff | [diff-tests](../rest/diff-tests.md) |
| Provider conformance | [provider-tests](../rest/provider-tests.md) |
| Provider fuzzing | [fuzz-tests](../rest/fuzz-tests.md) |
| Consumer request validation and tolerance | [consumer-tests](../rest/consumer-tests.md) |

## Spec lint

The [lint rules](../rest/lint-rules.md) define each spec lint rule. They read the OpenAPI file and start no service.

The rule `request-schemas-stay-open` covers P-6 in the lint. A closed request schema fails it unless the spec records the [reject-unknown-fields exception](../rest/lint-rules.md#strict-request-exception) with a reason on that schema. The exception covers that rule only: every other rule still applies. The run lists each [honored exception](../rest/lint-rules.md#honored-exceptions) with its schema name and its reason. A finding of severity `error` stops the run before step 5 writes a file, as the [lint-failure stop](../report-and-rerun.md#lint-failure-stop) says.

## Consumer spec

A consumer run needs the provider's published spec and a pinned version of it, as [consumer-spec](../rest/consumer-spec.md) says. When either is missing, the run stops before it writes a file, as the [consumer-spec stop](../rest/consumer-spec.md#consumer-spec-stop) says.

## Recommended checks

These checks are not test types. The run prints them as recommended pipeline checks and never generates a test for them.

| Check | Requirements | Checklist items | Gating |
| --- | --- | --- | --- |
| Spec governance | X-1, X-2, X-3 | [Spec changes only through pull requests](../../../../knowledge/contract-test-checklist.md); [Consumer double and provider test use the same spec version](../../../../knowledge/contract-test-checklist.md); [Both sides read examples from the spec](../../../../knowledge/contract-test-checklist.md) | recommended |

## Core checklist items

Each item of the Core section of the [contract test checklist](../../../../knowledge/contract-test-checklist.md) maps to the one test type that covers it. `no generated test` means that no test type of this profile covers the item. The [Checklist coverage](../report-and-rerun.md#checklist-coverage) section then reports the item as a gap, unless a test that the run wrote names it. The live provider check is a scheduled [pipeline command](../rest/pipeline-commands.md#live-provider-check), and its covering test is that command.

| Core item | Test type |
| --- | --- |
| Consumer asserts only what it reads | Consumer tolerance |
| Consumer sends conforming requests | Consumer request validation |
| Consumer tolerates additive provider change | Consumer tolerance |
| Consumer handles documented errors | Consumer tolerance |
| Consumer double comes from the contract | Consumer tolerance |
| Live provider check runs on a schedule | Live provider check |
| Provider serves the contract | Provider conformance |
| Provider is verified for each consumer | no generated test |
| Contract documents error responses | Spec lint |
| Contract holds examples | Spec lint |
| Contract version is pinned and published | no generated test |
| Breaking change is detected | Breaking-change diff |
| Contract tests run before merge | no generated test |
| Contract changes go through review | no generated test |
| Every interface has a contract test | no generated test |

## Pipeline commands

The run prints one pre-merge command for each gating test type, the scheduled live provider check, and the recommended checks, as [pipeline-commands](../rest/pipeline-commands.md) says. It edits no pipeline file.

## Gating

- A `pre-merge` test type blocks the merge when it fails.
- Provider fuzzing runs with a fixed seed and derandomized. Two runs with the same seed give the same result.
- The live provider check runs on a schedule against the external provider's non-production endpoint. It never blocks a merge.
- A `recommended` check blocks nothing. The run prints it for the user's CI platform.

## Failure shape

Every test type reports a failure in this shape. The reference for each test type points to this section and does not restate it.

1. What failed: the test type and the rule, operation, or request that failed.
2. Where in the spec: the operation, path, and schema location in the OpenAPI file.
3. Next step: one action that fixes the failure.

The lint-failure stop applies this shape to a group: the rule and its count of findings, the location of each finding, and the fix hint of the rule once.
