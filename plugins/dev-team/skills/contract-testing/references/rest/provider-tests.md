# REST provider conformance

The rules of the provider conformance test type of the [REST profile](../profiles/rest.md#test-types). The run reads the OpenAPI file, sends the requests of its examples to a running provider, and fails when an answer breaks a check. It covers requirements P-1, P-3, and P-6.

The checklist items are in the [contract test checklist](../../../../knowledge/contract-test-checklist.md).

Two placeholders stand for the inputs of every command:

- `<spec>` is the path of the spec file under test.
- `<base-url>` is the base URL of the running provider, such as its local system under test or its non-production endpoint.

## Requests

The run sends one request for each example in the spec. It builds no other request, so the spec alone decides the requests, and there is no seed. A request is [shared](#shared-examples), not copied.

An operation sends one request for each example of its inputs. The k-th request takes the k-th example of each input. An input with fewer examples starts again at its first one. An operation sends at least one request.

| Input | Example read from | With no example |
| --- | --- | --- |
| Path parameter | The `example` or `examples` of the parameter | A value that follows the schema of the parameter |
| Required query parameter | The `example` or `examples` of the parameter | A value that follows the schema of the parameter |
| JSON request body | The `example` or `examples` of the request media type | A body with each field of the `required` list, each holding a value that follows its schema |

An optional parameter and a header parameter are not sent. A request carries `Accept: application/json`, and a request with a body carries `Content-Type: application/json`.

The run needs a non-zero count of operations. A run that sends no request has tested nothing. Treat a count of zero as a failure of the run.

## Checks

Each check is named for what it asserts. A check reports one finding for each request that breaks it. The run fails when one check reports a finding.

| Check | Requirement | Fails when | Tool signal | Fix hint |
| --- | --- | --- | --- | --- |
| `response-body-mismatch` | P-1 | The provider answers with a `2xx` status that the operation documents, and the body does not match the schema of that response. This includes an undocumented field in a closed schema. | `ST108` | `make the response body match the schema of this response in the spec.` |
| `status-code-undocumented` | P-1 | The provider answers with a status that the operation does not document. | `ST103` | `return a status that the operation documents, or document this status in the spec.` |
| `error-body-wrong-shape` | P-3 | The provider answers with a status other than `2xx` that the operation documents, and the body does not match the schema of that response. | `ST108` | `make the error body match the schema of this response in the spec.` |
| `extra-field-request-rejected` | P-6 | The provider answers an [extra-field request](#extra-field-request) with a `4xx` status. | `ST202` | `accept the request and ignore the field that the request schema does not name.` |

A status is documented when the `responses` of the operation hold its code, its range (`4XX`), or `default`. The first of these that the `responses` hold gives the schema for the body.

## Response body

A body matches its schema when the body is JSON and breaks none of these rules. A finding names each rule that the body breaks.

| Rule | The body breaks it when |
| --- | --- |
| Type | A value has another `type` than the schema asks for. A value of `null` breaks it unless the schema sets `nullable` to `true`. |
| Enum | A value is not in the `enum` of the schema. |
| Required | An object lacks a field that the `required` list names. |
| Closed | An object has a field that `properties` does not name, and the schema sets `additionalProperties` to `false`. |

An open response schema accepts an extra field. The lint rule `response-schemas-closed` makes a response schema closed, so the Closed rule has a schema to apply to.

A body is not judged when the status is not documented, because no schema applies. The check `status-code-undocumented` reports that answer. A documented response with no JSON schema is not judged either.

## Extra-field request

A provider keeps its requests open: it accepts a request that holds a field that the request schema does not name, and it ignores the field. The test replays the spec's example of such a request, as the spec writes it.

An extra-field example is a request body example that holds a field that `properties` of the request schema does not name. The run sends it as it stands. It does not remove the field, and it does not change a value.

The test asserts that the answer is not a client error. A `4xx` status fails `extra-field-request-rejected`. Any other status passes this check. The other checks still judge the answer, so a `5xx` status that the operation does not document fails `status-code-undocumented`.

| Situation | Result |
| --- | --- |
| The spec has an extra-field example for an operation. | The run replays it. |
| The request schema records the [reject-unknown-fields exception](lint-rules.md#strict-request-exception) with a usable reason. | The run sends the example. `extra-field-request-rejected` does not judge the answer, because the spec says the provider rejects unknown fields. The other checks still do. |
| The spec has no extra-field example, or its only extra-field examples have the exception. | The run reports the replay as `not applicable`. The skip is a result, not a pass of the check: the report says so. |

```text
extra-field replay: not applicable (no request example holds an extra field)
```

The reason in the parentheses is `no request example holds an extra field` or `the request schema records the reject-unknown-fields exception`.

## Shared examples

The examples are in the OpenAPI file. They are written once. The provider conformance test and the consumer tolerance tests both read them from that file.

1. The generated test reads each example from `<spec>` when it runs.
2. No test file repeats the body of an example. A test file that holds a copy of an example body is a defect, because the copy drifts from the spec.
3. A test file names an example by its key in the spec, such as `extra-field`, and never by its content.

## Failure message

Each finding is one message with three parts, in this order.

1. The check.
2. The location in the spec: a JSON pointer into the OpenAPI file. A check on a body points to the response, such as `#/paths/~1orders/post/responses/201`. `status-code-undocumented` points to the `responses` of the operation. `extra-field-request-rejected` points to the `requestBody`. Write `/` inside a path as `~1`.
3. The request, the status that the provider answered, the problem, and one fix hint, in the form `Request <request> returned status <status>. <problem> Fix: <hint>`.

The request is the method and path in backticks. A request with a body adds `with body` and the body in backticks. The status is in backticks. The problem is one sentence for each rule that the answer breaks. It names the field, the status, or the body.

The [failure shape](../profiles/rest.md#failure-shape) of the profile applies: the check is what failed, the location is where in the spec, and the hint is the one next step. The problem and the request show a reviewer what to replay.

After the findings, the report prints the count of operations and the count of requests that the run sent.

```text
response-body-mismatch #/paths/~1orders/post/responses/201 Request `POST /orders` with body `{"sku": "widget", "quantity": 2}` returned status `201`. The body has an undocumented field `internalId`. Fix: make the response body match the schema of this response in the spec.
operations: 2
requests: 4
```

A run that passes prints no finding. It prints the count of operations, which is more than zero, and the count of requests.

```text
operations: 2
requests: 4
```

## Commands

The suggested conformance tool for each stack, and its pin, is in [tool-stacks](../tool-stacks.md). `<pin>` in a command is that pin. The tool decides the exit code. A non-zero exit code fails the merge gate.

| Stack | Command |
| --- | --- |
| `node` | `schemathesis run <spec> --url <base-url> --phases examples --checks all --generation-database none` |
| `spring-boot` | `schemathesis run <spec> --url <base-url> --phases examples --checks all --generation-database none` |
| `dotnet` | `schemathesis run <spec> --url <base-url> --phases examples --checks all --generation-database none` |
| `cli` | `docker run --rm -v "$PWD:/work:ro" -w /tmp schemathesis/schemathesis:<pin> run /work/<spec> --url <base-url> --phases examples --checks all --generation-database none` |

The `cli` command runs in a container, so `<base-url>` must name an address that the container reaches. `localhost` inside the container is not the host machine.

Two options of the command decide what the run sends:

- `--phases examples` is required. It sends the examples of the spec and no generated request. The fuzzing test type owns the generated requests, and its [command](fuzz-tests.md#commands) names the other phases.
- `--generation-database none` keeps the tool from writing a cache into the working directory.

The tool sends each example, including the extra-field example, and judges each answer with every check that it has (`--checks all`). It reports a defect by a signal code. The Tool signal column of the [checks](#checks) names the code of each check. The real-tool test run executes the `node` command above against the version that [tool-stacks](../tool-stacks.md) pins and asserts each signal code, so a new pin is not trusted until that run passes.

## Mutations

A mutation shows that a test can fail. This section is the one source of the mutation rules for every REST test file in this directory. A test file that has its own mutation rows links here for the rules and adds only its rows. A row seeds one defect and names the check that must fail.

1. Run each mutation after the unmutated run passes.
2. Seed one defect at a time into a scratch copy of the party under test. This file tests the provider, so the scratch copy is a stub provider that answers from the response examples of the spec, with the defect. Never edit the generated test, the approved spec, or the code of the provider.
3. Run the same test command against the scratch copy. For a provider test, `<base-url>` names the stub.
4. A mutation counts as failed only when the expected check ran and failed, and its message names the defect. A mutated test that still passes gets the `vacuous` status, as [statuses](../report-and-rerun.md#statuses) says.
5. Delete the scratch copy before the next mutation.

| Mutation | Seeded into the provider | Expected failing check | The message names |
| --- | --- | --- | --- |
| `undocumented-field` | One success answer of one operation holds a field that the response schema does not name, such as `internalId`. | `response-body-mismatch` | `an undocumented field` and the field |
| `wrong-status` | One answer has a status that the operation does not document, such as `200` for a created order that the spec documents as `201`. | `status-code-undocumented` | The status, and the statuses that the operation documents |
| `wrong-error-shape` | One documented error answer has a body that the error schema does not describe, such as `{"error": "not found"}` for an error schema of `code` and `message`. | `error-body-wrong-shape` | Each missing required field and each undocumented field |
| `rejects-extra-field` | The provider answers an extra-field request with a `4xx` status. | `extra-field-request-rejected` | The extra field |

## Limits

- The reference checks above read a JSON body. They read `type`, `nullable`, `enum`, `properties`, `required`, `additionalProperties: false`, and `items`. They do not follow `allOf`, `oneOf`, `anyOf`, or a `$ref` that points outside the file.
- A request carries no credential. A spec with a secured operation needs the credential header added to the command, as the fuzz [command](fuzz-tests.md#commands) says.
- The reference checks judge the status by the spec, not by the example. They do not ask whether a documented status is the right one for the request. A provider that answers a valid request with a documented `400` status passes `status-code-undocumented`.
- The tool checks more than the four checks. Each check that it fails also fails the run.
