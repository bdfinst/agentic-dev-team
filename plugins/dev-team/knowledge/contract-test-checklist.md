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
