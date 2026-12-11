# Contract test checklist

Reference file for `/contract-testing` and `microservice-testing.md`. It lists what a consumer and a provider contract test suite must consider. A run marks each item covered, not applicable, or a gap. A gap is reported and never blocks the run.

The core section applies to every protocol. A protocol section extends the core section for one protocol. No item names a tool.

## Item syntax

Each section holds one table. Each row is one item. A parser reads the tables, so keep the syntax fixed:

```markdown
## Section name

| Name | Side | Evidence |
| --- | --- | --- |
| Item name | consumer | What shows that the item is covered. |
```

- **Name:** a short noun phrase. It is unique in the file.
- **Side:** `consumer`, `provider`, or `both`.
- **Evidence:** what shows that the item is covered. Write one or two sentences.
- **Requirements:** an optional column. It holds one or more requirement IDs, separated by commas.
- Do not use the `|` character inside a cell.

Every cell must hold text. A row with an empty cell or an invalid side is an error, not a skipped item.

## Core

| Name | Side | Evidence |
| --- | --- | --- |
| Consumer asserts only what it reads | consumer | Each expectation names a response part that the client code reads. No expectation checks a value that business logic computes. |
| Consumer sends conforming requests | consumer | A test checks each request that the client builds against the contract. It fails when a request breaks the contract. |
| Consumer tolerates additive provider change | consumer | A test gives the client a response with an extra field, an unknown enumerated value, an omitted optional field, and a null. It fails when the client rejects any of them. |
| Consumer handles documented errors | consumer | A test gives the client each documented error response. It fails when the client mishandles one. |
| Consumer double comes from the contract | consumer | The double for the provider is generated from the contract or checked against it. No hand-written copy exists that nothing checks. |
| Live provider check runs on a schedule | consumer | A scheduled job runs the consumer's pinned contract against the provider's non-production endpoint. The merge pipeline does not wait on it. |
| Provider serves the contract | provider | A test calls each documented operation and checks the status code and body against the contract. It fails on a missing operation or an undocumented field, status, or error body. |
| Provider is verified for each consumer | provider | The provider pipeline replays each consumer's expectations. It fails when a change breaks one. |
| Contract documents error responses | both | Each operation in the contract lists its error responses and their shape. A check fails an operation that lists none. |
| Contract holds examples | both | Each operation in the contract has an example request and response. Tests read the examples from the contract. |
| Contract version is pinned and published | both | Each side names the contract version that it tests. The consumer double and the provider test use the same published version. |
| Breaking change is detected | both | The provider pipeline compares each contract change with the last released version. The consumer pipeline compares its pinned version with the latest. Either one fails on a break. |
| Contract tests run before merge | both | The merge pipeline runs the contract tests. A failing contract test blocks the merge. |
| Contract changes go through review | both | The contract file changes only through reviewed changes. The repository rules enforce this. |
| Every interface has a contract test | both | Each client call, message handler, and published message has a contract test or a recorded reason for none. |

## REST

The REST section extends the Core section. It follows Postel's law: be conservative in what you send and liberal in what you accept. A provider keeps its responses closed and its requests open. A consumer tolerates additive change in responses. Items are grouped by test type, whichever side they test, in this order: spec lint, breaking-change diff (the provider diff and the consumer diff), provider conformance, provider fuzzing, consumer request validation, consumer tolerance, then cross-cutting checks.

| Name | Side | Evidence | Requirements |
| --- | --- | --- | --- |
| Response schemas are closed | provider | A lint rule fails each response schema that allows undeclared fields. A response then cannot carry a field that the spec does not name. | P-2 |
| Required and nullable fields are explicit | provider | A lint rule fails each object schema with no list of required fields. It also fails each optional field that does not state whether it can be null. | P-3 |
| Operations list error statuses | provider | A lint rule fails each operation that lists no 4xx response and no default response. A 5xx response does not count. | P-4 |
| Request schemas stay open | provider | A lint rule fails each request schema that rejects unknown fields. A schema passes when the spec records the exception, with a reason, next to that schema. | P-6 |
| Every operation has examples | both | A lint rule fails each request body and each response body that has neither an example nor an examples entry. A body of an error response counts. | X-3 |
| Provider change is diffed against the last release | provider | The provider pipeline compares the spec with the last release. It fails when a field, operation, parameter, status code, or enumerated response value is removed, or when a type is narrowed. An additive change passes. | P-5 |
| Pinned spec is diffed against the latest | consumer | The consumer pipeline compares its pinned spec with the latest published spec. It fails when the pinned spec uses an operation or parameter that the latest spec removed. | C-2 |
| Provider responses match the spec | provider | A conformance test calls each documented operation. It fails on an undocumented field, a wrong status code, or an error body of the wrong shape. | P-1, P-3 |
| Provider accepts an extra request field | provider | A conformance test sends the request example that holds an extra field. It fails when the provider rejects the request, unless the spec records the reject-unknown-fields exception. | P-6 |
| Malformed requests never cause a server error | provider | A fuzzing run sends malformed requests with a fixed seed. It fails when the provider returns a 5xx status. Two runs with the same seed give the same result. | P-7 |
| Valid boundary requests are accepted | provider | A fuzzing run sends requests that hold a value at a documented minimum or maximum. It fails when the provider rejects one. | P-8 |
| Missing or invalid credentials return a documented status | provider | A fuzzing run sends requests with no credentials and with invalid credentials. It fails when the provider returns a status that the spec does not document. | P-9 |
| Client requests conform to the spec | consumer | A test checks each request that the client builds against the spec. It fails when a request breaks the spec. | C-1 |
| Client tolerates an extra response field | consumer | A test gives the client a response with a field that the spec does not name. It fails when the client rejects the response. | C-3 |
| Client tolerates an unknown enumerated value | consumer | A test gives the client a response with an enumerated value that the spec does not list. It fails when the client rejects the response or loses a required field. | C-4 |
| Client tolerates an omitted optional field and a null | consumer | A test gives the client a response that omits an optional field, and another response that holds a null. It fails when the client rejects either one. | C-5 |
| Client handles each documented error response | consumer | A test gives the client each error response that the spec documents. It fails when the client mishandles one. | C-6 |
| Spec changes only through pull requests | both | The repository rules allow a change to the spec file only through a reviewed pull request. A direct push fails. | X-1 |
| Consumer double and provider test use the same spec version | both | Each side names the published spec version that it tests. The pipeline fails when the two versions differ. | X-2 |
| Both sides read examples from the spec | both | Provider and consumer tests load their example bodies from the spec. No test file repeats an example body. | X-3 |
