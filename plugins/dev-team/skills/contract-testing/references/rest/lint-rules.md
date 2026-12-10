# REST lint rules

The rules of the spec lint test type of the [REST profile](../profiles/rest.md#test-types). The lint reads the OpenAPI file and fails on a spec that breaks a rule. It starts no service and sends no request.

The rules cover the response and error requirements P-2, P-3, P-4, and X-3. Each rule has one checklist item in the [contract test checklist](../../../../knowledge/contract-test-checklist.md).

## Rules

Each rule is named for what it asserts. A rule reports one finding for each place in the spec that breaks it.

| Rule | Requirement | Fails when | Location of a finding | Fix hint |
| --- | --- | --- | --- | --- |
| `response-schemas-closed` | P-2 | An object schema in a response body does not set `additionalProperties` to `false`. This includes an object nested in that schema. | The object schema | `set additionalProperties: false on this schema.` |
| `required-fields-listed` | P-3 | An object schema that has `properties` has no `required` list. | The object schema | `add a required list that names each field that is always present.` |
| `optional-fields-state-nullable` | P-3 | A field that the `required` list of its schema does not name has no `nullable` value of `true` or `false`. A schema with no `required` list is judged by `required-fields-listed` only. | The field, as `properties/<name>` of its schema | `add nullable: true or nullable: false to <name>.` |
| `operations-list-error-responses` | P-4 | The `responses` of an operation have no `4xx` status, no `4XX` range, and no `default` response. A `5xx` response does not count. | The `responses` of the operation | `add a 4xx or default response with a body schema.` |
| `operation-bodies-have-examples` | X-3 | A request body or a response body has neither `example` nor `examples`. | The media type of the body | `add an examples entry with a value to this media type.` |

A rule reads the spec after it follows each local `$ref`. A schema that two operations share is one finding, at the place where the spec defines the schema.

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

Spectral is the suggested spec lint tool in [tool-stacks](../tool-stacks.md). Write these two files at the repository root, next to each other. Spectral reads `.spectral.yaml` from the directory it runs in.

```yaml title=".spectral.yaml"
extends: [[spectral:oas, recommended]]
functionsDir: ./spectral-functions
functions: [optionalFieldsStateNullable]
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

Run the lint with `spectral lint <spec file>` from the directory that holds the two files. A finding of severity `error` gives a non-zero exit code, which fails the merge gate.

## Limits

- The rules cover OpenAPI 3.0. They use the `nullable` keyword, which OpenAPI 3.1 replaces with a `null` type.
- `response-schemas-closed` fails a response schema that is a map, such as an object with `additionalProperties` set to a schema. Declare the map's keys, or record the schema as an exception in the review.
- `operation-bodies-have-examples` checks that an example exists. It does not check that the example matches its schema. The `recommended` rules that the ruleset extends do check that.
