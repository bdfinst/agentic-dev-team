# REST consumer tests

The rules of the consumer test types of the [REST profile](../profiles/rest.md#test-types): consumer request validation and consumer tolerance. The run reads the provider's OpenAPI file and drives the consumer's own client code. The request test fails when the client sends a request that breaks the spec. The tolerance test fails when the client rejects a response variant that the spec allows. Together they cover requirements C-1, C-3, C-4, C-5, and C-6.

A consumer run needs the provider's published spec and a pinned version first, as [consumer-spec](consumer-spec.md) says.

The checklist items are in the [contract test checklist](../../../../knowledge/contract-test-checklist.md). The Microcks consumer rules, in the [consumer tests](../consumer-tests.md) file one level up, are a different test type. This file does not replace them.

## Request tests

The test calls the client once for each example of each operation. The inputs of a call come from the examples of the spec, as [provider conformance](provider-tests.md#requests) reads them. A request example that holds a field that the request schema does not name is for the provider's replay, and the client sends no such request.

The test records each request that the client sends and validates it against the spec. A request is valid when it passes both rules.

| Rule | The request breaks it when |
| --- | --- |
| Operation | The spec defines no operation for the method and the path of the request. |
| Body | The body breaks the request schema: a required field is missing, or a value has another `type`, or is not in the `enum`. The [response body rules](provider-tests.md#response-body) apply to the request body, and an extra field is not a break because a request schema stays open. |

The run needs a non-zero count of operations. A run that calls nothing has tested nothing. Treat a count of zero as a failure of the run.

## Tolerance tests

The test serves each variant to the client and calls the operation. The client must not reject the variant, and what it reads from the answer must have the type that the spec gives it.

Each variant is built from a response example of the spec. The test reads the example from the file when it runs, then changes one thing.

| Variant | Requirement | Built from | Not applicable when |
| --- | --- | --- | --- |
| `extra-field` | C-3 | A success example, with one more field that the response schema does not name. | No response example is an object. |
| `unknown-enum-value` | C-4 | A success example, with the value of an enumerated field replaced by one that the `enum` does not list. | No response example holds an enumerated field. |
| `omitted-optional-field` | C-5 | A success example, without a field that the `required` list does not name. | No response example holds an optional field. |
| `null` | C-5 | A success example, with a field that the schema marks `nullable` set to `null`. | No response example holds a nullable field. |
| `documented-error` | C-6 | An error example of a response under a status code, served with that status as it stands. | No operation documents an error response with an example. |

A variant that is not applicable is a result, not a pass: the report says so and names the reason. A variant whose example sits in an operation that no call reaches reports the reason `no call reaches the operation that holds the example`. A `null` in a field that the schema does not mark `nullable` is not a variant. It is a conformance failure of the provider.

## Checks

Each check is named for what it asserts. A check reports one finding for each call that breaks it. The run fails when one check reports a finding.

| Check | Requirement | Fails when | Fix hint |
| --- | --- | --- | --- |
| `request-breaks-schema` | C-1 | The body of a request that the client sends breaks the request schema. | `send a request body that matches the request schema in the spec.` |
| `request-operation-undefined` | C-1 | The client sends a request to an operation that the spec does not define. | `call an operation that the spec defines, or add the operation to the spec.` |
| `client-rejects-extra-field` | C-3 | The client raises on the `extra-field` variant, or reads it as the wrong type. | `ignore a response field that the spec does not name.` |
| `client-rejects-unknown-enum-value` | C-4 | The client raises on the `unknown-enum-value` variant, or loses a required field. | `accept an enumerated value that the spec does not list, and keep the required fields.` |
| `client-rejects-omitted-optional-field` | C-5 | The client raises on the `omitted-optional-field` variant, or reads it as the wrong type. | `treat an optional field that the response omits as absent.` |
| `client-rejects-null` | C-5 | The client raises on the `null` variant, or reads it as the wrong type. | `accept a null in a field that the spec marks nullable.` |
| `client-rejects-documented-error` | C-6 | The client raises on the `documented-error` variant, or does not read it as an error. | `handle each error response that the spec documents.` |

## Shared examples

The examples are in the OpenAPI file, and the [shared example rules](provider-tests.md#shared-examples) of the provider test apply here: the generated test reads each example from the file when it runs, no test file repeats the body of an example, and a test file names an example by its key.

The consumer tests add two points:

- A variant is built from an example when the test runs. The test file holds the rule that changes the example, never the changed body.
- The provider conformance test and the consumer tests read the same file. A change to an example changes the request that the provider test sends, the call that the client makes, and the variants that the client must tolerate.

## Interface only

A generated consumer test asserts what the client reads from an answer. It never asserts what business logic computes, and it never asserts the status code of the provider's answer.

| Assertion | Allowed |
| --- | --- |
| The result is of the kind that the answer calls for: the client's order type for a success, its error type for a documented error. | Yes |
| A field that the client reads is present, and has the type that the spec gives it. | Yes |
| A field that the spec marks `nullable` is `null` or has its type. | Yes |
| A value that business logic computes, such as a total, a date, or a state change. | No |
| A value equal to a value of an example. The test would repeat the example. | No |
| The status code of the answer. The spec and the provider conformance test own it. | No |

A test that makes a forbidden assertion is a defect of the generated test. The client reads the status code, and a documented error is handled when the client returns its error type.

## Failure message

Each finding is one message with three parts, in this order.

1. The check.
2. The location in the spec: a JSON pointer into the OpenAPI file. `request-breaks-schema` points to the `requestBody` of the operation. `request-operation-undefined` points to `#/paths`, because the operation is not there. A tolerance check points to the response that the variant was built from. Write `/` inside a path as `~1`.
3. The subject, the problem, and one fix hint. A request check names the request. A tolerance check names the variant, the operation, the status that the test served, and the body that it served. The problem is one sentence for each rule that the request breaks, or the exception or failed assertion of the client. The hint is in the form `Fix: <hint>`.

The request is the method and path in backticks. A request with a body adds `with body` and the body in backticks. The [failure shape](../profiles/rest.md#failure-shape) of the profile applies.

After the findings, the report prints the count of operations and the count of requests that the run checked, then one result line for each of the five variants in the order of the [variant table](#tolerance-tests). A result is `passed`, `failed`, or `not applicable` with its reason in parentheses.

```text
request-breaks-schema #/paths/~1orders/post/requestBody Request `POST /orders` with body `{"sku": "widget"}`. The body is missing the required field `quantity`. Fix: send a request body that matches the request schema in the spec.
operations: 2
requests: 3
variant extra-field: passed
variant unknown-enum-value: passed
variant omitted-optional-field: passed
variant null: passed
variant documented-error: passed
```

A run that passes prints no finding. It prints the count of operations, which is more than zero, the count of requests, and five variant results.

```text
operations: 2
requests: 3
variant extra-field: passed
variant unknown-enum-value: passed
variant omitted-optional-field: passed
variant null: passed
variant documented-error: passed
```

## Tools

The suggested tool for each stack, and its pin, is in [tool-stacks](../tool-stacks.md). The pin is not repeated here.

| Stack | Request validation | Tolerance |
| --- | --- | --- |
| `node` | prism | prism |
| `spring-boot` | openapi-request-validator | wiremock |
| `dotnet` | Microsoft.OpenApi | prism |
| `cli` | prism-docker | prism-docker |

Prism serves the spec as a mock. Start it with `prism mock <spec> -p <port> -h 127.0.0.1` and point the client at it. For the request tests, a request that breaks the spec gives a signal that Prism names.

| Check | Prism signal |
| --- | --- |
| `request-breaks-schema` | Status `400`, with the error example that the spec documents for the operation. The spec must document a `400` response. |
| `request-operation-undefined` | `NO_METHOD_MATCHED_ERROR` for a defined path with another method, and `NO_PATH_MATCHED_ERROR` for an undefined path. |

For the tolerance tests, Prism serves only the `documented-error` variant: send `Prefer: code=<status>` to serve the documented error example of that status as it stands. The transport of the test serves the other four variants, because each one changes an example and no mock serves a body that the spec does not hold.

## Mutations

The [mutation rules](provider-tests.md#mutations) apply. For these rows the party under test is the client, so the scratch copy is a copy of the client with the defect. A row seeds one defect and names the check that must fail.

| Mutation | Seeded into the client | Expected failing check | The message names |
| --- | --- | --- | --- |
| `omits-required-field` | A request that the client builds leaves out a required field, such as `quantity`. | `request-breaks-schema` | `the required field` and the field |
| `sends-wrong-type` | A request that the client builds holds a field of another type, such as `quantity` as a string. | `request-breaks-schema` | The field, its type, and the type that the schema asks for |
| `calls-undefined-operation` | The client calls an operation that the spec does not define, such as `DELETE /orders/{id}`. | `request-operation-undefined` | The method and the path |
| `rejects-extra-response-field` | The client raises when a response holds a field that the schema does not name. | `client-rejects-extra-field` | The variant `extra-field` |
| `rejects-unknown-enum-value` | The client raises when an enumerated field holds a value that the `enum` does not list. | `client-rejects-unknown-enum-value` | The variant `unknown-enum-value` |
| `requires-optional-field` | The client raises when a response omits an optional field. | `client-rejects-omitted-optional-field` | The variant `omitted-optional-field` |
| `rejects-null` | The client raises when a field holds a `null`. | `client-rejects-null` | The variant `null` |
| `rejects-error-response` | The client reads an error response as a success, so it raises. | `client-rejects-documented-error` | The variant `documented-error` |

## Limits

- The request validation reads the operation and the request body. It reads `type`, `nullable`, `enum`, `properties`, `required`, `additionalProperties: false`, and `items`. It does not judge a path parameter, a query parameter, or a header.
- A variant changes a top-level field of an example. It does not change a nested field, and it does not follow `allOf`, `oneOf`, `anyOf`, or a `$ref` that points outside the file.
- A response under a range (`4XX`) or `default` is not served, because it has no status code to serve.
- The test judges the client by what it raises and by the type of what it reads. It does not judge what the client does with the value next.
