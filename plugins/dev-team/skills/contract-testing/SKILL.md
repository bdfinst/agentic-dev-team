---
name: contract-testing
description: "Write consumer and provider contract tests with Microcks, run as an ephemeral pinned container. Use when: \"add contract tests\", \"test this API against its contract\", \"set up Microcks\"."
role: worker
user-invocable: true
argument-hint: "[<component>] [--unattended] [--approved] [--include-writes <op,...>]"
allowed-tools: Read, Grep, Glob, Edit, Write, Bash
---

# Contract Testing

Role: worker. This skill writes consumer and provider contract tests for one component, using Microcks as an ephemeral container for each test run. It needs no earlier `/cd-test-architecture` report.

## Parse Arguments

- Positional: `<component>`. Ask for it only when you omit it and the repo has more than one component.
- `--unattended` — never ask a question. Stop at the first gate that needs a human (see Stop conditions).
- `--approved` — the caller already approved the component and its roles. This flag skips the role prompt only.
- `--include-writes <op,...>` — the write operations (POST, PUT, PATCH, DELETE) to include in a printed scheduled command. Without it, only GET and HEAD operations run.

## Glossary

| Term | Meaning |
| --- | --- |
| contract artifact | The API description a test checks against: OpenAPI, AsyncAPI, gRPC protobuf, GraphQL schema, or SOAP WSDL. |
| examples artifact | A separate file that holds the request and response examples for the contract artifact. |
| draft | A contract or examples artifact the skill wrote from code. It is `unverified` until a human approves it. |
| verified | The test passed, and failed under each mutation. |
| vacuous | The test still passed under a mutation. Never report it as passing. |
| contract-violation | The test failed on the unmutated run. Name the failing operation. |
| setup-error | A container, pull, port, or timeout failure. Give a cause line. |
| not-run | A tool the test needs was missing, so the test did not run. |

## Steps

Run the gates in this order. Ask one question per gate. Every stop prints what happened, why, and the next command.

### 1. Component

1. Use `<component>` when given.
2. Otherwise list the repo's components and ask which one, before any other step. Skip the question when the repo has one component.

### 2. Preflight

1. Detect the container runtime, the Microcks Testcontainers module for the stack, and `microcks-cli`. Use the commands, the timeout, and the version pin in [tool-detection](references/tool-detection.md).
2. Detect other contract tools in the project, such as Pact. Use the detect signals in [contract-artifacts](references/contract-artifacts.md#other-contract-tools).
3. Print one summary screen: each tool as present or missing, with an install command for each missing tool.
4. Install nothing.
5. If a needed tool is missing, follow the `not-run` row in Stop conditions.
6. If another contract tool exists, name it and ask before you add Microcks. Under `--approved` or `--unattended`, follow the `blocked` row.

### 3. Roles

1. Detect whether the component is a consumer, a provider, or both.
2. Report the roles and offer an edit option.
3. Write no file until the user confirms or edits the roles. `--approved` prints the roles without asking.
4. If the user rejects the roles and gives no replacement, write nothing and ask which role applies.

### 4. Artifact approval

Follow [contract-artifacts](references/contract-artifacts.md) for the artifact rules.

1. Reuse an existing contract artifact unchanged. Parse-check it first; if it does not parse, follow the unparseable-artifact row.
2. Draft a missing contract artifact from code. Mark it `unverified`.
3. Draft missing examples as a separate examples artifact under the same rule.
4. Write no test until the user approves each draft. A declined draft produces no tests.
5. Under `--approved` or `--unattended`, follow the `draft-only` row.

### 5. Write

1. Write the consumer and provider tests for the confirmed roles.
2. Write only what the write boundary allows.

### 6. Verify

1. Run each generated test.
2. Give each test one status from the glossary.

### 7. Report

1. Print each written file with its status.
2. Print the final line (see Final line).

## Stop conditions

| Condition | Message | Next command | Result line |
| --- | --- | --- | --- |
| A needed tool is missing and the run is `--unattended`. | No tool, so no test ran. Lists the missing tool and its install command. | Run the install command, then `/contract-testing <component>`. | `contract-testing-result: not-run` |
| A draft artifact needs approval and the run is `--unattended` or `--approved`. | The skill wrote the drafts and no test. Lists the draft paths. | `/contract-testing <component>` | `contract-testing-result: draft-only` |
| The user declines a draft. | The skill wrote no test. Reports the artifact as not approved. | Edit the draft, then `/contract-testing <component>`. | `contract-testing-result: draft-only` |
| An existing contract artifact does not parse. | The skill wrote no test. Names the file and the parse error. | Fix the artifact, then `/contract-testing <component>`. | `contract-testing-result: not-run` |
| Another contract tool exists and the run is `--unattended` or `--approved`. | The skill added nothing. Names the tool. | Review the existing tool, then `/contract-testing <component>`. | `contract-testing-result: blocked` |

An interactive user can continue without a missing tool. The skill then reports each written file as `not-run`.

## Flag rules

- `--approved` skips the role prompt only. A drafted artifact still needs a human.
- `--unattended` asks no question. At any gate that needs an answer, it stops at the matching row in Stop conditions.
- Neither flag adds Microcks beside another contract tool.

## Constraints

- Write only test code, test configuration, test dependencies, and contract artifacts. Never change production code or pipeline files.
- Never enable Microcks AI Copilot. [contract-artifacts](references/contract-artifacts.md#ai-copilot) names the setting.
- Be concise. Report each gate's outcome and the next command, nothing more.

## Final line

The last line of every run is `contract-testing-result: <passed|draft-only|blocked|not-run|failed>`. A caller reads this line to tell `blocked` from `passed`.
