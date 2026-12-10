# REST contract tools spike

Purpose: record that each tool suggested for a REST test type runs, at a pinned version, on a clean spec and on a planted defect. Slice 4 quotes these rows in `tool-stacks.md`. Each row below was run, not read from documentation.

This report covers the Node and Java stacks. The C# and command-line rows are added by a later step of the same slice.

A row is `checked` when the tool ran at its pin, passed on the clean input, and failed on the planted defect. Any other outcome is `not checked`: the row keeps the failing output and names an alternative.

Run on 2026-12-10, macOS arm64, Node 26.14.0, Python 3.15.3, Go 1.27.5 (builds oasdiff only), OpenJDK 21.0.13.1, Maven 3.10.2.

## Pins

| Tool | Pin | Installed with |
| --- | --- | --- |
| spectral | 6.17.1 | `npm install --save-exact @stoplight/spectral-cli@6.17.1` |
| redocly | 2.89.0 | `npm install --save-exact @redocly/cli@2.89.0` |
| oasdiff | 1.42.0 | `go install github.com/oasdiff/oasdiff@v1.42.0` |
| dredd | 14.1.0 | `npm install --save-exact dredd@14.1.0` |
| schemathesis | 4.35.3 | `uv pip install schemathesis==4.35.3` |
| prism | 5.16.0 | `npm install --save-exact @stoplight/prism-cli@5.16.0` |
| openapi-diff | 2.1.7 | `curl -O https://repo1.maven.org/maven2/org/openapitools/openapidiff/openapi-diff-cli/2.1.7/openapi-diff-cli-2.1.7-all.jar` |
| openapi-request-validator | 3.0.0 | Maven dependency `com.atlassian.oai:openapi-request-validator-core:3.0.0` |
| jackson-databind | 2.23.0 | Maven dependency `com.fasterxml.jackson.core:jackson-databind:2.23.0` |
| wiremock | 3.13.2 | `curl -O https://repo1.maven.org/maven2/org/wiremock/wiremock-standalone/3.13.2/wiremock-standalone-3.13.2.jar` |

## Fixtures

All files are in `docs/spikes/rest-contract-tools-spike/`.

| File | Role |
| --- | --- |
| `openapi.yaml` | Clean spec. Closed responses, open request, explicit `required`, 4xx responses, examples, and an extra-field request example |
| `openapi-additive.yaml` | Clean spec plus an optional `note` on `Order`. Clean input for the diff row, and the provider-newer-than-client case for the tolerance row |
| `openapi-defect.yaml` | Planted defects: open response schema, no error response on `getOrder`, `Order.sku` removed, `NewOrder.currency` newly required |
| `stub_provider.py` | Stdlib stub provider with modes `conforming`, `extra-field` (undocumented response field), and `server-error` (500 on a non-integer `quantity`) |
| `spectral-ruleset.yaml`, `redocly.yaml`, `oasdiff-severity-levels.txt`, `dredd-hooks.cjs` | Tool configuration used by the commands below |
| `tolerant_client.mjs` | Minimal Node consumer. Ignores unknown response fields; with `--strict` it rejects them |
| `RequestValidator.java` | Java consumer request check. Validates one request against the spec with `openapi-request-validator`; `--open-request` ignores the `additionalProperties` rule |
| `TolerantClient.java` | Minimal Java consumer. Jackson reads `Order` with `FAIL_ON_UNKNOWN_PROPERTIES` off; with `--strict` it is on |
| `wiremock/mappings/order-with-note.json` | WireMock stub of `GET /orders/o-1` that returns the `note` field, as the provider-newer-than-client case |

## Setup

Install the tools from the Pins table into a scratch directory, then run every command from `docs/spikes/rest-contract-tools-spike/` with the tool binaries on `PATH`. Start the stub and the mocks before the rows that need them, and stop them afterward.

The Java rows use `spectral` and `schemathesis` from the Node pins and run the `.java` fixtures in source-file mode. `$LIB` is a scratch directory that holds the jars of the two Maven dependencies in the Pins table. A scratch `pom.xml` that lists them, plus `mvn dependency:copy-dependencies -DoutputDirectory=$LIB`, fills it. `$JARS` holds the downloaded `openapi-diff` and `wiremock` jars.

```bash
python3 stub_provider.py 18080 conforming          # or extra-field, server-error
prism mock openapi.yaml -p 14010 -h 127.0.0.1      # rows that use port 14010
prism mock openapi-additive.yaml -p 14011 -h 127.0.0.1
java -jar $JARS/wiremock-standalone-3.13.2.jar --port 14020 --bind-address 127.0.0.1 --root-dir wiremock
```

## Results

Rows with a stub provider ran the clean input against the `conforming` stub and the defect input against the stub mode named in the Defect result column. The seeded fuzz rows ran twice per input with the same seed; both runs gave the same counts and verdict. The Java consumer request row ran four requests; the tolerance row ran against WireMock on port 14020.

| Row id | Test type | Stack | Tool | Command | Version | Output excerpt | Clean result | Defect result | State |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| node-lint-spectral | spec lint | node | spectral | `spectral lint -r spectral-ruleset.yaml --fail-severity=error openapi.yaml` | 6.17.1 | Clean: `No results with a severity of 'error' found!`. Defect (`openapi-defect.yaml`): `✖ 4 problems (4 errors, 0 warnings, 0 infos, 0 hints)` and `response-schema-closed #/components/schemas/Order: response schema is open; set additionalProperties: false` | pass (exit 0) | fail (exit 1; open response schema, no error response, two examples missing `currency`) | checked |
| node-lint-redocly | spec lint | node | redocly | `redocly lint --config redocly.yaml openapi.yaml` | 2.89.0 | Clean: `Woohoo! Your API description is valid.`. Defect (`openapi-defect.yaml`): `Operation must have at least one 4XX response.` and `❌ Validation failed with 3 errors.` | pass (exit 0) | fail (exit 1; no error response and two examples missing `currency`; the open response schema is not reported without a plugin rule) | checked |
| node-diff-oasdiff | provider diff | node | oasdiff | `oasdiff breaking openapi.yaml openapi-additive.yaml --severity-levels oasdiff-severity-levels.txt --fail-on ERR` | 1.42.0 | Clean: `No breaking changes to report, but the specs are different.`. Defect (`openapi-defect.yaml`): `4 changes: 4 error, 0 warning, 0 info` with `[new-required-request-property]`, `[response-required-property-removed]` twice, and `[response-non-success-status-removed] ... removed the non-success response with the status 404` | pass (exit 0; additive change) | fail (exit 1; removed field, removed status code, added required field) | checked |
| node-conformance-dredd | provider conformance | node | dredd | `dredd openapi.yaml http://127.0.0.1:18080 --hookfiles ./dredd-hooks.cjs` | 14.1.0 | Without hooks: `fail: GET (404) /orders/o-1`, `fail: POST (400) /orders`, `complete: 2 passing, 2 failing`, and `'Schema Object' contains invalid key 'additionalProperties'`. With hooks that skip 4xx: `complete: 2 passing, 0 failing, 0 errors, 2 skipped, 4 total` on both stubs. Alternative: schemathesis | pass (exit 0 with hooks; exit 1 without) | not detected (exit 0 against the `extra-field` stub; the closed-schema keyword is ignored) | not checked |
| node-conformance-schemathesis | provider conformance | node | schemathesis | `schemathesis run openapi.yaml --url http://127.0.0.1:18080 --phases examples --checks all` | 4.35.3 | Clean: `4 generated, 4 passed` and `No issues found`. Defect: `ST108 Response violates schema: 2` and `2 generated, 2 found 2 unique failures` | pass (exit 0; the extra-field request example is accepted) | fail (exit 1 against the `extra-field` stub) | checked |
| node-fuzz-schemathesis | provider fuzzing | node | schemathesis | `schemathesis run openapi.yaml --url http://127.0.0.1:18080 --phases fuzzing --checks all --seed 42 --generation-database none --max-examples 50` | 4.35.3 | Clean, both runs: `63 generated, 63 passed` and `Seed: 42`. Defect, both runs: `ST101 Server error: 1`, `ST103 Undocumented status code: 1`, and `81 generated, 1 found 2 unique failures` | pass (exit 0; same counts on two runs) | fail (exit 1 against the `server-error` stub; same verdict on two runs) | checked |
| node-consumer-request-prism | consumer request validation | node | prism | `curl -s -w ' [http %{http_code}]' -X POST -H 'Content-Type: application/json' -d '{"sku":"widget","quantity":2}' http://127.0.0.1:14010/orders` | 5.16.0 | Valid request: `{"id":"o-1","sku":"widget","quantity":2} [http 201]`. Extra field: `[http 201]`. Missing `quantity`: `{"code":"invalid_request","message":"quantity must be an integer from 1 to 1000."} [http 400]`. Undefined operation: `NO_METHOD_MATCHED_ERROR` `[http 405]` | pass (HTTP 201; an extra request field is also accepted) | fail (HTTP 400 for a missing required field, HTTP 405 for an undefined operation) | checked |
| node-consumer-tolerance-prism | consumer tolerance | node | prism | `node tolerant_client.mjs http://127.0.0.1:14011/orders/o-1 --prefer=example=with-note` | 5.16.0 | Prism serves `{"id":"o-1","sku":"widget","quantity":2,"note":"gift"}` for `Prefer: example=with-note`. Tolerant client: `ok: order o-1 x2 (widget)`. Strict client (`--strict`): `strict client rejects unknown field(s): note` | pass (exit 0; tolerant client accepts the extra field) | fail (exit 1; strict client rejects the extra field) | checked |
| java-lint-spectral | spec lint | java | spectral | `spectral lint -r spectral-ruleset.yaml --fail-severity=error openapi.yaml` | 6.17.1 | Clean: `No results with a severity of 'error' found!`. Defect (`openapi-defect.yaml`): `✖ 4 problems (4 errors, 0 warnings, 0 infos, 0 hints)` and `response-schema-closed #/components/schemas/Order: response schema is open; set additionalProperties: false` | pass (exit 0) | fail (exit 1; open response schema, no error response, two examples missing `currency`) | checked |
| java-diff-openapi-diff | provider diff | java | openapi-diff | `java -jar openapi-diff-cli-2.1.7-all.jar openapi.yaml openapi-additive.yaml --fail-on-incompatible` | 2.1.7 | Clean: `API changes are backward compatible`. Defect (`openapi-defect.yaml`): `API changes broke backward compatibility`, `Deleted 404 Not Found`, `Missing property: sku (string)` twice, and `Schema: Broken compatibility` on the `POST /orders` request | pass (exit 0; additive change) | fail (exit 1; removed field, removed status code, changed request schema) | checked |
| java-conformance-schemathesis | provider conformance | java | schemathesis | `schemathesis run openapi.yaml --url http://127.0.0.1:18080 --phases examples --checks all` | 4.35.3 | Clean: `4 generated, 4 passed` and `No issues found`. Defect: `ST108 Response violates schema: 2` and `2 generated, 2 found 2 unique failures` | pass (exit 0; the extra-field request example is accepted) | fail (exit 1 against the `extra-field` stub) | checked |
| java-fuzz-schemathesis | provider fuzzing | java | schemathesis | `schemathesis run openapi.yaml --url http://127.0.0.1:18080 --phases fuzzing --checks all --seed 42 --generation-database none --max-examples 50` | 4.35.3 | Clean, both runs: `63 generated, 63 passed` and `Seed: 42`. Defect, both runs: `ST101 Server error: 1`, `ST103 Undocumented status code: 1`, and `81 generated, 1 found 2 unique failures` | pass (exit 0; same counts on two runs) | fail (exit 1 against the `server-error` stub; same verdict on two runs) | checked |
| java-consumer-request-openapi-request-validator | consumer request validation | java | openapi-request-validator | `java -cp "$LIB/*" RequestValidator.java --open-request openapi.yaml POST /orders '{"sku":"widget","quantity":2}'` | 3.0.0 | Valid request: `valid: POST /orders`. Extra field `giftWrap`: `valid: POST /orders`. Missing `quantity`: `invalid: validation.request.body.schema.required: required property 'quantity' not found`. Undefined operation `DELETE /orders/o-1`: `invalid: validation.request.operation.notAllowed`. Without `--open-request`, the extra field gives `invalid: validation.request.body.schema.additionalProperties` | pass (exit 0; an extra request field is also accepted with `--open-request`) | fail (exit 1 for a missing required field and for an undefined operation) | checked |
| java-consumer-tolerance-wiremock | consumer tolerance | java | wiremock | `java -cp "$LIB/*" TolerantClient.java http://127.0.0.1:14020/orders/o-1` | 3.13.2 | WireMock serves `{"id":"o-1","sku":"widget","quantity":2,"note":"gift"}` from `wiremock/mappings/order-with-note.json`. Tolerant client: `ok: order o-1 x2 (widget)`. Strict client (`--strict`): `strict client rejects unknown field(s): note` | pass (exit 0; tolerant client accepts the extra field) | fail (exit 1; strict client rejects the extra field) | checked |

## Findings for Slice 4

- Dredd cannot prove conformance. Its OpenAPI 3 parser ignores `additionalProperties`, `minimum`, `maximum`, and `minLength`, and it creates one transaction per documented status without a way to build the request for a 4xx. Use Schemathesis for conformance.
- oasdiff reports a removed non-success status as `info`, which `--fail-on` cannot select. The `oasdiff-severity-levels.txt` file raises `response-non-success-status-removed` to `err`.
- Redocly's `no-invalid-media-type-examples` rejects the extra-field request example, because it treats an open schema as closed. Set `allowAdditionalProperties: true`. Redocly has no built-in rule for an open response schema.
- Schemathesis `--generation-deterministic` ignores `--seed` and prints `Seed: not used in the deterministic mode`. Pass `--seed` and `--generation-database none` for a seeded run.
- Prism answers an invalid request with the spec's documented 400 example, not a 422.
- `oasdiff` and `schemathesis` are not npm packages. A Node component runs them as separate command-line tools.
- `spectral` and `schemathesis` are not Java tools. The Java rows run the same CLIs at the same pins as the Node rows.
- `openapi-diff` (a Java CLI) lists a removed field and a removed status code by name. It reports the new required request field only as `Schema: Broken compatibility`, with no field name.
- `openapi-request-validator` treats an open request schema as closed, as Redocly does. Without `--open-request`, an extra request field fails. The rule key `validation.schema.additionalProperties` at level `IGNORE` accepts it.
- Jackson's `FAIL_ON_UNKNOWN_PROPERTIES` is on by default, so a Java client is strict unless it turns the feature off (or sets `@JsonIgnoreProperties(ignoreUnknown = true)`). `TolerantClient.java` turns it off unless given `--strict`.
- The WireMock stub is hand-written to match the `with-note` example in `openapi-additive.yaml`. Unlike Prism, WireMock does not read the spec, so the stub can drift from it.
- `com.atlassian.oai:swagger-request-validator-core:3.0.0` is a relocation to `openapi-request-validator-core`. Use the new coordinates.
