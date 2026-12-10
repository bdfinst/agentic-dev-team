# REST provider diff

The rules of the provider breaking-change diff test type of the [REST profile](../profiles/rest.md#test-types). The diff compares the spec under test with the baseline spec. It fails when the spec breaks a consumer that follows the baseline. It starts no service and sends no request.

The diff covers requirement P-5. Its checklist item is in the [contract test checklist](../../../../knowledge/contract-test-checklist.md).

Two placeholders stand for the two inputs of every command on this page:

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
