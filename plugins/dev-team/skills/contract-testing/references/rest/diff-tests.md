# REST breaking-change diff

The rules of the breaking-change diff test type of the [REST profile](../profiles/rest.md#test-types). It has two diffs. Neither starts a service or sends a request.

- The provider diff compares the spec under test with the baseline spec. It fails when the spec breaks a consumer that follows the baseline. It covers requirement P-5.
- The [consumer diff](#consumer-diff) compares the consumer's pinned spec with the latest spec. It fails when the latest spec removes what the client uses. It covers requirement C-2.

The checklist items are in the [contract test checklist](../../../../knowledge/contract-test-checklist.md).

Two placeholders stand for the two inputs of every provider command:

- `<spec>` is the path of the spec file under test.
- `<baseline-spec>` is the path of the copy of that spec at the baseline. The run supplies it. This page does not say how the run finds the baseline.

## Breaking changes

Each class is named for what it asserts. A class reports one finding for each place in the spec that breaks it. The diff fails when one class reports a finding.

| Class | Fails when | Names | Fix hint |
| --- | --- | --- | --- |
| `field-removed` | A request body or a response body has a field in the baseline that the spec does not have. | The field | `restore <name>, or publish the removal as a new API version.` |
| `operation-removed` | The baseline has an operation that the spec does not have. A removed path removes each of its operations. | The method and path, such as `DELETE /orders/{id}` | `restore <name>, or publish the removal as a new API version.` |
| `parameter-removed` | An operation in both has a parameter in the baseline that the spec does not have. A parameter is one name in one location (`path`, `query`, `header`, or `cookie`). | The parameter | `restore <name>, or publish the removal as a new API version.` |
| `status-code-removed` | An operation in both has a response status in the baseline that the spec does not have. | The status code | `restore the <name> response, or publish the removal as a new API version.` |
| `response-enum-value-removed` | A response field has an enum value in the baseline that the spec does not have. | The enum value | `restore <name>, or publish the removal as a new API version.` |
| `required-field-added` | A request body has a new field that its `required` list names. | The field | `remove <name> from the required list.` |

## Narrowed types

A narrowed type is a change that makes a request or a response accept or return less than the baseline. Four changes narrow a type. Each is a class.

| Class | Fails when | Names | Fix hint |
| --- | --- | --- | --- |
| `type-changed` | A field in a request body or a response body has a different `type` than in the baseline. | The field | `restore the previous type of <name>.` |
| `maximum-lowered` | A field in a request body has a `maximum` that is lower than the baseline `maximum`. | The field | `restore the previous maximum of <name>.` |
| `minimum-raised` | A field in a request body has a `minimum` that is higher than the baseline `minimum`. | The field | `restore the previous minimum of <name>.` |
| `optional-field-made-required` | A field in a request body is not in the baseline `required` list and is in the `required` list of the spec. | The field | `remove <name> from the required list.` |

A response that lowers its own `maximum` or raises its own `minimum` stays compatible: a consumer that accepts the old range accepts the new one. A response field that becomes required is also compatible. These changes pass.

## Additive changes

A change that adds an optional field passes. The report lists it with the class `additive`, so a reviewer sees what the release adds.

| Class | Reported when | Names |
| --- | --- | --- |
| `additive` | A request body or a response body has a new field that its `required` list does not name. | The field |

## Failure message

Each finding is one message with three parts, in this order.

1. The class.
2. The location in the spec: a JSON pointer into the OpenAPI file, such as `#/components/schemas/Order`. For a removal, the location is where the item sat in the baseline. Write `/` inside a path or a name as `~1`.
3. The problem, then one fix hint, in the form `<problem> Fix: <hint>`. The problem names the changed field, operation, parameter, status code, or enum value in backticks. An `additive` line has no hint.

The [failure shape](../profiles/rest.md#failure-shape) of the profile applies: the class is what failed, the location is where in the spec, and the hint is the one next step.

Examples:

```text
field-removed #/components/schemas/Order Field `sku` was removed. Fix: restore sku, or publish the removal as a new API version.
additive #/components/schemas/Order Optional field `trackingUrl` was added.
```

The report prints each finding of a breaking class under the heading `breaking`, and each `additive` line under the heading `additive`. A run with no breaking finding passes.

## Commands

The suggested diff tool for each stack, and its pin, is in [tool-stacks](../tool-stacks.md). `<pin>` in a command is that pin. The diff tool decides the exit code. A non-zero exit code fails the merge gate.

| Stack | Command |
| --- | --- |
| `node` | `oasdiff breaking <baseline-spec> <spec> --severity-levels oasdiff-severity-levels.txt --fail-on ERR` |
| `cli` | `docker run --rm -v "$PWD:/work:ro" -w /work tufin/oasdiff:v<pin> breaking <baseline-spec> <spec> --severity-levels oasdiff-severity-levels.txt --fail-on ERR` |
| `spring-boot` | `java -jar openapi-diff-cli-<pin>-all.jar <baseline-spec> <spec> --fail-on-incompatible` |
| `dotnet` | `openapi-diff -o <baseline-spec> -n <spec> -m diff-report.md` |

For `oasdiff`, run the report with the same files and the same severity file:

```text
oasdiff changelog <baseline-spec> <spec> --severity-levels oasdiff-severity-levels.txt
```

Print each entry of level `info` as an `additive` line. The `cli` stack runs the same two commands through the same image.

### Severity configuration for oasdiff

`oasdiff` fails on a change of level `error`. It reports five of the breaking classes at a lower level, so the run writes this file next to the commands. It raises those five to `error`.

```text title="oasdiff-severity-levels.txt"
request-parameter-removed err
request-property-removed err
response-optional-property-removed err
response-property-enum-value-removed err
response-non-success-status-removed err
```

| `oasdiff` check | Class it gates | Level without the file |
| --- | --- | --- |
| `request-parameter-removed` | `parameter-removed` | `warning` |
| `request-property-removed` | `field-removed` (request) | `warning` |
| `response-optional-property-removed` | `field-removed` (response, optional field) | `info` |
| `response-property-enum-value-removed` | `response-enum-value-removed` | `info` |
| `response-non-success-status-removed` | `status-code-removed` (a non-success status) | `info` |

The other classes fail at the default level: `api-removed-without-deprecation`, `response-required-property-removed`, `response-success-status-removed`, `request-property-type-changed`, `response-property-type-changed`, `request-property-max-decreased`, `request-property-min-increased`, `request-property-became-required`, and `new-required-request-property`.

Each failure names the changed item. The item is in backticks in the message, except for a removed operation: `oasdiff` prints it on the `in API <method> <path>` line.

```text
error [response-non-success-status-removed] at <spec>
 in API GET /orders/{id}
  removed the non-success response with the status `404`
```

### Coverage of the other tools

`openapi-diff` and the .NET tool have no setting that raises a level. Their exit code follows their own rule for an incompatible change. This table is the result of each tool at its pin in [tool-stacks](../tool-stacks.md) on one spec for each class.

| Class | `openapi-diff` | .NET tool |
| --- | --- | --- |
| `field-removed` (response, required field) | fails, names the field | fails, names the field |
| `field-removed` (response, optional field) | passes | fails, names the field |
| `field-removed` (request) | passes | passes |
| `operation-removed` | fails, names the operation | fails, no message |
| `parameter-removed` | fails, names the parameter | fails, names the parameter |
| `status-code-removed` | fails, names the status | fails, names the status |
| `response-enum-value-removed` | passes | passes |
| `type-changed` | fails, names the field | fails, names the field |
| `maximum-lowered` | fails, no name | passes |
| `minimum-raised` | fails, no name | passes |
| `optional-field-made-required` | fails, no name | fails, names the field |
| `required-field-added` | fails, no name | fails, names the field |
| An added optional field | passes | passes |

A class marked `passes` is a breaking change the tool does not catch. A `no name` or `no message` result fails the gate without naming the changed item. On those stacks, the run reports the classes the tool does not gate. To gate every class, change the diff tool to `oasdiff` in the tool choice.

## Limits

- The checks cover OpenAPI 3.0 bodies as JSON. They compare `properties` and `items`. They do not compare `allOf`, `oneOf`, `anyOf`, or a `$ref` that points outside the file.
- `maximum-lowered` and `minimum-raised` compare a `maximum` or `minimum` that both specs set. A bound that the spec adds where the baseline had none is not a class here.
- A diff tool may fail on a change that no class names. `oasdiff` also fails on an added response enum value, a raised response `maximum`, and a required request parameter that the spec adds. Such a failure is still a failure.
- `parameter-removed` does not compare the schema of a parameter.

## Consumer diff

The consumer diff compares two copies of the provider's spec. It fails only when a change in the latest spec breaks something that the client calls. A removal that the client never uses passes. The diff gates the merge, as the [REST profile](../profiles/rest.md#test-types) says.

Three placeholders stand for the inputs of every command in this section:

- `<pinned-spec>` is the path of the provider spec at the version that the consumer pinned.
- `<latest-spec>` is the path of the latest published spec of the provider.
- `<call-list>` is the path of the client's call list.

The run supplies all three. This page does not say how the run finds the pinned spec or the latest spec.

### Call list

The call list holds one entry for each operation that the client calls. An entry names the operation as the method and the path, and the names of the parameters that the client sends in it.

```json title="call-list.json"
[
  { "operation": "POST /orders", "parameters": [] },
  { "operation": "GET /orders/{id}", "parameters": ["id", "expand"] }
]
```

The run builds the list from the generated consumer request tests. Each of those tests names its operation and the parameters it sends. When the project has no generated consumer request test, the run has no call list. The client then counts as using every operation and parameter of the pinned spec, and the report says `no call list`.

### Consumer classes

The consumer diff checks two classes of the [provider diff](#breaking-changes). It reports a finding of a class only when the call list uses the removed item.

| Class | Fails when | Names | Fix hint |
| --- | --- | --- | --- |
| `operation-removed` | The pinned spec has an operation that the latest spec does not have, and the call list names that operation. A removed path removes each of its operations. | The method and path, such as `DELETE /orders/{id}` | `stop calling <name>, or ask the provider to restore it.` |
| `parameter-removed` | An operation in both specs has a parameter in the pinned spec that the latest spec does not have, and the call list names that parameter for that operation. | The parameter | `stop sending <name>, or ask the provider to restore it.` |

A finding has the same [three parts](#failure-message) as a provider finding: the class, the location in the pinned spec, and the problem with one fix hint.

```text
operation-removed #/paths/~1orders~1{id}/delete Operation `DELETE /orders/{id}` was removed. Fix: stop calling DELETE /orders/{id}, or ask the provider to restore it.
```

The diff fails when it reports one finding.

### Consumer commands

The suggested diff tool for each stack, and its pin, is in [tool-stacks](../tool-stacks.md). The consumer diff runs the provider command for `oasdiff` with three changes: `<baseline-spec>` becomes `<pinned-spec>`, `<spec>` becomes `<latest-spec>`, and `-f json` replaces `--fail-on ERR`. The exit code of the tool does not decide the result, because the tool fails on a removal that the client never uses. The [filter](#filtering-by-the-call-list) decides.

| Stack | Command |
| --- | --- |
| `node` | `oasdiff breaking <pinned-spec> <latest-spec> --severity-levels oasdiff-severity-levels.txt -f json` |
| `cli` | `docker run --rm -v "$PWD:/work:ro" -w /work tufin/oasdiff:v<pin> breaking <pinned-spec> <latest-spec> --severity-levels oasdiff-severity-levels.txt -f json` |

Write the same `oasdiff-severity-levels.txt` as the [provider diff](#severity-configuration-for-oasdiff). The `spring-boot` and `dotnet` stacks have no consumer command: their diff tools print no entry that the filter can read. On those stacks, the run reports that the consumer diff is not gated. To gate it, change the diff tool to `oasdiff` in the tool choice.

### Filtering by the call list

The command prints one JSON entry for each change. Each entry has an `id`, a `text`, an `operation` (the method), and a `path`. The filter keeps an entry when its check is in this table and the call list uses what the entry removes.

| `oasdiff` check | Class it gates |
| --- | --- |
| `api-removed-without-deprecation` | `operation-removed` |
| `api-path-removed-without-deprecation` | `operation-removed` |
| `request-parameter-removed` | `parameter-removed` |

1. Drop each entry whose check is not in the table.
2. Join the `operation` and the `path` of an entry as `<method> <path>`. Drop the entry when the call list has no entry for that operation.
3. Keep an `operation-removed` entry.
4. For a `parameter-removed` entry, take the last backticked word of its `text`, which is the parameter. Keep the entry only when the call list names that parameter for that operation.

The consumer diff passes when no entry stays. Each entry that stays is one finding. The finding names the operation, or for a parameter, the backticked parameter name.

### Limits

- The consumer diff gates the removal of an operation and the removal of a parameter. A change to a field, a type, a status code, or an enum value is not filtered by the call list, so the consumer diff does not gate it.
- A call lists a parameter by its name. Two parameters of one operation with the same name in two locations are one parameter here.
