# REST lint rules

The rules of the spec lint test type of the [REST profile](../profiles/rest.md#test-types). The lint reads the OpenAPI file and fails on a spec that breaks a rule. It starts no service and sends no request.

The rules cover the response and error requirements P-2, P-3, P-4, and X-3, and the request requirement P-6. Each rule belongs to one item of the [contract test checklist](../../../../knowledge/contract-test-checklist.md). `required-fields-listed` and `optional-fields-state-nullable` share the item `Required and nullable fields are explicit`.

## Rules

Each rule is named for what it asserts. A rule reports one finding for each place in the spec that breaks it.

| Rule | Requirement | Fails when | Location of a finding | Fix hint |
| --- | --- | --- | --- | --- |
| `response-schemas-closed` | P-2 | An object schema in a response body does not set `additionalProperties` to `false`. This includes an object nested in that schema. | The object schema | `set additionalProperties: false on this schema.` |
| `required-fields-listed` | P-3 | An object schema that has `properties` has no `required` list. | The object schema | `add a required list that names each field that is always present.` |
| `optional-fields-state-nullable` | P-3 | A field that the `required` list of its schema does not name has no `nullable` value of `true` or `false`. A schema with no `required` list is judged by `required-fields-listed` only. | The field, as `properties/<name>` of its schema | `add nullable: true or nullable: false to <name>.` |
| `operations-list-error-responses` | P-4 | The `responses` of an operation have no `4xx` status, no `4XX` range, and no `default` response. A `5xx` response does not count. | The `responses` of the operation | `add a 4xx or default response with a body schema.` |
| `operation-bodies-have-examples` | X-3 | A request body or a response body has neither `example` nor `examples`. | The media type of the body | `add an examples entry with a value to this media type.` |
| `request-schemas-stay-open` | P-6 | An object schema in a request body sets `additionalProperties` to `false`, and the schema does not record the [reject-unknown-fields exception](#strict-request-exception) with a non-empty reason. This includes an object nested in that schema. | The object schema | `remove additionalProperties: false from this schema.` |

A rule reads the spec after it follows each local `$ref`. A schema that two operations share is one finding, at the place where the spec defines the schema.

## Strict-request exception

A provider may need to reject unknown request fields, for example when a partner requires strict validation. The team records that choice in the spec, on the closed request schema, and the rule `request-schemas-stay-open` then passes the schema.

```yaml
components:
  schemas:
    NewOrder:
      type: object
      additionalProperties: false
      x-contract-testing-reject-unknown-fields:
        reason: The payment partner requires strict request validation.
```

The marker is the vendor extension `x-contract-testing-reject-unknown-fields`, with a `reason` string. A reason is required. The choice follows from four properties:

- OpenAPI allows an `x-` key on a schema object, so every spec validator accepts the marker and none changes its behavior.
- The marker sits on the schema it excuses, so the reviewer of a schema change sees the exception in the same diff hunk.
- The marker is data in the parsed spec. A YAML comment is gone after parsing, so no lint rule can find it.
- The key name starts with the skill name, so it does not collide with another tool's extension.

| Schema state | Result | Fix hint |
| --- | --- | --- |
| Closed, no exception | `request-schemas-stay-open` finding | `remove additionalProperties: false from this schema.` |
| Closed, exception without a usable reason | `request-schemas-stay-open` finding | `add a non-empty reason string to x-contract-testing-reject-unknown-fields.` |
| Closed, exception with a usable reason | Passes. The exception is [honored](#honored-exceptions). | None |
| Open | Passes. Nothing is listed. | None |

A usable reason is a string that holds a character other than white space. A missing `reason`, an empty or blank string, a value that is not a string, and an exception that is not an object are all unusable.

The exception covers `request-schemas-stay-open` only. An open response schema in the same spec still fails `response-schemas-closed`, and every other rule still applies. The exception is read on the schema that sets `additionalProperties: false`. It does not pass an object nested in that schema.

## Honored exceptions

The lint run lists every honored exception, so a reviewer sees each place where the spec rejects unknown fields and why. An exception is honored when a closed request schema records it with a usable reason. An exception on an open schema or on a response schema excuses nothing, so the lookup does not list it.

The shipped ruleset reports each honored exception as a result of the rule below. Its severity is `info`, so it never changes the exit code of the lint. The result holds the location of the schema and the reason.

The report reads these results and prints the schema name and the reason for each one. The schema name is the key under `#/components/schemas/` when the location is a named component schema. Otherwise it is the location.

| Rule | Severity | Message |
| --- | --- | --- |
| `reject-unknown-fields-exception-honored` | info | `Exception honored. Reason: <reason>` |

## Failure message

Each finding is one message with three parts, in this order.

1. The rule name.
2. The location in the spec: a JSON pointer into the OpenAPI file, such as `#/components/schemas/Order`. Write `/` inside a path or a name as `~1`.
3. The problem, then one fix hint, in the form `<problem> Fix: <hint>`. The hint names the keyword to change. It never reads "fix the schema".

The [failure shape](../profiles/rest.md#failure-shape) of the profile applies: the rule name is what failed, the location is where in the spec, and the hint is the one next step.

Example:

```text
response-schemas-closed #/components/schemas/Order Response object schema is open. Fix: set additionalProperties: false on this schema.
```

## Ruleset for spectral

Spectral is the suggested spec lint tool in [tool-stacks](../tool-stacks.md). Write these files at the repository root, with the JavaScript files in `spectral-functions/`. Spectral reads `.spectral.yaml` from the directory it runs in.

```yaml title=".spectral.yaml"
extends: [[spectral:oas, recommended]]
functionsDir: ./spectral-functions
functions: [optionalFieldsStateNullable, rejectUnknownFieldsException]
rules:
  response-schemas-closed:
    description: Each object in a response schema sets additionalProperties to false (P-2).
    message: "Response object schema is open. Fix: set additionalProperties: false on this schema."
    severity: error
    given:
      - "$.paths[*][*].responses[*].content[*][?(@property === 'schema' && @.type === 'object')]"
      - "$.paths[*][*].responses[*].content[*].schema..[?(@ && @.type === 'object')]"
    then:
      function: schema
      functionOptions:
        schema:
          required: [additionalProperties]
          properties:
            additionalProperties: {const: false}
  required-fields-listed:
    description: Each object schema with properties lists its required fields (P-3).
    message: "Object schema lists no required fields. Fix: add a required list that names each field that is always present."
    severity: error
    given:
      - "$.paths[*][*].requestBody.content[*][?(@property === 'schema' && @.type === 'object' && @.properties)]"
      - "$.paths[*][*].requestBody.content[*].schema..[?(@ && @.type === 'object' && @.properties)]"
      - "$.paths[*][*].responses[*].content[*][?(@property === 'schema' && @.type === 'object' && @.properties)]"
      - "$.paths[*][*].responses[*].content[*].schema..[?(@ && @.type === 'object' && @.properties)]"
      - "$.components.schemas..[?(@ && @.type === 'object' && @.properties)]"
    then:
      field: required
      function: defined
  optional-fields-state-nullable:
    description: Each optional field states nullable true or nullable false (P-3).
    message: "{{error}}"
    severity: error
    given:
      - "$.paths[*][*].requestBody.content[*][?(@property === 'schema' && @.type === 'object' && @.properties)]"
      - "$.paths[*][*].requestBody.content[*].schema..[?(@ && @.type === 'object' && @.properties)]"
      - "$.paths[*][*].responses[*].content[*][?(@property === 'schema' && @.type === 'object' && @.properties)]"
      - "$.paths[*][*].responses[*].content[*].schema..[?(@ && @.type === 'object' && @.properties)]"
      - "$.components.schemas..[?(@ && @.type === 'object' && @.properties)]"
    then:
      function: optionalFieldsStateNullable
  request-schemas-stay-open:
    description: A closed request schema records the reject-unknown-fields exception with a reason (P-6).
    message: "{{error}}"
    severity: error
    given: &requestObjectSchemas
      - "$.paths[*][*].requestBody.content[*][?(@property === 'schema' && @.type === 'object')]"
      - "$.paths[*][*].requestBody.content[*].schema..[?(@ && @.type === 'object')]"
    then:
      function: rejectUnknownFieldsException
      functionOptions: {report: violations}
  reject-unknown-fields-exception-honored:
    description: Lists each reject-unknown-fields exception that the ruleset honors (P-6).
    message: "{{error}}"
    severity: info
    given: *requestObjectSchemas
    then:
      function: rejectUnknownFieldsException
      functionOptions: {report: honored}
  operations-list-error-responses:
    description: Each operation lists a 4xx response or a default response (P-4).
    message: "Operation lists no 4xx response and no default response. Fix: add a 4xx or default response with a body schema."
    severity: error
    given: "$.paths[*][*].responses"
    then:
      function: schema
      functionOptions:
        schema:
          not:
            propertyNames:
              not: {pattern: "^(4[0-9]{2}|4XX|default)$"}
  operation-bodies-have-examples:
    description: Each request body and each response body has an example (X-3).
    message: "Body has no example. Fix: add an examples entry with a value to this media type."
    severity: error
    given:
      - "$.paths[*][*].requestBody.content[*]"
      - "$.paths[*][*].responses[*].content[*]"
    then:
      function: schema
      functionOptions:
        schema:
          anyOf:
            - required: [example]
            - required: [examples]
```

```js title="spectral-functions/optionalFieldsStateNullable.js"
module.exports = (schema, _options, context) => {
  if (!Array.isArray(schema.required)) return [];
  return Object.entries(schema.properties)
    .filter(([name, field]) => !schema.required.includes(name) && typeof field.nullable !== 'boolean')
    .map(([name]) => ({
      message: `Optional field ${name} does not state nullability. Fix: add nullable: true or nullable: false to ${name}.`,
      path: [...context.path, 'properties', name],
    }));
};
```

```js title="spectral-functions/rejectUnknownFieldsException.js"
const KEY = 'x-contract-testing-reject-unknown-fields';

module.exports = (schema, options) => {
  if (schema.additionalProperties !== false) return [];
  const exception = schema[KEY];
  const reason = exception && typeof exception.reason === 'string' ? exception.reason.trim() : '';
  if (options.report === 'honored') {
    if (!reason) return [];
    return [{message: `Exception honored. Reason: ${reason}`}];
  }
  if (reason) return [];
  if (KEY in schema) {
    return [{message: `Reject-unknown-fields exception has no reason. Fix: add a non-empty reason string to ${KEY}.`}];
  }
  return [{message: 'Request object schema rejects unknown fields. Fix: remove additionalProperties: false from this schema.'}];
};
```

Run the lint with `spectral lint <spec file>` from the directory that holds the two files. A finding of severity `error` gives a non-zero exit code, which fails the merge gate. A result of severity `info` is an honored exception, and it does not change the exit code.

## Limits

- `required-fields-listed` and `optional-fields-state-nullable` apply only to an object schema that has a `properties` key. A schema with `properties: {}` has one, and an object schema with no `properties` key passes both rules.
- The rules cover OpenAPI 3.0. They use the `nullable` keyword, which OpenAPI 3.1 replaces with a `null` type.
- `response-schemas-closed` fails a response schema that is a map, such as an object with `additionalProperties` set to a schema. Declare the map's keys, or record the schema as an exception in the review.
- `operation-bodies-have-examples` checks that an example exists. It does not check that the example matches its schema. The `recommended` rules that the ruleset extends do check that.
